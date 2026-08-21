"""Scan a URL from each US state and classify its age-verification enforcement."""

import asyncio
import logging
import json
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Any
from datetime import datetime, timezone
from urllib.parse import urlparse

from playwright.async_api import async_playwright, Browser, Page
from playwright_stealth import Stealth

from .states import US_STATES, get_state, AV_LAW_STATES, CONTROL_STATES

_STATE_NAME_TO_CODE = {info.name: code for code, info in US_STATES.items()}

KNOWN_WITHDRAWAL_HOSTS = ("defendonlineprivacy",)

_stealth = Stealth()
from .detector import Detector
from .crawler import CrawlResult
from .config import Settings, get_settings
from .proxy_providers import ProxyCredentials, get_proxy_url
from .patterns.geo import detect_cdn_block, detect_bot_challenge, COMPILED_GEO_PATTERNS
from .page_selectors import VIDEO_CONTENT_SELECTORS, ADULT_AV_POPUP_SELECTORS
from .models import ProxyConfig, StateResult, GeoScanResult

logger = logging.getLogger(__name__)


class GeoScanner:
    """Scanner that tests a URL from different US state locations."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        screenshot_dir: Optional[Path] = None,
        html_dir: Optional[Path] = None,
        proxies: Optional[Dict[str, ProxyConfig]] = None,
        use_proxies: bool = False,
        proxy_credentials: Optional[ProxyCredentials] = None,
        ignore_https_errors: bool = False,
        verify_geo_ip: bool = False,
    ):
        self.settings = settings or get_settings()
        self.screenshot_dir = screenshot_dir or Path("output/geo_screenshots")
        self.html_dir = html_dir if html_dir is not None else self.screenshot_dir.parent / "html"
        self.proxies = proxies or {}
        self.use_proxies = use_proxies
        self.proxy_credentials = proxy_credentials
        self.ignore_https_errors = ignore_https_errors
        self.verify_geo_ip = verify_geo_ip
        self.detector = Detector(self.settings)
        self._browser: Optional[Browser] = None
        self._playwright = None

    async def _verify_exit_ip_state(self, context, expected_code: str):
        """Check the proxy exit IP geolocates to the expected state via ipinfo.io.

        Returns (matches, actual_code), or (None, None) when the lookup fails.
        """
        page = None
        try:
            page = await context.new_page()
            await page.goto(
                "https://ipinfo.io/json", wait_until="domcontentloaded", timeout=15000
            )
            body = await page.inner_text("body")
            info = json.loads(body)
            region = (info.get("region") or "").strip()
            actual = _STATE_NAME_TO_CODE.get(region)
            if actual is None:
                return None, None
            return (actual == expected_code.upper()), actual
        except Exception as e:
            logger.debug(f"ipinfo exit-IP verification failed for {expected_code}: {e}")
            return None, None
        finally:
            if page is not None:
                try:
                    await page.close()
                except Exception:
                    pass

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.stop()

    async def start(self) -> None:
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=self.settings.headless,
            channel="chrome",
            args=[
                "--disable-blink-features=AutomationControlled",
            ],
        )
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        if self.html_dir:
            self.html_dir.mkdir(parents=True, exist_ok=True)
        logger.info("GeoScanner started")

    async def stop(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("GeoScanner stopped")

    async def scan_url(
        self,
        url: str,
        states: Optional[List[str]] = None,
        include_control: bool = True,
        parallel: bool = True,
        progress_callback: Optional[callable] = None,
    ) -> GeoScanResult:
        """Scan a URL from multiple US state locations."""
        if states is None:
            states = AV_LAW_STATES.copy()
            if include_control:
                states.extend(CONTROL_STATES)

        valid_states = []
        for code in states:
            state = get_state(code)
            if state:
                valid_states.append(code)
            else:
                logger.warning(f"Unknown state code: {code}")

        if not valid_states:
            raise ValueError("No valid state codes provided")

        logger.info(f"Scanning {url} from {len(valid_states)} states")

        state_results: Dict[str, StateResult] = {}

        if parallel:
            semaphore = asyncio.Semaphore(self.settings.concurrency)

            async def scan_with_semaphore(state_code: str) -> tuple:
                async with semaphore:
                    try:
                        result = await asyncio.wait_for(
                            self._scan_from_state(url, state_code),
                            timeout=120,
                        )
                    except asyncio.TimeoutError:
                        logger.warning(f"Scan timed out for {state_code} after 120s")
                        result = StateResult(
                            state_code=state_code,
                            state_name=get_state(state_code).name if get_state(state_code) else "Unknown",
                            success=False,
                            error="Scan timed out after 120s",
                            error_type="timeout",
                        )
                    if progress_callback:
                        completed = len([r for r in state_results.values() if r]) + 1
                        progress_callback(completed, len(valid_states), state_code)
                    return state_code, result

            tasks = [scan_with_semaphore(code) for code in valid_states]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for item in results:
                if isinstance(item, Exception):
                    logger.error(f"Scan failed: {item}")
                else:
                    state_code, result = item
                    state_results[state_code] = result
        else:
            for i, state_code in enumerate(valid_states):
                try:
                    result = await asyncio.wait_for(
                        self._scan_from_state(url, state_code),
                        timeout=120,
                    )
                except asyncio.TimeoutError:
                    logger.warning(f"Scan timed out for {state_code} after 120s")
                    result = StateResult(
                        state_code=state_code,
                        state_name=get_state(state_code).name if get_state(state_code) else "Unknown",
                        success=False,
                        error="Scan timed out after 120s",
                        error_type="timeout",
                    )
                state_results[state_code] = result
                if progress_callback:
                    progress_callback(i + 1, len(valid_states), state_code)

        return self._build_result(url, state_results)

    async def _scan_from_state(self, url: str, state_code: str) -> StateResult:
        """Scan a URL appearing to be from a specific state."""
        state = get_state(state_code)
        if not state:
            return StateResult(
                state_code=state_code,
                state_name="Unknown",
                success=False,
                error=f"Unknown state code: {state_code}",
            )

        start_time = time.monotonic()
        max_attempts = 2
        last_error = None

        for attempt in range(max_attempts):
          try:
            context_options = {
                "viewport": {"width": 1920, "height": 1080},
                "user_agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/136.0.0.0 Safari/537.36"
                ),
                "locale": "en-US",
                "timezone_id": state.timezone,
                "geolocation": {
                    "latitude": state.latitude,
                    "longitude": state.longitude,
                },
                "permissions": ["geolocation"],
            }
            if self.ignore_https_errors:
                context_options["ignore_https_errors"] = True

            if self.proxy_credentials:
                try:
                    proxy_info = get_proxy_url(self.proxy_credentials, state_code)
                    context_options["proxy"] = proxy_info
                    logger.debug(f"Using {self.proxy_credentials.provider.value} proxy for {state_code}")
                except ValueError as e:
                    logger.warning(f"Could not get proxy for {state_code}: {e}")
            elif self.use_proxies and state_code in self.proxies:
                proxy_config = self.proxies[state_code]
                context_options["proxy"] = {
                    "server": proxy_config.server,
                }
                if proxy_config.username:
                    context_options["proxy"]["username"] = proxy_config.username
                    context_options["proxy"]["password"] = proxy_config.password

            context = await self._browser.new_context(**context_options)

            geo_ip_verified: Optional[bool] = None
            geo_ip_actual: Optional[str] = None
            if self.verify_geo_ip and self.proxy_credentials:
                geo_ip_verified, geo_ip_actual = await self._verify_exit_ip_state(
                    context, state_code
                )
                if geo_ip_verified is False:
                    logger.warning(
                        f"[{state_code}] proxy exit IP geolocated to "
                        f"{geo_ip_actual or 'unknown'}, not {state_code}; this "
                        f"(site, state) result may reflect the wrong state"
                    )

            try:
                page = await context.new_page()

                _BLOCKED_RESOURCE_TYPES = ("media",)
                _AD_TRACKING_DOMAINS = (
                    "doubleclick.net", "googlesyndication.com", "googletagmanager.com",
                    "google-analytics.com", "googleadservices.com", "adnxs.com",
                    "adsrvr.org", "amazon-adsystem.com", "facebook.net",
                    "fbcdn.net", "analytics.", "tracking.", "adserver.",
                    "trafficjunky.com", "trafficfactory.biz", "exoclick.com",
                    "exosrv.com", "juicyads.com", "plugrush.com",
                    "tsyndicate.com", "syndication.", "popads.net",
                    "popcash.net", "clickadu.com", "propellerads.com",
                    "hilltopads.net", "adsterra.com", "ad-maven.com",
                    "revcontent.com", "mgid.com", "taboola.com", "outbrain.com",
                    "criteo.com", "rubiconproject.com", "pubmatic.com",
                    "openx.net", "bidswitch.net", "casalemedia.com",
                    "moatads.com", "doubleverify.com", "adsafeprotected.com",
                )

                async def _block_heavy_resources(route):
                    req = route.request
                    if req.resource_type in _BLOCKED_RESOURCE_TYPES:
                        await route.abort()
                        return
                    url = req.url.lower()
                    if any(domain in url for domain in _AD_TRACKING_DOMAINS):
                        await route.abort()
                        return
                    await route.continue_()

                await page.route("**/*", _block_heavy_resources)

                await _stealth.apply_stealth_async(page)

                scripts: List[str] = []
                network_requests: List[str] = []
                av_provider_requests: List[Dict[str, str]] = []

                async def handle_request(request):
                    url = request.url
                    network_requests.append(url)
                    if request.resource_type == "script":
                        scripts.append(url)
                    url_lower = url.lower()
                    for domain in self._AV_PROVIDER_API_DOMAINS:
                        if domain in url_lower:
                            provider_name = domain.split(".")[0] if "." in domain else domain
                            if not any(p["provider"] == provider_name for p in av_provider_requests):
                                av_provider_requests.append({
                                    "provider": provider_name,
                                    "url": url[:200],
                                    "resource_type": request.resource_type,
                                })
                            break

                page.on("request", handle_request)

                try:
                    response = await page.goto(
                        url,
                        wait_until="domcontentloaded",
                        timeout=self.settings.timeout,
                    )
                except Exception:
                    response = await page.goto(
                        url,
                        wait_until="commit",
                        timeout=self.settings.timeout,
                    )

                await page.wait_for_timeout(1500)

                if self.settings.manual_pause:
                    print(f"\n{'>' * 60}")
                    print(f">>> [{state_code}] Browser open. Solve any challenge in the window.")
                    print(f">>> URL: {page.url}")
                    print(f">>> Press ENTER when ready to capture & classify, or 'skip' to skip this state.")
                    print(f"{'>' * 60}")
                    user_input = await asyncio.get_event_loop().run_in_executor(None, input, ">>> ")
                    if user_input.strip().lower() == "skip":
                        scan_time = int((time.monotonic() - start_time) * 1000)
                        return StateResult(
                            state_code=state_code,
                            state_name=state.name,
                            success=False,
                            error="manual_skip",
                            error_type="manual_skip",
                            screenshot_path=None,
                            page_title=await page.title(),
                            final_url=page.url,
                            scan_time_ms=scan_time,
                        )

                try:
                    await page.wait_for_load_state("networkidle", timeout=5000)
                except Exception:
                    pass

                _priority_popup_selectors = [
                    '#age-check',
                    '#disclaimer_background',
                    '[class*="age-verif"]',
                    '[class*="age-gate"]',
                    '.age-disclaimer-modal',
                ]
                for _psel in _priority_popup_selectors:
                    try:
                        await page.wait_for_selector(_psel, state="visible", timeout=2000)
                        logger.info(f"Priority popup selector found: {_psel}")
                        break
                    except Exception:
                        continue

                screenshot_path = self.screenshot_dir / f"{state_code}_{self._url_to_filename(url)}.png"

                net_err = await self._is_net_error_page(page)
                if net_err:
                    logger.warning(f"net-error page ({net_err}) for {state_code} on {url}")
                    scan_time = int((time.monotonic() - start_time) * 1000)
                    try:
                        await page.screenshot(path=str(screenshot_path), full_page=False, timeout=10000)
                    except Exception:
                        pass
                    return StateResult(
                        state_code=state_code,
                        state_name=state.name,
                        success=False,
                        error=f"net_error:{net_err}",
                        error_type="connection_error",
                        screenshot_path=str(screenshot_path),
                        page_title=await page.title(),
                        final_url=page.url,
                        scan_time_ms=scan_time,
                    )

                silent = await self._is_silent_capture(page, url)
                if silent:
                    logger.warning(f"silent capture ({silent}) for {state_code} on {url}")
                    scan_time = int((time.monotonic() - start_time) * 1000)
                    try:
                        await page.screenshot(path=str(screenshot_path), full_page=False, timeout=10000)
                    except Exception:
                        pass
                    return StateResult(
                        state_code=state_code,
                        state_name=state.name,
                        success=False,
                        error=f"silent_capture:{silent}",
                        error_type="capture_error",
                        screenshot_path=str(screenshot_path),
                        page_title=await page.title(),
                        final_url=page.url,
                        scan_time_ms=scan_time,
                    )

                original_domain = urlparse(url).netloc.replace("www.", "")
                current_domain = urlparse(page.url).netloc.replace("www.", "")
                def _is_same_site(orig: str, curr: str) -> bool:
                    return orig == curr or curr.endswith("." + orig) or orig.endswith("." + curr)

                if not _is_same_site(original_domain, current_domain):
                    is_legitimate = any(
                        avd in current_domain for avd in self._AV_PROVIDER_API_DOMAINS
                    )
                    if not is_legitimate:
                        logger.info(f"Cross-domain redirect: {original_domain} -> {current_domain}, retrying...")
                        try:
                            await page.goto(url, wait_until="domcontentloaded", timeout=self.settings.timeout)
                            await page.wait_for_timeout(2000)
                        except Exception:
                            pass
                        retry_domain = urlparse(page.url).netloc.replace("www.", "")
                        if not _is_same_site(original_domain, retry_domain):
                            logger.warning(f"Ad redirect confirmed: {original_domain} -> {retry_domain}")
                            scan_time = int((time.monotonic() - start_time) * 1000)
                            try:
                                await page.screenshot(path=str(screenshot_path), full_page=False, timeout=10000)
                            except Exception:
                                pass
                            if any(host in retry_domain for host in KNOWN_WITHDRAWAL_HOSTS):
                                logger.info(f"Withdrawal redirect to {retry_domain} -> classifying as geo_block")
                                return StateResult(
                                    state_code=state_code,
                                    state_name=state.name,
                                    success=True,
                                    av_detected=True,
                                    enforcement="geo_block",
                                    classification_signals=[
                                        f"av_protest_redirect_offdomain:{original_domain}->{retry_domain}",
                                    ],
                                    screenshot_path=str(screenshot_path),
                                    page_title=await page.title(),
                                    final_url=page.url,
                                    scan_time_ms=scan_time,
                                )
                            return StateResult(
                                state_code=state_code,
                                state_name=state.name,
                                success=False,
                                error=f"ad_redirect:{original_domain}->{retry_domain}",
                                error_type="ad_redirect",
                                screenshot_path=str(screenshot_path),
                                page_title=await page.title(),
                                final_url=page.url,
                                scan_time_ms=scan_time,
                            )
                        logger.info("Retry succeeded - back on original domain")

                status_code = response.status if response else 0
                if status_code == 429 or status_code >= 500:
                    logger.warning(f"HTTP {status_code} for {state_code}")
                    scan_time = int((time.monotonic() - start_time) * 1000)
                    try:
                        await page.screenshot(path=str(screenshot_path), full_page=False, timeout=10000)
                    except Exception:
                        pass
                    return StateResult(
                        state_code=state_code,
                        state_name=state.name,
                        success=False,
                        error=f"HTTP {status_code}",
                        error_type="http_error",
                        screenshot_path=str(screenshot_path),
                        page_title=await page.title(),
                        final_url=page.url,
                        scan_time_ms=scan_time,
                    )

                if status_code == 403:
                    page_text = ""
                    try:
                        page_text = (await page.inner_text("body") or "").strip().lower()
                    except Exception:
                        pass
                    if len(page_text) < 200 and "forbidden" in page_text:
                        logger.warning(f"HTTP 403 Forbidden (bare page) for {state_code}")
                        scan_time = int((time.monotonic() - start_time) * 1000)
                        try:
                            await page.screenshot(path=str(screenshot_path), full_page=False, timeout=10000)
                        except Exception:
                            pass
                        return StateResult(
                            state_code=state_code,
                            state_name=state.name,
                            success=False,
                            error=f"HTTP 403 Forbidden",
                            error_type="http_403",
                            screenshot_path=str(screenshot_path),
                            page_title=await page.title(),
                            final_url=page.url,
                            scan_time_ms=scan_time,
                        )

                await self._dismiss_cookie_consent(page)

                initial_html = await page.content()

                early_popup = await self._check_existing_popups(page)

                if early_popup["popup_detected"]:
                    logger.info(f"AV popup found on page load in {state_code}: {early_popup['method']}")
                    video_click_result = early_popup
                else:
                    js_popup = await self._detect_overlay_popup(page)
                    if js_popup["popup_detected"]:
                        logger.info(f"JS overlay popup found in {state_code}: {js_popup['method']}")
                        video_click_result = js_popup
                    else:
                        has_content = await self._has_visible_main_content(page)
                        if has_content:
                            logger.debug(f"Content visible in {state_code}, skipping video click + retry")
                            video_click_result = {"popup_detected": False, "method": None, "popup_html": "", "signals": []}
                        else:
                            video_click_result = await self._try_video_click_detection(page)

                            if not video_click_result["popup_detected"]:
                                await page.wait_for_timeout(3000)
                                retry_popup = await self._check_existing_popups(page)
                                if not retry_popup["popup_detected"]:
                                    retry_popup = await self._detect_overlay_popup(page)
                                if retry_popup["popup_detected"]:
                                    logger.info(f"Late popup detected in {state_code} on retry: {retry_popup['method']}")
                                    video_click_result = retry_popup

                        if not video_click_result["popup_detected"]:
                            iframe_signals = await self._check_iframes_for_av(page)
                            if iframe_signals:
                                logger.info(f"AV detected in iframe in {state_code}: {iframe_signals[0].get('evidence', '')}")
                                video_click_result = {
                                    "popup_detected": True,
                                    "method": "iframe_av_detection",
                                    "popup_html": "",
                                }

                if not video_click_result["popup_detected"]:
                    hidden_modal = self._check_hidden_av_modals(initial_html)
                    if hidden_modal["popup_detected"]:
                        logger.info(f"Hidden AV modal in {state_code}: {hidden_modal['method']}")
                        video_click_result = hidden_modal

                if not video_click_result["popup_detected"]:
                    try:
                        has_av_attr = await page.evaluate(
                            "() => document.documentElement.hasAttribute('data-age-verification-required')"
                        )
                        if has_av_attr:
                            video_click_result = {
                                "popup_detected": True,
                                "popup_html": "",
                                "method": "html_attribute:data-age-verification-required",
                                "signals": [],
                            }
                            logger.info(f"HTML attribute AV detected in {state_code}: data-age-verification-required")
                    except Exception:
                        pass

                if not video_click_result["popup_detected"]:
                    try:
                        sfw_locked = await page.evaluate("""
                            () => {
                                const locked = document.querySelectorAll('.sfw-locked, .sfw-lock-icon');
                                const sfwHeader = document.querySelector('.sfw-zone-header');
                                return locked.length > 0 || sfwHeader !== null;
                            }
                        """)
                        if sfw_locked:
                            video_click_result = {
                                "popup_detected": True,
                                "popup_html": "",
                                "method": "sfw_zone:locked_content",
                                "signals": [],
                            }
                            logger.info(f"SFW zone locked content detected in {state_code}")
                    except Exception:
                        pass

                if video_click_result["popup_detected"]:
                    logger.info(f"Video click triggered AV popup in {state_code}: {video_click_result['method']}")

                page_title = await page.title()
                final_url = page.url

                html = await page.content()

                if video_click_result.get("popup_html"):
                    html += f"\n<!-- VIDEO_CLICK_POPUP -->\n{video_click_result['popup_html']}"

                cookies = await context.cookies()
                cookie_names = [c["name"] for c in cookies]

                crawl_result = CrawlResult(
                    url=url,
                    success=True,
                    html=html,
                    final_url=final_url,
                    status_code=response.status if response else 0,
                    scripts=scripts,
                    network_requests=network_requests,
                    cookies=cookie_names,
                    screenshot_path=str(screenshot_path),
                    load_time_ms=int((time.monotonic() - start_time) * 1000),
                )

                detection = self.detector.analyze(crawl_result)

                is_cdn_blocked = detect_cdn_block("", html)

                _challenge_titles = ["just a moment", "attention required", "access denied",
                                     "please wait", "checking your browser", "ddos protection"]
                _page_title_lower = page_title.lower() if page_title else ""
                _is_challenge_page = (
                    len(html) < 50000
                    or any(ct in _page_title_lower for ct in _challenge_titles)
                )
                _html_lower = html.lower()
                _link_count = _html_lower.count('<a ')
                _img_count = _html_lower.count('<img ')
                _has_real_content = (
                    'type="password"' in _html_lower
                    or 'type="email"' in _html_lower
                    or '<form' in _html_lower and ('login' in _html_lower or 'sign' in _html_lower or 'register' in _html_lower)
                    or '<nav' in _html_lower
                    or _link_count >= 10
                    or _img_count >= 3
                    or '<form' in _html_lower and 'search' in _html_lower
                )
                if _has_real_content:
                    _is_challenge_page = False
                bot_match = detect_bot_challenge("", html) if _is_challenge_page else None
                if bot_match:
                    logger.warning(f"Bot challenge detected for {state_code}: {bot_match}")
                    scan_time = int((time.monotonic() - start_time) * 1000)
                    try:
                        await page.screenshot(path=str(screenshot_path), full_page=False, timeout=10000)
                    except Exception:
                        pass
                    return StateResult(
                        state_code=state_code,
                        state_name=state.name,
                        success=False,
                        error=f"bot_challenge:{bot_match}",
                        error_type="bot_challenge",
                        screenshot_path=str(screenshot_path),
                        page_title=await page.title(),
                        final_url=page.url,
                        scan_time_ms=scan_time,
                    )

                all_signals = [s.to_dict() for s in detection.signals]

                if is_cdn_blocked:
                    all_signals.append({
                        "type": "cdn_block",
                        "name": "cdn_waf_blocked",
                        "evidence": "Cloudflare/WAF security block detected",
                        "location": "page_content",
                    })
                    logger.warning(f"CDN block detected for {state_code} - results may be unreliable")

                if video_click_result["popup_detected"]:
                    all_signals.append({
                        "type": "video_click",
                        "name": "av_popup_on_video_click",
                        "evidence": video_click_result["method"] or "video_interaction",
                        "location": "popup_element",
                    })

                for prov_req in av_provider_requests:
                    all_signals.append({
                        "type": "provider",
                        "name": f"network_provider:{prov_req['provider']}",
                        "evidence": f"API call to {prov_req['url']}",
                        "location": "network_request",
                    })

                _is_disclaimer_interstitial = False
                if not detection.has_age_verification and not video_click_result["popup_detected"]:
                    try:
                        _page_text = (await page.inner_text("body") or "").lower()
                        _disclaimer_phrases = [
                            "mature viewers only",
                            "not suitable for minors",
                            "adults only",
                            "adult content",
                            "by entering this website you hereby agree",
                            "by entering this site you agree",
                            "you must be 18",
                            "you must be at least 18",
                        ]
                        _has_disclaimer_text = sum(1 for p in _disclaimer_phrases if p in _page_text) >= 2
                        if _has_disclaimer_text:
                            _img_els = await page.query_selector_all("img")
                            _link_els = await page.query_selector_all("a")
                            if len(_img_els) <= 5 and len(_link_els) <= 15:
                                _is_disclaimer_interstitial = True
                                logger.info(f"Disclaimer interstitial detected for {state_code}: mature content warning page with few elements")
                                video_click_result["popup_detected"] = True
                                video_click_result["method"] = "disclaimer_interstitial:mature_content_warning"
                    except Exception:
                        pass

                has_av = detection.has_age_verification or video_click_result["popup_detected"] or len(av_provider_requests) > 0

                enforcement = None
                classification_signals: List[str] = []
                if has_av:
                    enforcement, classification_signals = await self._classify_enforcement(
                        page, video_click_result, all_signals
                    )
                    if enforcement is None and any(
                        s.startswith("provider_inactive:") or s.startswith("informational_signals_only:")
                        for s in classification_signals
                    ):
                        has_av = False
                        classification_signals = []
                    logger.info(f"Enforcement for {state_code}: {enforcement}")

                if not has_av and enforcement is None:
                    try:
                        _is_login_wall = await self._detect_login_wall(page)
                        if _is_login_wall:
                            classification_signals.append("login_wall")
                            try:
                                _wall_text = await page.inner_text("body") or ""
                            except Exception:
                                _wall_text = ""
                            enforcement, _aw_signal = self._classify_login_wall(_wall_text)
                            classification_signals.append(_aw_signal)
                            has_av = True
                            logger.info(f"Login/registration wall for {state_code} -> {enforcement}")
                    except Exception:
                        pass

                verification_method = None
                if enforcement == "id_verification":
                    verification_method = await self._extract_verification_method(page)
                    if verification_method:
                        logger.info(f"Verification method for {state_code}: {verification_method}")

                try:
                    await page.screenshot(path=str(screenshot_path), full_page=False, timeout=10000)
                except Exception as e:
                    logger.warning(f"Screenshot failed for {state_code}: {e}")

                if self.html_dir:
                    try:
                        post_html = await page.content()
                        html_path = self.html_dir / f"{state_code}_{self._url_to_filename(url)}.html"
                        html_path.write_text(post_html, encoding="utf-8")
                    except Exception as e:
                        logger.warning(f"HTML save failed for {state_code}: {e}")

                scan_time = int((time.monotonic() - start_time) * 1000)

                return StateResult(
                    state_code=state_code,
                    state_name=state.name,
                    success=True,
                    av_detected=has_av,
                    enforcement=enforcement,
                    verification_method=verification_method,
                    signals=all_signals,
                    classification_signals=classification_signals,
                    screenshot_path=str(screenshot_path),
                    page_title=page_title,
                    final_url=final_url,
                    scan_time_ms=scan_time,
                    geo_ip_verified=geo_ip_verified,
                    geo_ip_actual_state=geo_ip_actual,
                )

            finally:
                try:
                    await context.close()
                except Exception as e:
                    logger.warning(f"Failed to close browser context: {e}")

          except Exception as e:
            last_error = e
            retryable = any(kw in str(e) for kw in ("Timeout", "timeout", "context was destroyed", "NS_ERROR", "net::ERR_", "ERR_TUNNEL"))
            if attempt < max_attempts - 1 and retryable:
                logger.warning(f"Scan attempt {attempt+1} failed for {state_code}, retrying: {e}")
                await asyncio.sleep(2)
                continue
            scan_time = int((time.monotonic() - start_time) * 1000)
            logger.error(f"Error scanning from {state_code} (attempt {attempt+1}): {e}")

            err_str = str(e)
            error_type = None
            if any(kw in err_str for kw in ("Timeout", "timeout")):
                error_type = "timeout"
            elif any(kw in err_str for kw in ("net::ERR_", "NS_ERROR", "ERR_TUNNEL", "ERR_PROXY")):
                error_type = "connection_error"
            elif "SSL" in err_str or "certificate" in err_str.lower():
                error_type = "connection_error"

            return StateResult(
                state_code=state_code,
                state_name=state.name,
                success=False,
                error=err_str,
                error_type=error_type,
                scan_time_ms=scan_time,
            )

    def _build_result(self, url: str, state_results: Dict[str, StateResult]) -> GeoScanResult:
        """Aggregate per-state results into a GeoScanResult."""
        states_with_av = []
        states_without_av = []
        successful = 0
        failed = 0

        for code, result in state_results.items():
            if result.success:
                successful += 1
                if result.av_detected:
                    states_with_av.append(code)
                else:
                    states_without_av.append(code)
            else:
                failed += 1

        return GeoScanResult(
            url=url,
            scan_timestamp=datetime.now(timezone.utc).isoformat(),
            total_states=len(state_results),
            successful_scans=successful,
            failed_scans=failed,
            states_with_av=states_with_av,
            states_without_av=states_without_av,
            state_results=state_results,
        )

    def _url_to_filename(self, url: str) -> str:
        """Convert URL to safe filename."""
        name = url.replace("https://", "").replace("http://", "")
        if name.startswith("www."):
            name = name[4:]
        name = name.replace("/", "_").replace("?", "_").replace(":", "_")
        if len(name) > 50:
            name = name[:50]
        return name

    async def _is_net_error_page(self, page: Page) -> Optional[str]:
        try:
            if page.url.startswith("chrome-error://"):
                body = ""
                try:
                    body = await page.inner_text("body", timeout=2000)
                except Exception:
                    pass
                m = re.search(r"\bERR_[A-Z_]+\b", body or "")
                return m.group(0) if m else "chrome_error_page"
            try:
                err_div = await page.query_selector(
                    "div#main-frame-error, div.neterror, #main-message"
                )
            except Exception:
                err_div = None
            if err_div:
                body = ""
                try:
                    body = await page.inner_text("body", timeout=2000)
                except Exception:
                    pass
                m = re.search(r"\bERR_[A-Z_]+\b", body or "")
                return m.group(0) if m else "net_error_page"
        except Exception:
            pass
        return None

    def _silent_capture_reason(self, target_dom: str, cur_dom: str, title: str,
                               body_text: str, n_imgs: int, n_links: int) -> Optional[str]:
        """Return a marker if a "successful" navigation actually captured garbage, else None.

        Catches google_fallback (proxy/DNS served Google, not the target) and empty_capture
        (no title, no text, no elements), guarded against sites that really are Google or sparse.
        """
        t = (title or "").strip().lower()
        tdom = (target_dom or "").lower()
        cdom = (cur_dom or "").lower()
        body = (body_text or "").strip().lower()
        if "google." not in tdom:
            if cdom == "google.com" or cdom.endswith(".google.com"):
                return "google_fallback"
            if t == "google" and "feeling lucky" in body:
                return "google_fallback"
        if not t and len(body) < 20 and n_imgs == 0 and n_links == 0:
            return "empty_capture"
        return None

    async def _is_silent_capture(self, page: Page, target_url: str) -> Optional[str]:
        """Detect silently-broken 'successful' captures (see _silent_capture_reason)."""
        try:
            target_dom = urlparse(target_url).netloc.replace("www.", "")
            cur_dom = urlparse(page.url).netloc.replace("www.", "")
            title = await page.title() or ""
            try:
                body = await page.inner_text("body") or ""
            except Exception:
                body = ""
            n_imgs = n_links = 1
            if not title.strip() and len(body.strip()) < 20:
                n_imgs = len(await page.query_selector_all("img"))
                n_links = len(await page.query_selector_all("a"))
            return self._silent_capture_reason(target_dom, cur_dom, title, body, n_imgs, n_links)
        except Exception:
            return None

    _ENTER_BUTTON_SELECTORS = [
        'button:has-text("I AGREE")',
        'button:has-text("I agree")',
        'a:has-text("I AGREE")',
        'a:has-text("I agree")',
        'button:has-text("Enter")',
        'a:has-text("Enter")',
        'button:has-text("I am 18")',
        'a:has-text("I am 18")',
        'button:has-text("I am 21")',
        'a:has-text("I am 21")',
        'button:has-text("Over 18")',
        'a:has-text("Over 18")',
        'button:has-text("18+")',
        'a:has-text("18+")',
        'button:has-text("Yes")',
        'a:has-text("Yes")',
        'button:has-text("Continue")',
        'a:has-text("Continue")',
        'button:has-text("Proceed")',
        'a:has-text("Proceed")',
        'button:has-text("Accept")',
        'a:has-text("Accept")',
        'button:has-text("Confirm")',
        'a:has-text("Confirm")',
        'button:has-text("I certify")',
        'a:has-text("I certify")',
        'button:has-text("I understand")',
        'a:has-text("I understand")',
        '[role="button"]:has-text("Enter")',
        '[role="button"]:has-text("I agree")',
        '[role="button"]:has-text("18")',
        '[role="button"]:has-text("Yes")',
        '[role="button"]:has-text("Accept")',
        'button:has-text("Entrar")',
        'a:has-text("Entrar")',
        'button:has-text("ENTRAR")',
        'a:has-text("ENTRAR")',
        'button:has-text("Aceptar")',
        'a:has-text("Aceptar")',
        'button:has-text("Accepter")',
        'a:has-text("Accepter")',
        'button:has-text("Akzeptieren")',
        'a:has-text("Akzeptieren")',
        'button:has-text("Eingeben")',
        'a:has-text("Eingeben")',
        'input[type="submit"][value="Enter" i]',
        'input[type="submit"][value="I Agree" i]',
        'input[type="submit"][value="Accept" i]',
        'input[type="submit"][value="Continue" i]',
        'input[type="button"][value="Enter" i]',
        'input[type="button"][value="I Agree" i]',
        '#btn_agree',
        '#enterButton',
        '#accessButton',
        '.enter-btn',
        '.agree-btn',
        '[data-action="agree"]',
        '[data-action="enter"]',
    ]

    _VERIFICATION_BUTTON_TEXT = [
        "check my age", "verify my age", "start verification",
        "verify your age", "verify with", "scan my id",
        "upload id", "upload document", "upload photo",
        "take a selfie", "check age",
        "id scan", "face scan", "confirm age", "verify age",
        "get you verified", "get verified",
    ]

    _VERIFICATION_PAGE_PHRASES = [
        "verify your age as required",
        "age verification is required",
        "verify your age to access",
        "required by state law",
        "required by law",
        "local laws require",
        "require your age verification",
        "require age verification",
        "identity verification required",
        "government-issued id",
        "government issued id",
    ]

    _PROVIDER_WIDGET_SELECTORS = [
        '[class*="yoti"]', '[class*="veriff"]', '[class*="jumio"]',
        '[class*="sumsub"]', '[class*="onfido"]', '[class*="persona"]',
        '[class*="verifymyage"]', '[class*="verify-my-age"]', '[class*="agego"]',
        '[id*="yoti"]', '[id*="veriff"]', '[id*="jumio"]',
        '[id*="sumsub"]', '[id*="onfido"]', '[id*="persona"]',
        '[id*="verifymyage"]', '[id*="verify-my-age"]', '[id*="agego"]',
    ]

    _VERIFICATION_URL_PATTERNS = [
        "/verify", "/age-check", "/id-verification",
        "/age-verify", "/agegate", "/age_verify",
    ]

    _AV_PROVIDER_API_DOMAINS = [
        "api.yoti.com", "age.yoti.com",
        "api.veriff.com", "magic.veriff.com", "cdn.veriff.me",
        "api.jumio.com", "netverify.com",
        "api.sumsub.com",
        "api.onfido.com", "sdk.onfido.com",
        "withpersona.com/api", "withpersona.com/verify",
        "verifymyage.co.uk/api", "verifymyage.com/api",
        "agechecked.com/api", "agechecked.com/verify",
        "api.agechecker.net",
        "api.shuftipro.com",
        "api.idnow.io",
        "pumpverify.com",
    ]

    _AV_PROVIDER_DOMAINS = [
        "yoti.com", "veriff.me", "veriff.com", "jumio.com", "sumsub.com",
        "onfido.com", "withpersona.com", "verifymyage.com", "verifymyage.co.uk",
        "ageid.com", "agechecked.com", "agechecker.net", "shuftipro.com",
        "idnow.io", "trulioo.com", "pumpverify.com",
    ]

    async def _extract_verification_method(self, page: Page) -> Optional[str]:
        """Return the ID-verification type shown on the page (face_scan, id_upload, dob_entry, ...), or None."""
        try:
            page_text = (await page.inner_text("body") or "").lower()
        except Exception:
            return None

        checks = [
            ("face_scan", [
                "face scan", "facial verification", "scan my face",
                "liveness check", "take a selfie", "selfie verification",
                "biometric verification",
            ]),
            ("id_scan", [
                "id scan",
            ]),
            ("id_upload", [
                "upload your id", "upload id", "upload a photo of your id",
                "scan your id", "government id", "driver's license",
                "photo id", "identity document", "id verification",
                "document verification",
            ]),
            ("credit_card", [
                "credit card", "debit card", "card number",
                "card verification", "payment method",
            ]),
            ("dob_entry", [
                "date of birth", "enter your birthday", "birth date",
                "enter your age", "what year were you born",
            ]),
            ("third_party", [
                "yoti", "jumio", "onfido", "persona", "verifymyage",
                "ageid", "agechecked", "shuftipro", "idnow", "trulioo",
            ]),
            ("account_login", [
                "sign in with a verified account", "log in to verify",
                "sign in to verify",
            ]),
        ]
        for method, phrases in checks:
            for phrase in phrases:
                if phrase in page_text:
                    return method
        return None

    _LOGIN_WALL_JS = """() => {
        const html = document.documentElement.innerHTML.toLowerCase();
        const hasForm = document.querySelector('form') !== null;
        const loginKeywords = ['log in', 'login', 'sign in', 'signin',
            'sign up', 'signup', 'register', 'create account',
            'create an account', 'join now', 'join free',
            'join instantly', 'new profile', 'username', 'password'];
        const matchCount = loginKeywords.filter(k => html.includes(k)).length;
        if (!hasForm || matchCount < 2) return false;

        // Must NOT have video/content thumbnails (those = real content site)
        const contentLinks = document.querySelectorAll(
            'a[href*="/video/"], a[href*="/videos/"], a[href*="/watch/"],'
            + ' a[href*="/view_video"], .thumb a, .video-card a,'
            + ' .video-item a, .video-thumb a'
        );
        if (contentLinks.length > 5) return false;

        // Also check for non-video content (forums, image boards, communities)
        // If many content images are visible, it's a content site, not a login wall
        const contentImages = document.querySelectorAll(
            'img[src]:not([src*="logo"]):not([src*="icon"]):not([src*="avatar"]):not([width="1"])'
        );
        const visibleImgs = Array.from(contentImages).filter(
            img => img.offsetWidth > 80 && img.offsetHeight > 80
        );
        if (visibleImgs.length > 8) return false;

        // Check for password field (strong signal for login wall)
        const hasPassword = document.querySelector('input[type="password"]') !== null;
        const hasEmail = document.querySelector('input[type="email"]') !== null;
        return hasPassword || hasEmail || matchCount >= 3;
    }"""

    async def _detect_login_wall(self, page: Page) -> bool:
        """True if the current DOM is a login/registration wall gating all content."""
        try:
            return bool(await page.evaluate(self._LOGIN_WALL_JS))
        except Exception:
            return False

    def _classify_login_wall(self, wall_text: str) -> tuple:
        """Classify a login wall as id_verification if it carries age-verification language, else account_wall.

        Returns (enforcement, signal_string).
        """
        text = (wall_text or "").lower()
        if any(phrase in text for phrase in self._VERIFICATION_PAGE_PHRASES):
            return "id_verification", "account_wall_upgraded_to_id_verification:av_purpose_text"
        return "account_wall", "account_wall"

    _GENDER_CHOOSER_CHOICES = [
        "straight", "gay", "transgender", "trans", "shemale",
        "hetero", "lesbian", "bisexual",
    ]

    def _looks_like_gender_chooser(self, control_texts: List[str], content_link_count: int) -> bool:
        """True if a sparse splash is a gender/orientation chooser doorway, not category nav.

        Needs both a sparse page (<= 8 content links) and two distinct orientation choices.
        """
        if content_link_count > 8:
            return False
        found = set()
        for t in control_texts or []:
            if not t:
                continue
            tt = t.strip().lower()
            if not tt or len(tt) > 30:
                continue
            padded = f" {tt} "
            for choice in self._GENDER_CHOOSER_CHOICES:
                if tt == choice or f" {choice} " in padded:
                    found.add(choice)
        return len(found) >= 2

    async def _classify_chooser_splash(self, page: Page, signals: List[str]):
        """Click through a gender/orientation chooser splash and classify the gate behind it.

        Returns an enforcement string, or None if it is not a chooser doorway.
        """
        try:
            controls = await page.query_selector_all(
                'a:visible, button:visible, [role="button"]:visible'
            )
            texts: List[str] = []
            for c in controls[:60]:
                try:
                    t = (await c.inner_text() or "").strip()
                    if t and len(t) <= 30:
                        texts.append(t)
                except Exception:
                    continue
            content_link_count = 0
            for sel in ['a[href*="/video/"]:visible', 'a[href*="/videos/"]:visible',
                        'a[href*="/watch/"]:visible', '.thumb a:visible', '.video-card a:visible']:
                try:
                    content_link_count += len(await page.query_selector_all(sel))
                except Exception:
                    continue
            if not self._looks_like_gender_chooser(texts, content_link_count):
                return None

            clicked = False
            for choice in self._GENDER_CHOOSER_CHOICES:
                for sel in (f'a:has-text("{choice}")', f'button:has-text("{choice}")'):
                    try:
                        el = await page.query_selector(sel)
                        if el and await el.is_visible():
                            await el.click(timeout=3000)
                            clicked = True
                            break
                    except Exception:
                        continue
                if clicked:
                    break
            if not clicked:
                return None
            signals.append("gender_chooser_splash_clicked")
            await page.wait_for_timeout(2500)
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=3000)
            except Exception:
                pass

            new_popup = await self._check_existing_popups(page)
            if new_popup.get("popup_detected"):
                return await self._classify_popup_enforcement(page, signals)
            if await self._is_blocking_interstitial(page):
                signals.append("blocking_interstitial_behind_chooser")
                return "id_verification"
            if await self._detect_login_wall(page):
                try:
                    wall_text = await page.inner_text("body") or ""
                except Exception:
                    wall_text = ""
                enf, aw_signal = self._classify_login_wall(wall_text)
                signals.append(f"{aw_signal}:behind_chooser")
                return enf
            return "click_through"
        except Exception:
            return None

    async def _classify_enforcement(
        self,
        page: Page,
        video_click_result: Dict[str, Any],
        all_signals: List[Dict[str, Any]],
    ) -> tuple:
        """Classify detected age verification as geo_block, id_verification, click_through, or None.

        Returns (enforcement, classification_signals). account_wall is not emitted here; the
        caller's login-wall path assigns it when this returns None. A safe-for-work lock is
        recorded as a signal only and classifies as None.
        """
        signal_types = {s.get("type", "") for s in all_signals}
        signals: List[str] = []

        if "geo_block" in signal_types:
            try:
                content_link_count = 0
                for sel in ['a[href*="/video/"]:visible', 'a[href*="/videos/"]:visible',
                            'a[href*="/watch/"]:visible', 'a[href*="/view_video"]:visible',
                            '.thumb a:visible', '.video-card a:visible']:
                    try:
                        content_link_count += len(await page.query_selector_all(sel))
                    except Exception:
                        continue
                if content_link_count > 10:
                    logger.info(f"Geo_block signal but {content_link_count} content links found - overriding")
                    signals.append(f"geo_block_overridden:content_links={content_link_count}")
                else:
                    has_verify_button = False
                    verify_selectors = [
                        'button:has-text("Verify Age")',
                        'a:has-text("Verify Age")',
                        'button:has-text("Verify My Age")',
                        'a:has-text("Verify My Age")',
                        'button:has-text("Age Verification")',
                        'a:has-text("Age Verification")',
                    ]
                    for sel in verify_selectors:
                        try:
                            el = await page.query_selector(sel)
                            if el and await el.is_visible():
                                has_verify_button = True
                                break
                        except Exception:
                            continue

                    if has_verify_button:
                        logger.info("Geo-restricted page with verify-age button - classifying as id_verification")
                        signals.append("geo_block_with_verification")
                        return "id_verification", signals

                    if video_click_result.get("popup_detected"):
                        popup_method = video_click_result.get("method", "")
                        logger.info(f"Geo_block signal but popup detected ({popup_method}) - deferring to popup classification")
                        signals.append(f"geo_block_overridden:popup_present:{popup_method}")
                    else:
                        signals.append("geo_block_detected")
                        return "geo_block", signals
            except Exception:
                signals.append("geo_block_detected:exception_fallback")
                return "geo_block", signals

        if video_click_result.get("popup_detected"):
            signals.append(f"popup_detected:{video_click_result.get('method', 'unknown')}")

            popup_method = video_click_result.get("method", "")
            if popup_method.startswith("hidden_av_modal:"):
                if popup_method in (
                    "hidden_av_modal:av_registration",
                    "hidden_av_modal:register_age_verification",
                ):
                    signals.append(f"hidden_av_modal_id_verification:{popup_method}")
                    return "id_verification", signals
                else:
                    signals.append(f"hidden_av_modal_click_through:{popup_method}")
                    return "click_through", signals

            if popup_method.startswith("disclaimer_interstitial:"):
                signals.append(f"disclaimer_interstitial_click_through:{popup_method}")
                return "click_through", signals

            if popup_method.startswith("sfw_zone:"):
                signals.append("sfw_zone_locked_content")
                return None, signals

            if popup_method.startswith("html_attribute:"):
                try:
                    modal_visible = await page.evaluate("""
                        () => {
                            const els = document.querySelectorAll('[class*="age-verif"]');
                            return Array.from(els).some(el => el.offsetHeight > 0 && el.offsetWidth > 0);
                        }
                    """)
                    if modal_visible:
                        signals.append("html_attribute_av:modal_visible")
                        return "id_verification", signals
                    else:
                        signals.append("html_attribute_av:modal_hidden")
                        return "click_through", signals
                except Exception:
                    signals.append("html_attribute_av:check_failed")
                    return "click_through", signals

            result = await self._classify_popup_enforcement(page, signals)
            if result == "click_through":
                gate_was_clicked = any(
                    s.startswith("enter_button_clicked:") for s in signals
                )
                if not gate_was_clicked:
                    try:
                        for popup_selector in ADULT_AV_POPUP_SELECTORS:
                            try:
                                popup_elem = await page.query_selector(popup_selector)
                                if popup_elem and await popup_elem.is_visible():
                                    popup_text = (await popup_elem.inner_text() or "").lower()
                                    for phrase in self._VERIFICATION_PAGE_PHRASES:
                                        if phrase in popup_text:
                                            logger.info(f"Verification language upgrade: '{phrase}' - upgrading click_through to id_verification")
                                            signals.append(f"popup_verification_language_upgrade:{phrase}")
                                            return "id_verification", signals
                            except Exception:
                                continue
                    except Exception:
                        pass
                    try:
                        all_btns = await page.query_selector_all(
                            'button:visible, a:visible, [role="button"]:visible'
                        )
                        for btn in all_btns:
                            try:
                                text = (await btn.inner_text() or "").strip().lower()
                                if len(text) > 50:
                                    continue
                                for vt in self._VERIFICATION_BUTTON_TEXT:
                                    if vt in text:
                                        logger.info(f"Safety net: verification button still visible: '{text}' - upgrading to id_verification")
                                        signals.append(f"verification_button_text:{vt}")
                                        return "id_verification", signals
                            except Exception:
                                continue
                    except Exception:
                        pass
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout=5000)
                except Exception:
                    pass
                is_interstitial = await self._is_blocking_interstitial(page)
                if is_interstitial:
                    had_geo_block = any(
                        s.startswith("geo_block_overridden:popup_present:")
                        for s in signals
                    )
                    if had_geo_block:
                        logger.info("Blocking interstitial + prior geo_block signal - classifying as geo_block")
                        signals.append("blocking_interstitial_geo_block")
                        return "geo_block", signals
                    try:
                        interstitial_text = (await page.inner_text("body") or "").lower()
                        matched_geo_pattern = next(
                            (p.pattern for p in COMPILED_GEO_PATTERNS if p.search(interstitial_text)),
                            None,
                        )
                    except Exception:
                        matched_geo_pattern = None
                    if matched_geo_pattern:
                        logger.info(f"Blocking interstitial + geo-block text matched ({matched_geo_pattern[:60]!r}) - classifying as geo_block")
                        signals.append(f"blocking_interstitial_geo_block_text:{matched_geo_pattern[:80]}")
                        return "geo_block", signals
                    logger.info("Blocking interstitial detected - upgrading to id_verification")
                    signals.append("blocking_interstitial_upgrade")
                    return "id_verification", signals
            return result, signals

        if "form" in signal_types or "provider" in signal_types:
            is_interstitial = await self._is_blocking_interstitial(page)
            has_content = await self._has_visible_main_content(page)
            if is_interstitial or not has_content:
                signals.append(f"detector_signal:{signal_types}")
                return "id_verification", signals
            else:
                logger.info("Provider/form signal detected but content fully accessible - skipping")
                signals.append(f"provider_inactive:content_accessible:{signal_types}")

        if all_signals:
            is_interstitial = await self._is_blocking_interstitial(page)
            if is_interstitial:
                signals.append(f"blocking_interstitial_no_popup:{signal_types}")
                return "id_verification", signals

            strict_selectors = [
                s for s in self._ENTER_BUTTON_SELECTORS
                if not s.startswith('a:has-text(')
            ]
            try:
                for selector in strict_selectors:
                    btn = await page.query_selector(selector)
                    if btn and await btn.is_visible():
                        btn_text = (await btn.inner_text() or "").strip().lower()
                        if "cookie" in btn_text:
                            continue
                        logger.info(f"AV signals + enter button found: '{btn_text}' - classifying as click_through")
                        signals.append(f"av_signals_with_enter_button:{selector}")
                        return "click_through", signals
            except Exception:
                pass

            chooser = await self._classify_chooser_splash(page, signals)
            if chooser:
                return chooser, signals

            signals.append(f"informational_signals_only:{signal_types}")
            return None, signals

        editorial = await self._detect_editorial_enforcement(page)
        if editorial:
            enforcement, marker = editorial
            signals.append(f"editorial_template_body_text:{marker}")
            return enforcement, signals

        chooser = await self._classify_chooser_splash(page, signals)
        if chooser:
            return chooser, signals

        return None, signals

    _EDITORIAL_TEMPLATES = [
        ("we have determined that you are visiting from a state",  "geo_block", "solotouch_template"),
        ("had to block access from",                                 "geo_block", "naughtyamerica_template"),
        ("politicians in your state passed a law",                   "geo_block", "naughtyamerica_template"),
        ("elected officials of your state are requiring",            "geo_block", "metart_template"),
        ("completely disable our site for your area",                "geo_block", "metart_template"),
        ("access to our platform is currently blocked",              "geo_block", "razorblade_template"),
        ("your vote matters",                                        "geo_block", "political_editorial"),
        ("expose our company to significant legal risk",             "geo_block", "aylo_mindgeek_template"),
        ("must restrict access to our site",                         "geo_block", "kink_template"),
        ("must restrict access from your location",                  "geo_block", "kink_template"),
        ("blocked access from",                                      "geo_block", "generic_block"),
        ("we will be geoblocking",                                   "geo_block", "iwantclips_template"),
        ("access to our site is blocked in",                         "geo_block", "adamevevod_template"),
        ("blocked in your state",                                    "geo_block", "generic_block"),
        ("due to local regulations",                                 "geo_block", "subscription_wall_geo_block"),
        ("law requires us to confirm your age",                      "id_verification", "state_named_av_gate_nudelive"),
        ("your state has passed legislation requiring verification", "id_verification", "state_named_gate_gloryholeswallow"),
        ("are requiring us to verify your age before allowing",      "id_verification", "ersties_manifesto_template"),
    ]

    async def _detect_editorial_enforcement(self, page: Page):
        """Scan body text for an editorial geo_block / state-named id_verification template.

        Returns (enforcement, marker) if one matches, else None. Waits for late-rendering
        SPA text when the body is initially empty.
        """
        async def _read_body():
            try:
                return (await page.locator("body").inner_text(timeout=3000) or "").lower()
            except Exception:
                return ""

        body_text = await _read_body()
        if len(body_text.strip()) < 50:
            try:
                await page.wait_for_load_state("networkidle", timeout=6000)
            except Exception:
                pass
            await page.wait_for_timeout(3000)
            body_text = await _read_body()

        if not body_text or len(body_text) > 50000:
            return None
        for phrase, enforcement, marker in self._EDITORIAL_TEMPLATES:
            if phrase in body_text:
                logger.info(f"Editorial template matched: '{phrase}' -> {enforcement} ({marker})")
                return enforcement, marker
        return None

    async def _has_visible_main_content(self, page: Page) -> bool:
        """True if real content is visible behind any popup/banner (content links, thumbnails, or many visible links)."""
        try:
            content_link_count = 0
            for sel in [
                'a[href*="/video/"]:visible', 'a[href*="/videos/"]:visible',
                'a[href*="/watch/"]:visible', 'a[href*="/view_video"]:visible',
                '.thumb a:visible', '.video-card a:visible',
                '.video-item a:visible', '.video-thumb a:visible',
            ]:
                try:
                    content_link_count += len(await page.query_selector_all(sel))
                except Exception:
                    continue
            if content_link_count > 5:
                return True

            try:
                thumb_links = await page.query_selector_all('a:visible img[src]:visible')
                if len(thumb_links) > 5:
                    return True
            except Exception:
                pass

            for sel in [
                'video:visible', '.video-card:visible', '.thumb:visible',
                '.performer:visible', '.cam-list:visible', '.room_list:visible',
            ]:
                try:
                    if len(await page.query_selector_all(sel)) > 3:
                        return True
                except Exception:
                    continue

            try:
                dist = await page.evaluate("""() => {
                    const links = document.querySelectorAll('a');
                    let visible = 0, contentArea = 0;
                    const vh = window.innerHeight;
                    for (const link of links) {
                        const r = link.getBoundingClientRect();
                        if (r.width === 0 || r.height === 0) continue;
                        const s = window.getComputedStyle(link);
                        if (s.display === 'none' || s.visibility === 'hidden') continue;
                        visible++;
                        if (r.top > 100 && r.top < (vh - 100)) contentArea++;
                    }
                    return { visible, contentArea };
                }""")
                visible = dist.get("visible", 0)
                content_area = dist.get("contentArea", 0)
                if content_area > 10:
                    return True
                if visible > 15 and content_area < 3:
                    return False
                if visible > 15:
                    return True
            except Exception:
                pass

            visible_links = len(await page.query_selector_all('a:visible'))
            return visible_links > 15
        except Exception:
            return False

    async def _classify_popup_enforcement(self, page: Page, signals: List[str]) -> str:
        """Click the agree/enter button in a popup and classify enforcement from what happens next."""
        try:
            await self._dismiss_cookie_consent(page)

            _dual_button_verification_text = None
            try:
                all_visible_buttons = await page.query_selector_all(
                    'button:visible, a:visible, [role="button"]:visible'
                )
                has_verification_button = False
                has_enter_button = False
                verification_text_found = ""
                _enter_keywords = [
                    "i agree", "enter", "over 18", "i am 18", "i'm 18",
                    "i am over", "i'm over", "accept", "continue",
                    "yes, i am", "yes i am", "proceed",
                ]
                for btn in all_visible_buttons:
                    try:
                        text = (await btn.inner_text() or "").strip().lower()
                        if len(text) > 50:
                            continue
                        for vt in self._VERIFICATION_BUTTON_TEXT:
                            if vt in text:
                                has_verification_button = True
                                verification_text_found = vt
                                break
                        for ek in _enter_keywords:
                            if ek in text:
                                has_enter_button = True
                                break
                    except Exception:
                        continue
                if has_verification_button and has_enter_button:
                    logger.info(f"Dual-button detected: verification='{verification_text_found}' + enter button - will click enter first to test accessibility")
                    signals.append(f"dual_button_verification:{verification_text_found}")
                    _dual_button_verification_text = verification_text_found
            except Exception:
                pass

            enter_btn = None
            enter_selector = None
            for selector in self._ENTER_BUTTON_SELECTORS:
                try:
                    btn = await page.query_selector(selector)
                    if btn and await btn.is_visible():
                        try:
                            btn_text = (await btn.inner_text() or "").strip().lower()
                            if "cookie" in btn_text:
                                logger.debug(f"Skipping cookie button: '{btn_text}' ({selector})")
                                try:
                                    await btn.click(timeout=2000)
                                    await page.wait_for_timeout(500)
                                except Exception:
                                    pass
                                continue
                        except Exception:
                            pass
                        enter_btn = btn
                        enter_selector = selector
                        break
                except Exception:
                    continue

            if not enter_btn:
                all_buttons = await page.query_selector_all(
                    'button:visible, a:visible, [role="button"]:visible'
                )
                for btn in all_buttons:
                    try:
                        text = (await btn.inner_text() or "").strip().lower()
                        if len(text) > 50:
                            continue
                        for vt in self._VERIFICATION_BUTTON_TEXT:
                            if vt in text:
                                logger.info(f"Verification button text found: '{text}' - classifying as id_verification")
                                signals.append(f"verification_button_text:{vt}")
                                return "id_verification"
                    except Exception:
                        continue

            url_before = page.url
            inputs_before = len(await page.query_selector_all('input:visible, select:visible'))
            iframes_before = len(await page.query_selector_all('iframe:visible'))

            clicked = False
            if enter_btn:
                try:
                    logger.info(f"Clicking enter/agree button: {enter_selector}")
                    signals.append(f"enter_button_clicked:{enter_selector}")
                    await enter_btn.click(timeout=3000)
                    clicked = True
                except Exception:
                    pass

            if not clicked:
                try:
                    for provider_sel, provider_name in [
                        ("#pumpVerifyModal", "pumpverify"),
                        ("[class*='pump-verify']", "pumpverify"),
                    ]:
                        prov_elem = await page.query_selector(provider_sel)
                        if prov_elem and await prov_elem.is_visible():
                            logger.info(f"Provider modal detected: {provider_name} - classifying as id_verification")
                            signals.append(f"provider_modal:{provider_name}")
                            return "id_verification"
                except Exception:
                    pass

                has_content = await self._has_visible_main_content(page)
                if has_content:
                    logger.info("No button found but content visible - classifying as click_through")
                    return "click_through"

                for popup_selector in ADULT_AV_POPUP_SELECTORS:
                    try:
                        popup_elem = await page.query_selector(popup_selector)
                        if popup_elem and await popup_elem.is_visible():
                            popup_text = (await popup_elem.inner_text() or "").lower()
                            for phrase in self._VERIFICATION_PAGE_PHRASES:
                                if phrase in popup_text:
                                    logger.info(f"No button + verification language: '{phrase}' - classifying as id_verification")
                                    return "id_verification"
                    except Exception:
                        continue

                logger.info("No enter/agree button found in popup - defaulting to click_through")
                return "click_through"

            await page.wait_for_timeout(3000)

            current_url = page.url.lower()
            for pattern in self._VERIFICATION_URL_PATTERNS:
                if pattern in current_url and pattern not in url_before.lower():
                    logger.info(f"URL navigated to verification page: {current_url}")
                    return "id_verification"

            iframes = await page.query_selector_all('iframe:visible')
            if len(iframes) > iframes_before:
                for iframe in iframes:
                    try:
                        src = await iframe.get_attribute("src") or ""
                        verification_hints = ["yoti", "veriff", "jumio", "sumsub", "onfido", "persona", "verify", "age-check"]
                        if any(hint in src.lower() for hint in verification_hints):
                            logger.info(f"Verification iframe detected: {src}")
                            return "id_verification"
                    except Exception:
                        continue

            for selector in self._PROVIDER_WIDGET_SELECTORS:
                try:
                    widget = await page.query_selector(selector)
                    if widget and await widget.is_visible():
                        logger.info(f"Provider widget detected: {selector}")
                        return "id_verification"
                except Exception:
                    continue

            await page.wait_for_timeout(2000)
            for selector in self._PROVIDER_WIDGET_SELECTORS:
                try:
                    widget = await page.query_selector(selector)
                    if widget and await widget.is_visible():
                        logger.info(f"Lazy-loaded provider widget (delayed): {selector}")
                        return "id_verification"
                except Exception:
                    continue

            iframe_signals = await self._check_iframes_for_av(page)
            if iframe_signals:
                logger.info(f"AV detected in iframe post-click: {iframe_signals[0].get('evidence', '')}")
                return "id_verification"

            popup_still_visible = False
            for popup_selector in ADULT_AV_POPUP_SELECTORS:
                try:
                    popup = await page.query_selector(popup_selector)
                    if popup and await popup.is_visible():
                        popup_still_visible = True
                        break
                except Exception:
                    continue

            if not popup_still_visible:
                await page.wait_for_timeout(2000)
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout=3000)
                except Exception:
                    pass

                for selector in self._PROVIDER_WIDGET_SELECTORS:
                    try:
                        widget = await page.query_selector(selector)
                        if widget and await widget.is_visible():
                            logger.info(f"Lazy-loaded provider widget after dismiss: {selector}")
                            return "id_verification"
                    except Exception:
                        continue

                iframes = await page.query_selector_all('iframe:visible')
                for iframe in iframes:
                    try:
                        src = (await iframe.get_attribute("src") or "").lower()
                        hints = ["yoti", "veriff", "jumio", "sumsub", "onfido",
                                 "persona", "verify", "age-check", "verifymyage"]
                        if any(h in src for h in hints):
                            logger.info(f"Lazy-loaded verification iframe: {src}")
                            return "id_verification"
                    except Exception:
                        continue

                iframe_signals = await self._check_iframes_for_av(page)
                if iframe_signals:
                    logger.info(f"AV in iframe after dismiss: {iframe_signals[0].get('evidence', '')}")
                    return "id_verification"

                post_dismiss_url = page.url.lower()
                if post_dismiss_url != url_before.lower():
                    for pattern in self._VERIFICATION_URL_PATTERNS:
                        if pattern in post_dismiss_url and pattern not in url_before.lower():
                            logger.info(f"Navigated to verification page after dismiss: {post_dismiss_url}")
                            return "id_verification"

                if await self._is_blocking_interstitial(page):
                    logger.info("Blocking interstitial after modal dismiss - id_verification")
                    return "id_verification"

                new_popup = await self._check_existing_popups(page)
                if new_popup["popup_detected"]:
                    logger.info(f"New AV popup after modal dismiss: {new_popup['method']}")
                    return await self._classify_popup_enforcement(page, signals)

                if await self._detect_login_wall(page):
                    try:
                        wall_text = await page.inner_text("body") or ""
                    except Exception:
                        wall_text = ""
                    enforcement, aw_signal = self._classify_login_wall(wall_text)
                    logger.info(f"Account/registration wall behind dismissed splash -> {enforcement}")
                    signals.append("login_wall")
                    signals.append(f"{aw_signal}:behind_splash")
                    return enforcement

                logger.info("Modal dismissed after click - classifying as click_through")
                signals.append("modal_dismissed_after_click")
                return "click_through"

            gate_was_clicked = any(
                s.startswith("enter_button_clicked:") for s in signals
            )
            if not gate_was_clicked:
                all_buttons = await page.query_selector_all(
                    'button:visible, a:visible, [role="button"]:visible'
                )
                for btn in all_buttons:
                    try:
                        text = (await btn.inner_text() or "").strip().lower()
                        if len(text) > 50:
                            continue
                        for vt in self._VERIFICATION_BUTTON_TEXT:
                            if vt in text:
                                logger.info(f"Verification button text found post-click: '{text}' - id_verification")
                                return "id_verification"
                    except Exception:
                        continue

            await page.wait_for_timeout(2000)

            if not gate_was_clicked:
                all_buttons_recheck = await page.query_selector_all(
                    'button:visible, a:visible, [role="button"]:visible'
                )
                for btn in all_buttons_recheck:
                    try:
                        text = (await btn.inner_text() or "").strip().lower()
                        if len(text) > 50:
                            continue
                        for vt in self._VERIFICATION_BUTTON_TEXT:
                            if vt in text:
                                logger.info(f"Async verification button appeared post-click: '{text}' - id_verification")
                                signals.append(f"async_verification_button:{vt}")
                                return "id_verification"
                    except Exception:
                        continue

            for selector in self._PROVIDER_WIDGET_SELECTORS:
                try:
                    widget = await page.query_selector(selector)
                    if widget and await widget.is_visible():
                        logger.info(f"Async provider widget appeared: {selector}")
                        signals.append(f"async_provider_widget:{selector}")
                        return "id_verification"
                except Exception:
                    continue

            for popup_selector in ADULT_AV_POPUP_SELECTORS:
                try:
                    popup_elem = await page.query_selector(popup_selector)
                    if popup_elem and await popup_elem.is_visible():
                        popup_text = (await popup_elem.inner_text() or "").lower()
                        for phrase in self._VERIFICATION_PAGE_PHRASES:
                            if phrase in popup_text:
                                logger.info(f"Async verification language appeared: '{phrase}' - id_verification")
                                signals.append(f"async_verification_language:{phrase}")
                                return "id_verification"
                except Exception:
                    continue

            iframe_signals_recheck = await self._check_iframes_for_av(page)
            if iframe_signals_recheck:
                logger.info(f"Async AV iframe appeared: {iframe_signals_recheck[0].get('evidence', '')}")
                signals.append("async_av_iframe")
                return "id_verification"

            verification_input_selectors = [
                'input[type="date"]:visible',
                'input[type="file"]:visible',
                'select:visible',
                'input[placeholder*="birth"i]:visible',
                'input[placeholder*="DOB"i]:visible',
                'input[placeholder*="age"i]:visible',
                'input[name*="birth"i]:visible',
                'input[name*="dob"i]:visible',
                'input[name*="year"i]:visible',
                'input[name*="month"i]:visible',
                'input[name*="day"i]:visible',
            ]
            verification_inputs = 0
            for sel in verification_input_selectors:
                try:
                    elems = await page.query_selector_all(sel)
                    verification_inputs += len(elems)
                except Exception:
                    continue

            if verification_inputs > inputs_before:
                logger.info(f"Verification form inputs detected ({verification_inputs} DOB/file inputs) - id_verification")
                return "id_verification"

            account_selectors = [
                'input[type="email"]:visible',
                'input[type="password"]:visible',
                'input[name*="email"i]:visible',
                'input[name*="username"i]:visible',
                'input[placeholder*="email"i]:visible',
                'input[placeholder*="username"i]:visible',
            ]
            account_inputs = 0
            for sel in account_selectors:
                try:
                    elems = await page.query_selector_all(sel)
                    account_inputs += len(elems)
                except Exception:
                    continue

            if account_inputs >= 2:
                has_main_content = await self._has_visible_main_content(page)
                if not has_main_content:
                    try:
                        page_text = (await page.inner_text('body') or "").lower()
                        av_phrases = ["age verification", "verify your age", "verify my age",
                                      "required by law", "required by state law", "age-restricted"]
                        if any(p in page_text for p in av_phrases):
                            logger.info(f"Account-based verification with AV language ({account_inputs} account inputs) - id_verification")
                            return "id_verification"
                    except Exception:
                        pass
                else:
                    logger.info(f"Account inputs found ({account_inputs}) but main content visible - subscription form, not verification")

            biometric_selectors = [
                '[class*="face-scan"]:visible', '[class*="facescan"]:visible',
                '[class*="biometric"]:visible', '[class*="liveness"]:visible',
                '[class*="selfie"]:visible',
            ]
            for sel in biometric_selectors:
                try:
                    elem = await page.query_selector(sel)
                    if elem and await elem.is_visible():
                        logger.info(f"Biometric verification UI detected: {sel} - id_verification")
                        return "id_verification"
                except Exception:
                    continue

            try:
                page_text = (await page.inner_text('body') or "").lower()
                biometric_phrases = ["face scan", "facial verification", "scan my face",
                                     "biometric verification", "liveness check", "take a selfie"]
                for phrase in biometric_phrases:
                    if phrase in page_text:
                        logger.info(f"Biometric verification text detected: '{phrase}' - id_verification")
                        return "id_verification"
            except Exception:
                pass

            oauth_selectors = [
                'button:has-text("Sign in with Google"):visible',
                'button:has-text("Sign in with"):visible',
                'iframe[src*="accounts.google.com"]:visible',
            ]
            for sel in oauth_selectors:
                try:
                    elem = await page.query_selector(sel)
                    if elem and await elem.is_visible():
                        try:
                            page_text = (await page.inner_text('body') or "").lower()
                            if any(p in page_text for p in ["age verification", "verify your age", "verify my age"]):
                                logger.info(f"OAuth login with AV context: {sel} - id_verification")
                                return "id_verification"
                        except Exception:
                            pass
                except Exception:
                    continue

            has_content = await self._has_visible_main_content(page)
            if not has_content:
                for popup_selector in ADULT_AV_POPUP_SELECTORS:
                    try:
                        popup_elem = await page.query_selector(popup_selector)
                        if popup_elem and await popup_elem.is_visible():
                            popup_text = (await popup_elem.inner_text() or "").lower()
                            for phrase in self._VERIFICATION_PAGE_PHRASES:
                                if phrase in popup_text:
                                    logger.info(f"Persistent popup + verification language: '{phrase}' - classifying as id_verification")
                                    return "id_verification"
                    except Exception:
                        continue

            if not has_content:
                is_http_error = False
                try:
                    page_text = (await page.inner_text("body") or "").lower()
                    http_error_phrases = [
                        "http error", "400 bad request", "403 forbidden",
                        "404 not found", "500 internal server error",
                        "502 bad gateway", "503 service unavailable",
                        "this page isn't working", "this page isn\u2019t working",
                    ]
                    for phrase in http_error_phrases:
                        if phrase in page_text:
                            is_http_error = True
                            break
                except Exception:
                    pass

                if is_http_error:
                    logger.info("Popup persists + HTTP error page - classifying as click_through (not a real gate)")
                    signals.append("popup_persists_http_error")
                    return "click_through"

                try:
                    matched_geo_pattern = next(
                        (p.pattern for p in COMPILED_GEO_PATTERNS if p.search(page_text)),
                        None,
                    )
                except Exception:
                    matched_geo_pattern = None
                if matched_geo_pattern:
                    logger.info(f"Popup persists + geo-block text matched ({matched_geo_pattern[:60]!r}) - classifying as geo_block")
                    signals.append(f"popup_persists_geo_block_text:{matched_geo_pattern[:80]}")
                    return "geo_block"

                logger.info("Popup persists + no content visible - classifying as id_verification (blocking gate)")
                signals.append("popup_persists_blocking_no_content")
                return "id_verification"

            logger.info("Popup still visible but no verification elements - classifying as click_through")
            signals.append("popup_persists_no_verification_elements")
            return "click_through"

        except Exception as e:
            logger.warning(f"Error during enforcement classification: {e}")
            return "click_through"

    _PLATFORM_OPERATORS = [
        "aylo", "mindgeek", "probiller", "licensing ip international",
        "hammy media",
    ]
    _INTERSTITIAL_FOOTER_TERMS = [
        "privacy notice", "content removal", "anti-trafficking",
        "terms and conditions", "cookie preferences",
    ]

    async def _is_blocking_interstitial(self, page: Page) -> bool:
        """True if the page is a content-free blocking interstitial (footer-only platform page or a sparse 18+ disclaimer)."""
        try:
            body_text = await page.inner_text('body')
            body_lower = body_text.lower()

            has_platform = any(op in body_lower for op in self._PLATFORM_OPERATORS)
            if has_platform:
                footer_matches = sum(1 for t in self._INTERSTITIAL_FOOTER_TERMS if t in body_lower)
                if footer_matches >= 2:
                    try:
                        all_links = await page.query_selector_all('a:visible')
                        if len(all_links) <= 25:
                            logger.info("Blocking interstitial: known platform + footer-only")
                            return True
                    except Exception:
                        pass

            try:
                visible_links = len(await page.query_selector_all('a:visible'))
                visible_images = len(await page.query_selector_all('img:visible'))
            except Exception:
                return False

            if visible_links < 12 and visible_images < 4:
                adult_indicators = [
                    '18+', 'adult content', 'over 18', 'sexually explicit',
                    'age verification', 'adult website', 'adult entertainment',
                    'contains adult', 'you are over 18', 'you acknowledge',
                ]
                has_adult_text = any(term in body_lower for term in adult_indicators)
                if has_adult_text:
                    try:
                        tos_found = False
                        for tos_sel in [
                            'input[type="checkbox"]:visible',
                            'input[type="checkbox"]',
                            'label:has(input[type="checkbox"])',
                            '[class*="checkbox"]:visible',
                            '[class*="terms"]:visible',
                            '[class*="tos"]:visible',
                        ]:
                            try:
                                elems = await page.query_selector_all(tos_sel)
                                if len(elems) > 0:
                                    tos_found = True
                                    break
                            except Exception:
                                continue
                        if not tos_found:
                            try:
                                full_text = await page.evaluate("() => document.body?.textContent || ''")
                                if "i certify" in full_text.lower():
                                    tos_found = True
                            except Exception:
                                if "i certify" in body_lower:
                                    tos_found = True
                        if tos_found:
                            logger.info("Not a blocking interstitial: TOS/checkbox page detected")
                            return False
                    except Exception:
                        pass

                    content_selectors = [
                        'a[href*="/video/"]', 'a[href*="/videos/"]',
                        '.video-card', '.thumb', '.video-thumb',
                        '.cam-list', '.room_list', '.performer',
                        'img[src*="thumb"]',
                    ]
                    for selector in content_selectors:
                        try:
                            elems = await page.query_selector_all(selector)
                            for elem in elems[:3]:
                                if await elem.is_visible():
                                    return False
                        except Exception:
                            continue
                    logger.info(f"Blocking interstitial: few elements (links={visible_links}, images={visible_images}) + adult text")
                    return True

            return False
        except Exception as e:
            logger.warning(f"Error checking for blocking interstitial: {e}")
            return False

    async def _check_iframes_for_av(self, page: Page) -> List[Dict[str, Any]]:
        """Scan child frames for AV signals (provider-domain URLs, verification buttons, DOB/file inputs)."""
        signals: List[Dict[str, Any]] = []
        for frame in page.frames:
            if frame == page.main_frame:
                continue
            frame_url = frame.url.lower()

            for domain in self._AV_PROVIDER_DOMAINS:
                if domain in frame_url:
                    signals.append({
                        "type": "provider",
                        "name": f"iframe_provider:{domain.split('.')[0]}",
                        "evidence": f"iframe src contains {domain}",
                        "location": f"iframe:{frame_url[:200]}",
                    })
                    break

            try:
                frame_buttons = await frame.query_selector_all(
                    'button:visible, a:visible, [role="button"]:visible'
                )
                for btn in frame_buttons[:20]:
                    try:
                        text = (await btn.inner_text() or "").strip().lower()
                        if len(text) > 50:
                            continue
                        for vt in self._VERIFICATION_BUTTON_TEXT:
                            if vt in text:
                                signals.append({
                                    "type": "form",
                                    "name": "iframe_verification_button",
                                    "evidence": f"Button in iframe: '{text}'",
                                    "location": f"iframe:{frame_url[:200]}",
                                })
                                return signals
                    except Exception:
                        continue

                av_inputs = await frame.query_selector_all(
                    'input[type="date"], input[type="file"], '
                    'input[name*="birth" i], input[name*="dob" i]'
                )
                if av_inputs:
                    signals.append({
                        "type": "form",
                        "name": "iframe_verification_form",
                        "evidence": f"{len(av_inputs)} verification inputs in iframe",
                        "location": f"iframe:{frame_url[:200]}",
                    })
            except Exception:
                pass

        return signals

    async def _dismiss_cookie_consent(self, page: Page) -> bool:
        """Dismiss cookie-consent banners without touching AV popups; True if one was dismissed."""
        for selector in [
            '#onetrust-accept-btn-handler',
            '#CybotCookiebotDialogBodyLevelOptinAllowAll',
            '#CybotCookiebotDialogBodyButtonAccept',
            '.qc-cmp2-summary-buttons button[mode="primary"]',
            '#didomi-notice-agree-button',
            '.fc-cta-consent',
            '#consent_wall_optin',
            '#ez-accept-all',
            '.cmp-accept-all',
        ]:
            try:
                btn = await page.query_selector(selector)
                if btn and await btn.is_visible():
                    await btn.click(timeout=2000)
                    logger.debug(f"Dismissed cookie consent via CMP: {selector}")
                    await page.wait_for_timeout(500)
                    return True
            except Exception:
                continue

        for selector in [
            '[class*="cookie-consent"] button:has-text("Accept")',
            '[class*="cookie-banner"] button:has-text("Accept")',
            '[class*="cookie-notice"] button:has-text("Accept")',
            '[id*="cookie-consent"] button:has-text("Accept")',
            '[id*="cookie-banner"] button:has-text("Accept")',
            '[class*="cookieConsent"] button:has-text("Accept")',
            '[class*="CookieBanner"] button:has-text("Accept")',
            '[class*="gdpr"] button:has-text("Accept")',
        ]:
            try:
                btn = await page.query_selector(selector)
                if btn and await btn.is_visible():
                    await btn.click(timeout=2000)
                    logger.debug(f"Dismissed cookie consent via container: {selector}")
                    await page.wait_for_timeout(500)
                    return True
            except Exception:
                continue

        for selector in [
            'button:has-text("Accept cookies")',
            'button:has-text("Accept all cookies")',
            'a:has-text("Accept cookies")',
            'a:has-text("Accept all cookies")',
            'button:has-text("Accept All Cookies")',
        ]:
            try:
                btn = await page.query_selector(selector)
                if btn and await btn.is_visible():
                    await btn.click(timeout=2000)
                    logger.debug(f"Dismissed cookie consent via text: {selector}")
                    await page.wait_for_timeout(500)
                    return True
            except Exception:
                continue

        return False

    async def _detect_overlay_popup(self, page: Page) -> Dict[str, Any]:
        """Detect AV popups by visual traits when class names are obfuscated: large high-z overlays with age text, scroll-lock, or open dialogs."""
        result = {
            "popup_detected": False,
            "popup_html": "",
            "method": None,
            "signals": [],
        }

        try:
            overlay_data = await page.evaluate("""() => {
                const viewport = { w: window.innerWidth, h: window.innerHeight };
                const vpArea = viewport.w * viewport.h;
                if (vpArea === 0) return { overlays: [], openDialogs: [], scrollLocked: false, hasModalClass: false };

                const bodyStyle = window.getComputedStyle(document.body);

                const ageRe = /\\b(18\\+|21\\+|over\\s*(18|21)|are\\s+you\\s+(18|21)|must\\s+be\\s+(18|21)|adult\\s+content|age\\s*verif|confirm.*age|sexually\\s+explicit|enter.*site.*adult|i\\s+am\\s+(18|21)|you\\s+are\\s+over|by\\s+entering|legal\\s+age)\\b/i;

                const scrollLocked = bodyStyle.overflow === 'hidden' || bodyStyle.overflowY === 'hidden';
                const bodyClasses = Array.from(document.body.classList);
                const hasModalClass = bodyClasses.some(c =>
                    /modal|overlay|popup|no-?scroll|locked|age-?gate|disclaimer/i.test(c)
                );

                const overlays = [];
                const candidates = document.querySelectorAll('div, section, aside, dialog, [role="dialog"], [role="alertdialog"]');
                for (const el of candidates) {
                    try {
                        const style = window.getComputedStyle(el);
                        if (style.display === 'none' || style.visibility === 'hidden') continue;

                        const rect = el.getBoundingClientRect();
                        if (rect.width === 0 || rect.height === 0) continue;

                        const coverage = (rect.width * rect.height) / vpArea;
                        const zIndex = parseInt(style.zIndex) || 0;
                        const isPositioned = ['fixed', 'absolute'].includes(style.position);

                        const isHighZ = zIndex > 1000 && coverage > 0.1;
                        const isLargeOverlay = isPositioned && coverage > 0.3;

                        if (isHighZ || isLargeOverlay) {
                            const text = (el.textContent || '').substring(0, 500);
                            if (ageRe.test(text)) {
                                // Skip overlays with ad-related class/id
                                const clsId = ((typeof el.className === 'string' ? el.className : '') + ' ' + (el.id || '')).toLowerCase();
                                if (/\b(ad[_-]?(overlay|container|wrapper|modal)|banner[_-]?ad|pop[_-]?(under|over)|exo|juicy|traffic|clickadu|propeller)\b/i.test(clsId)) {
                                    continue;
                                }
                                // Skip overlays where age text is incidental (ad copy)
                                const fullText = (el.textContent || '').substring(0, 1000);
                                const ageMatchCount = (fullText.match(new RegExp(ageRe.source, 'gi')) || []).length;
                                const wordCount = fullText.split(/\\s+/).length;
                                if (wordCount > 50 && ageMatchCount <= 1) {
                                    continue;
                                }
                                overlays.push({
                                    tag: el.tagName, zIndex: zIndex,
                                    coverage: coverage.toFixed(2),
                                    position: style.position,
                                    text: text.substring(0, 150),
                                    cls: (typeof el.className === 'string' ? el.className : '').substring(0, 100),
                                    id: el.id || ''
                                });
                            }
                        }
                    } catch(e) { continue; }
                }

                const openDialogs = [];
                for (const d of document.querySelectorAll('dialog[open]')) {
                    try {
                        const text = (d.textContent || '').substring(0, 500);
                        if (ageRe.test(text)) {
                            openDialogs.push({ text: text.substring(0, 150) });
                        }
                    } catch(e) { continue; }
                }

                return { scrollLocked, hasModalClass, overlays, openDialogs };
            }""")

            if overlay_data.get("overlays"):
                best = overlay_data["overlays"][0]
                _ad_indicators = [
                    "exoclick", "juicyads", "trafficjunky", "trafficfactory",
                    "clickadu", "propellerads", "ad-overlay", "ad_overlay",
                    "adcontainer", "banner-ad", "popunder",
                ]
                cls_id = (best.get("cls", "") + " " + best.get("id", "")).lower()
                if any(ind in cls_id for ind in _ad_indicators):
                    logger.info(f"JS overlay skipped - ad indicator in class/id: {cls_id[:80]}")
                else:
                    result["popup_detected"] = True
                    result["method"] = f"js_overlay:z{best.get('zIndex', 0)}_cov{best.get('coverage', '?')}"
                    result["popup_html"] = best.get("text", "")
                    logger.info(f"JS overlay popup detected: {result['method']}")
                    return result

            if overlay_data.get("openDialogs"):
                result["popup_detected"] = True
                result["method"] = "js_dialog_open"
                result["popup_html"] = overlay_data["openDialogs"][0].get("text", "")
                logger.info("JS open dialog with age text detected")
                return result

            if overlay_data.get("scrollLocked") and overlay_data.get("hasModalClass"):
                result["popup_detected"] = True
                result["method"] = "js_scroll_lock"
                logger.info("JS scroll lock + modal class detected")
                return result

        except Exception as e:
            logger.debug(f"JS overlay detection error: {e}")

        return result

    _AV_POPUP_CONFIRM_PHRASES = [
        "are you over 18", "are you 18", "are you at least 18",
        "over 18", "under 18", "18+", "18 +", "21+",
        "verify your age", "verify my age", "age verification",
        "age-restricted", "age restricted",
        "years of age", "years old",
        "this site contains", "this website contains",
        "adult content", "sexually explicit", "explicit material",
        "i am over", "i'm over", "i am 18", "i'm 18",
        "not available in your", "blocked in your",
        "disabled access", "restricted access",
        "state law", "by law", "required by",
        "parental advisory", "parental control",
    ]

    async def _check_existing_popups(self, page: Page) -> Dict[str, Any]:
        """Fast check for an AV popup already visible on load, skipping the costly video-click path."""
        result = {
            "popup_detected": False,
            "popup_html": "",
            "method": None,
            "signals": [],
        }

        for popup_selector in ADULT_AV_POPUP_SELECTORS:
            try:
                existing = await page.query_selector(popup_selector)
                if existing and await existing.is_visible():
                    try:
                        popup_text = (await existing.inner_text() or "").strip().lower()
                    except Exception:
                        popup_text = ""

                    if popup_text and len(popup_text) < 500 and "cookie" in popup_text:
                        _cookie_consent_indicators = (
                            "cookie policy", "privacy policy", "preferences",
                            "consent", "functional cookie", "local storage",
                        )
                        if "verify" not in popup_text or any(
                            ci in popup_text for ci in _cookie_consent_indicators
                        ):
                            logger.debug(f"Skipping cookie consent popup: {popup_selector}")
                            continue

                    is_generic = (
                        popup_selector.startswith('[class*=')
                        or popup_selector.startswith(':has-text(')
                    )
                    if is_generic and popup_text and len(popup_text) > 2000:
                        logger.debug(
                            f"Skipping generic match - element too large "
                            f"({len(popup_text)} chars): {popup_selector}"
                        )
                        continue

                    if popup_selector.startswith('[class*=') and popup_text:
                        has_av_keyword = any(
                            kw in popup_text
                            for kw in self._AV_POPUP_CONFIRM_PHRASES
                        )
                        if not has_av_keyword:
                            logger.debug(
                                f"Skipping popup - no AV keywords in text "
                                f"({popup_selector}): {popup_text[:80]}..."
                            )
                            continue

                    try:
                        bbox = await existing.bounding_box()
                        if bbox:
                            vp = page.viewport_size or {"width": 1280, "height": 800}
                            popup_area = bbox["width"] * bbox["height"]
                            vp_area = vp["width"] * vp["height"]
                            coverage = popup_area / vp_area if vp_area > 0 else 0
                            if coverage < 0.03:
                                logger.debug(
                                    f"Skipping popup - too small to block "
                                    f"(coverage={coverage:.1%}, "
                                    f"{bbox['width']:.0f}x{bbox['height']:.0f}): "
                                    f"{popup_selector}"
                                )
                                continue
                    except Exception:
                        pass

                    result["popup_detected"] = True
                    result["method"] = f"existing:{popup_selector}"
                    try:
                        result["popup_html"] = await existing.inner_html()
                    except Exception:
                        pass
                    return result
            except Exception:
                continue

        return result

    def _check_hidden_av_modals(self, html: str) -> Dict[str, Any]:
        """Detect AV modals present in HTML but CSS-hidden (e.g., SpankBang)."""
        result = {"popup_detected": False, "popup_html": "", "method": None, "signals": []}

        HIDDEN_AV_PATTERNS = [
            {
                "required_all": ['data-testid="av-registration-modal"', '/users/verify_age/'],
                "required_any": ["Start Age Verification", "requires age verification"],
                "method": "hidden_av_modal:av_registration",
            },
            {
                "required_all": ['id="register-age-verification"'],
                "required_any": ["verify_age", "verify-age", "age verification"],
                "method": "hidden_av_modal:register_age_verification",
            },
        ]

        for pattern in HIDDEN_AV_PATTERNS:
            if all(p in html for p in pattern["required_all"]):
                if any(p in html for p in pattern["required_any"]):
                    result["popup_detected"] = True
                    result["method"] = pattern["method"]
                    idx = html.find(pattern["required_all"][0])
                    if idx >= 0:
                        result["popup_html"] = html[max(0, idx - 100):min(len(html), idx + 500)]
                    return result
        return result

    async def _try_video_click_detection(self, page: Page) -> Dict[str, Any]:
        """Click video thumbnails to trigger AV popups that only appear on play, not on load."""
        result = {
            "popup_detected": False,
            "popup_html": "",
            "method": None,
            "signals": [],
        }

        for video_selector in VIDEO_CONTENT_SELECTORS:
            try:
                video_elem = await page.query_selector(video_selector)
                if not video_elem:
                    continue

                if not await video_elem.is_visible():
                    continue

                logger.debug(f"Found video element with selector: {video_selector}")

                url_before_click = page.url

                try:
                    await video_elem.click(timeout=3000)
                except Exception as e:
                    logger.debug(f"Click failed for {video_selector}: {e}")
                    continue

                await page.wait_for_timeout(1500)

                for popup_selector in ADULT_AV_POPUP_SELECTORS:
                    try:
                        popup = await page.query_selector(popup_selector)
                        if popup and await popup.is_visible():
                            logger.info(f"AV popup detected after clicking video: {popup_selector}")
                            result["popup_detected"] = True
                            result["method"] = f"video_click:{video_selector}"
                            try:
                                result["popup_html"] = await popup.inner_html()
                            except Exception:
                                pass
                            return result
                    except Exception:
                        continue

                current_url = page.url.lower()
                av_url_patterns = ["/age", "/verify", "/adult", "/18", "/21", "/restricted"]
                for pattern in av_url_patterns:
                    if pattern in current_url:
                        logger.info(f"Navigated to AV URL after video click: {current_url}")
                        result["popup_detected"] = True
                        result["method"] = f"url_redirect:{pattern}"
                        return result

                url_after_click = page.url.split('#')[0]
                if url_after_click != url_before_click.split('#')[0]:
                    try:
                        await page.go_back(timeout=3000)
                        await page.wait_for_timeout(1000)
                    except Exception:
                        pass

            except Exception as e:
                logger.debug(f"Error with video selector {video_selector}: {e}")
                continue

        return result


async def scan_url_across_states(
    url: str,
    states: Optional[List[str]] = None,
    settings: Optional[Settings] = None,
    screenshot_dir: Optional[Path] = None,
    proxies: Optional[Dict[str, ProxyConfig]] = None,
    use_proxies: bool = False,
    proxy_credentials: Optional[ProxyCredentials] = None,
    progress_callback: Optional[callable] = None,
) -> GeoScanResult:
    """Scan a URL across multiple states."""
    async with GeoScanner(
        settings=settings,
        screenshot_dir=screenshot_dir,
        proxies=proxies,
        use_proxies=use_proxies,
        proxy_credentials=proxy_credentials,
    ) as scanner:
        return await scanner.scan_url(
            url=url,
            states=states,
            progress_callback=progress_callback,
        )
