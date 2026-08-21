"""Async web crawler using Playwright."""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Callable
from urllib.parse import urlparse

from playwright.async_api import async_playwright, Browser, Page, Error as PlaywrightError

from .config import Settings, get_settings
from .utils.rate_limiter import AdaptiveRateLimiter
from .utils.retry import retry_with_backoff, RetryError
from .deep_scan import perform_deep_scan

logger = logging.getLogger(__name__)


@dataclass
class CrawlResult:
    url: str
    success: bool
    html: str = ""
    final_url: str = ""
    status_code: int = 0
    scripts: List[str] = field(default_factory=list)
    network_requests: List[str] = field(default_factory=list)
    cookies: List[str] = field(default_factory=list)
    screenshot_path: Optional[str] = None
    error: Optional[str] = None
    load_time_ms: int = 0
    deep_scan: Optional[Dict] = None


class Crawler:
    """Async web crawler with rate limiting, retries, and network interception."""

    def __init__(self, settings: Optional[Settings] = None, deep_scan: bool = False):
        self.settings = settings or get_settings()
        self.deep_scan = deep_scan
        self.rate_limiter = AdaptiveRateLimiter(
            requests_per_second=self.settings.rate_limit,
            burst_size=5,
        )
        self._browser: Optional[Browser] = None
        self._playwright = None
        self._semaphore: Optional[asyncio.Semaphore] = None

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.stop()

    async def start(self) -> None:
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=self.settings.headless,
        )
        self._semaphore = asyncio.Semaphore(self.settings.concurrency)
        logger.info(f"Crawler started with concurrency={self.settings.concurrency}")

    async def stop(self) -> None:
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._playwright:
            await self._playwright.stop()
            self._playwright = None
        logger.info("Crawler stopped")

    async def crawl(self, url: str) -> CrawlResult:
        if not self._browser:
            raise RuntimeError("Crawler not started. Use 'async with' or call start()")

        async with self._semaphore:
            await self.rate_limiter.acquire(url)

            try:
                result = await retry_with_backoff(
                    self._crawl_page,
                    url,
                    max_retries=self.settings.retry_count,
                    initial_delay=self.settings.retry_delay,
                    retryable_exceptions=(PlaywrightError, TimeoutError, ConnectionError),
                )
                return result
            except RetryError as e:
                logger.error(f"Failed to crawl {url} after retries: {e.last_exception}")
                return CrawlResult(
                    url=url,
                    success=False,
                    error=str(e.last_exception),
                )

    AGE_GATE_SELECTORS = [
        '[id*="age-gate"]',
        '[id*="agegate"]',
        '[id*="age_gate"]',
        '[id*="age-verify"]',
        '[id*="age-verification"]',
        '[id*="av-modal"]',
        '[id*="adult-modal"]',
        '[id="disclaimer"]',
        '[class*="age-gate"]',
        '[class*="agegate"]',
        '[class*="age-verify"]',
        '[class*="age-verification"]',
        '[class*="age-modal"]',
        '[class*="adult-verification"]',
        '[class*="disclaimer_background"]',
        '[class*="disclaimer_message"]',
        '[class*="disclaimer-enter"]',
        '[class*="disclaimer-opened"]',
        '[class*="content-warning"]',
        '[class*="nsfw-warning"]',
        '[class*="adult-warning"]',
        '[data-age-gate]',
        '[data-age-verification]',
        '[data-adult-content]',
        '[data-disclaimer]',
        '.modal:has-text("age")',
        '.modal:has-text("21")',
        '.modal:has-text("18")',
        'dialog:has-text("age")',
    ]

    async def _crawl_page(self, url: str) -> CrawlResult:
        """Crawl a single page and return its result."""
        import time
        start_time = time.monotonic()

        context = await self._browser.new_context(
            viewport={"width": 1920, "height": 1080},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            locale="en-US",
            timezone_id="America/New_York",
            geolocation={"latitude": 40.7128, "longitude": -74.0060},
            permissions=["geolocation"],
            java_script_enabled=True,
        )

        try:
            page = await context.new_page()

            await page.add_init_script("""
                // Remove webdriver property
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined,
                });
                // Add plugins to look more like a real browser
                Object.defineProperty(navigator, 'plugins', {
                    get: () => [1, 2, 3, 4, 5],
                });
                // Add languages
                Object.defineProperty(navigator, 'languages', {
                    get: () => ['en-US', 'en'],
                });
            """)

            network_requests: List[str] = []
            scripts: List[str] = []

            async def handle_request(request):
                network_requests.append(request.url)
                if request.resource_type == "script":
                    scripts.append(request.url)

            page.on("request", handle_request)

            response = await page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=self.settings.timeout,
            )

            await page.wait_for_timeout(self.settings.wait_for_navigation)

            await self._wait_for_age_gate(page)

            status_code = response.status if response else 0

            self.rate_limiter.report_response(url, status_code)

            html = await page.content()
            final_url = page.url

            cookies = await context.cookies()
            cookie_names = list({c["name"] for c in cookies})

            screenshot_path = None
            if self.settings.screenshots:
                self.settings.screenshot_dir.mkdir(parents=True, exist_ok=True)
                domain = urlparse(url).netloc.replace(".", "_")
                screenshot_path = str(self.settings.screenshot_dir / f"{domain}.png")
                await page.screenshot(path=screenshot_path, full_page=False)

            deep_scan_result = None
            if self.deep_scan:
                logger.debug(f"Performing deep scan for {url}")
                try:
                    deep_result = await perform_deep_scan(
                        page=page,
                        context=context,
                        base_url=url,
                        timeout=self.settings.timeout,
                    )
                    deep_scan_result = deep_result.to_dict()

                    if deep_result.additional_html:
                        add_html = deep_result.additional_html[:100000]
                        html += "\n<!-- DEEP SCAN CONTENT -->\n" + add_html
                    if deep_result.additional_scripts:
                        scripts = list(set(scripts) | set(deep_result.additional_scripts))
                    if deep_result.additional_cookies:
                        cookie_names = list(set(cookie_names) | set(deep_result.additional_cookies))

                    logger.debug(f"Deep scan complete: av_triggered={deep_result.av_triggered}, method={deep_result.av_trigger_method}")
                except Exception as e:
                    logger.warning(f"Deep scan failed for {url}: {e}")
                    deep_scan_result = {"error": str(e)}

            load_time = int((time.monotonic() - start_time) * 1000)

            return CrawlResult(
                url=url,
                success=True,
                html=html,
                final_url=final_url,
                status_code=status_code,
                scripts=scripts,
                network_requests=network_requests,
                cookies=cookie_names,
                screenshot_path=screenshot_path,
                load_time_ms=load_time,
                deep_scan=deep_scan_result,
            )

        finally:
            try:
                await context.close()
            except Exception as e:
                logger.warning(f"Failed to close browser context: {e}")

    async def _wait_for_age_gate(self, page: Page, timeout: int = 3000) -> bool:
        """Wait for JS-rendered age gate elements to appear."""
        combined_selector = ", ".join(self.AGE_GATE_SELECTORS)

        try:
            await page.wait_for_selector(
                combined_selector,
                timeout=timeout,
                state="visible"
            )
            logger.debug(f"Age gate element detected on {page.url}")
            return True
        except Exception:
            return False

    async def crawl_many(
        self,
        urls: List[str],
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> List[CrawlResult]:
        """Crawl multiple URLs concurrently."""
        total = len(urls)
        completed = 0
        results: List[CrawlResult] = []

        async def crawl_with_progress(url: str) -> CrawlResult:
            nonlocal completed
            result = await self.crawl(url)
            completed += 1
            if progress_callback:
                progress_callback(completed, total, url)
            return result

        tasks = [crawl_with_progress(url) for url in urls]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        final_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                final_results.append(CrawlResult(
                    url=urls[i],
                    success=False,
                    error=str(result),
                ))
            else:
                final_results.append(result)

        return final_results


async def crawl_urls(
    urls: List[str],
    settings: Optional[Settings] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> List[CrawlResult]:
    """Crawl several URLs with a throwaway Crawler."""
    async with Crawler(settings) as crawler:
        return await crawler.crawl_many(urls, progress_callback)
