"""Classify crawl results as age-verified from detected signals."""

import logging
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any
from enum import Enum

from bs4 import BeautifulSoup

from .crawler import CrawlResult
from .patterns.keywords import find_keywords
from .patterns.providers import detect_providers
from .patterns.forms import detect_form_elements, detect_modal_overlay
from .patterns.geo import detect_geo_restrictions
from .patterns.passive import detect_passive_indicators
from .config import Settings, get_settings

logger = logging.getLogger(__name__)


class SignalType(str, Enum):
    """Kinds of age-verification signal."""
    KEYWORD = "keyword"
    PROVIDER = "provider"
    FORM = "form"
    MODAL = "modal"
    GEO_BLOCK = "geo_block"
    PASSIVE = "passive"
    META_TAG = "meta_tag"
    URL_PATH = "url_path"
    DEEP_SCAN = "deep_scan"
    VIDEO_CLICK = "video_click"


@dataclass
class Signal:
    """One detected signal and its evidence."""
    signal_type: SignalType
    name: str
    evidence: str
    location: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.signal_type.value,
            "name": self.name,
            "evidence": self.evidence,
            "location": self.location,
        }


@dataclass
class DetectionResult:
    """Binary detection outcome plus the signals found."""
    url: str
    has_age_verification: bool
    signals: List[Signal] = field(default_factory=list)
    crawl_success: bool = True
    crawl_error: Optional[str] = None
    screenshot_path: Optional[str] = None
    scan_time_ms: int = 0

    @property
    def signal_count(self) -> int:
        return len(self.signals)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "url": self.url,
            "has_age_verification": self.has_age_verification,
            "av_detected": 1 if self.has_age_verification else 0,
            "signal_count": self.signal_count,
            "signals": [s.to_dict() for s in self.signals],
            "crawl_success": self.crawl_success,
            "crawl_error": self.crawl_error,
            "screenshot_path": self.screenshot_path,
            "scan_time_ms": self.scan_time_ms,
        }


class Detector:
    """Scan a crawl result for age-verification signals."""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()

    def analyze(self, crawl_result: CrawlResult) -> DetectionResult:
        """Classify one crawl result and return its signals."""
        if not crawl_result.success:
            return DetectionResult(
                url=crawl_result.url,
                has_age_verification=False,
                crawl_success=False,
                crawl_error=crawl_result.error,
                scan_time_ms=crawl_result.load_time_ms,
            )

        signals: List[Signal] = []
        soup = BeautifulSoup(crawl_result.html, "lxml")
        text_content = self._extract_text(soup)

        signals.extend(self._detect_keywords(text_content))
        signals.extend(self._detect_providers(crawl_result))
        signals.extend(self._detect_forms(soup))
        signals.extend(self._detect_modals(soup))
        signals.extend(self._detect_geo(text_content, crawl_result.html))
        signals.extend(self._detect_passive(crawl_result, text_content))
        signals.extend(self._detect_meta_and_url(soup, crawl_result))

        if crawl_result.deep_scan:
            signals.extend(self._detect_deep_scan(crawl_result.deep_scan))

        has_av = self._has_active_verification(signals)

        return DetectionResult(
            url=crawl_result.url,
            has_age_verification=has_av,
            signals=signals,
            crawl_success=True,
            screenshot_path=crawl_result.screenshot_path,
            scan_time_ms=crawl_result.load_time_ms,
        )

    def _detect_keywords(self, text: str) -> List[Signal]:
        """Detect age verification keywords."""
        signals = []
        matches = find_keywords(text)

        for match in matches.get("high", [])[:3]:
            signals.append(Signal(
                signal_type=SignalType.KEYWORD,
                name="high_confidence_keyword",
                evidence=match[:100],
                location="page_text",
            ))

        for match in matches.get("button", [])[:3]:
            signals.append(Signal(
                signal_type=SignalType.KEYWORD,
                name="button_confidence_keyword",
                evidence=match[:100],
                location="page_text",
            ))

        for match in matches.get("medium", [])[:2]:
            signals.append(Signal(
                signal_type=SignalType.KEYWORD,
                name="medium_confidence_keyword",
                evidence=match[:100],
                location="page_text",
            ))

        return signals

    def _detect_providers(self, crawl_result: CrawlResult) -> List[Signal]:
        """Detect AV provider SDKs."""
        signals = []
        detected = detect_providers(
            html=crawl_result.html,
            script_urls=crawl_result.scripts,
            network_urls=crawl_result.network_requests,
            cookies=crawl_result.cookies,
        )

        for provider in detected:
            matches = provider.get("matches", {})
            evidence_parts = []
            if matches.get("script"):
                evidence_parts.append("script")
            if matches.get("network"):
                evidence_parts.append("network")
            if matches.get("dom"):
                evidence_parts.append("dom")
            if matches.get("cookie"):
                evidence_parts.append("cookie")

            signals.append(Signal(
                signal_type=SignalType.PROVIDER,
                name=provider.get("provider", "unknown"),
                evidence=", ".join(evidence_parts),
                location="external_sdk",
            ))

        return signals

    def _detect_forms(self, soup: BeautifulSoup) -> List[Signal]:
        """Detect age verification form elements."""
        signals = []
        detected = detect_form_elements(soup)

        for form in detected:
            pattern = form.get("pattern", "")
            signals.append(Signal(
                signal_type=SignalType.FORM,
                name=pattern,
                evidence=form.get("description", "")[:200],
                location=f"form: {form.get('element', 'unknown')}",
            ))

        return signals

    def _detect_modals(self, soup: BeautifulSoup) -> List[Signal]:
        """Detect age gate modals/overlays."""
        signals = []
        result = detect_modal_overlay(soup)

        if result.get("detected"):
            has_av_buttons = result.get("av_buttons_found", False)
            is_full_page = result.get("is_full_page_gate", False)

            if has_av_buttons:
                evidence = "age_buttons_present"
            elif is_full_page:
                evidence = "full_page_overlay"
            else:
                evidence = "modal_with_age_text"

            elements = result.get("elements", [])
            if elements:
                elem = elements[0]
                location = f"<{elem.get('tag', 'div')} class='{elem.get('class', '')}' id='{elem.get('id', '')}'>"
            else:
                location = "modal_element"

            signals.append(Signal(
                signal_type=SignalType.MODAL,
                name="age_gate_modal",
                evidence=evidence,
                location=location[:200],
            ))

        return signals

    def _detect_geo(self, text: str, html: str) -> List[Signal]:
        """Detect geo-blocking/restrictions."""
        signals = []
        result = detect_geo_restrictions(text, html)

        if result.detected:
            for pattern in result.patterns_matched[:2]:
                signals.append(Signal(
                    signal_type=SignalType.GEO_BLOCK,
                    name="geo_restriction",
                    evidence=pattern[:100],
                    location="page_content",
                ))

        return signals

    def _detect_passive(self, crawl_result: CrawlResult, text: str) -> List[Signal]:
        """Detect passive AV indicators."""
        signals = []
        result = detect_passive_indicators(
            html=crawl_result.html,
            text=text,
            scripts=crawl_result.scripts,
            cookies=crawl_result.cookies,
        )

        if result.detected:
            for script in result.av_scripts_found[:2]:
                signals.append(Signal(
                    signal_type=SignalType.PASSIVE,
                    name="av_sdk_script",
                    evidence=script[:100],
                    location="script_url",
                ))

            for cookie in result.av_cookies_found[:2]:
                signals.append(Signal(
                    signal_type=SignalType.PASSIVE,
                    name="av_cookie",
                    evidence=cookie,
                    location="browser_cookie",
                ))

            if result.industry_detected:
                signals.append(Signal(
                    signal_type=SignalType.PASSIVE,
                    name="industry_indicator",
                    evidence=result.industry_detected,
                    location="content_analysis",
                ))

            for indicator in result.indicators:
                if indicator.get("type") == "js_config_av":
                    signals.append(Signal(
                        signal_type=SignalType.DEEP_SCAN,
                        name="js_av_config",
                        evidence=indicator.get("value", "unknown"),
                        location="page_javascript",
                    ))
                    break

        return signals

    def _detect_meta_and_url(self, soup: BeautifulSoup, crawl_result: CrawlResult) -> List[Signal]:
        """Detect adult-rating meta tags, age-gate URL paths, and title patterns."""
        signals = []

        for meta in soup.find_all("meta"):
            name = (meta.get("name") or meta.get("property") or "").lower()
            content = (meta.get("content") or "").lower()
            http_equiv = (meta.get("http-equiv") or "").lower()

            if "rating" in name and any(r in content for r in ["adult", "mature", "18+", "rta-"]):
                signals.append(Signal(
                    signal_type=SignalType.META_TAG,
                    name="adult_rating_meta",
                    evidence=f"{name}={content}",
                    location="<meta> tag",
                ))

            if "rta-5042-1996-1400-1577-rta" in content:
                signals.append(Signal(
                    signal_type=SignalType.META_TAG,
                    name="rta_label",
                    evidence="RTA-5042-1996-1400-1577-RTA",
                    location="<meta> tag",
                ))

            if "pics-label" in http_equiv and "icra" in content:
                signals.append(Signal(
                    signal_type=SignalType.META_TAG,
                    name="icra_label",
                    evidence=content[:100],
                    location="<meta http-equiv='pics-label'>",
                ))

        restricted_paths = ["/age-verify", "/age-gate", "/verify-age", "/adult-verify", "/agegate"]
        final_url = crawl_result.final_url.lower()

        for path in restricted_paths:
            if path in final_url:
                signals.append(Signal(
                    signal_type=SignalType.URL_PATH,
                    name="age_verification_url",
                    evidence=path,
                    location=crawl_result.final_url[:100],
                ))
                break

        title = soup.find("title")
        if title:
            title_text = title.get_text().lower()
            patterns = ["age verification", "verify your age", "18+ only", "21+ only", "adults only"]
            for pattern in patterns:
                if pattern in title_text:
                    signals.append(Signal(
                        signal_type=SignalType.META_TAG,
                        name="age_gate_title",
                        evidence=title_text[:100],
                        location="<title> tag",
                    ))
                    break

        return signals

    def _detect_deep_scan(self, deep_info: Dict) -> List[Signal]:
        """Turn a deep-scan interaction result into signals."""
        signals = []

        if deep_info.get("av_triggered"):
            signals.append(Signal(
                signal_type=SignalType.DEEP_SCAN,
                name=f"av_triggered_{deep_info.get('av_trigger_method', 'unknown')}",
                evidence=f"AV found during {deep_info.get('av_trigger_method', 'interaction')}",
                location=deep_info.get("av_page_url", "interaction_page")[:100],
            ))

        return signals

    def _has_active_verification(self, signals: List[Signal]) -> bool:
        """True if any signal actively gates the user (provider, form, modal, geo-block, video-click).

        Informational signals (keyword, deep_scan, url_path, meta_tag, passive) are recorded but
        never count as verification on their own.
        """
        active_types = {
            SignalType.PROVIDER,
            SignalType.FORM,
            SignalType.MODAL,
            SignalType.GEO_BLOCK,
            SignalType.VIDEO_CLICK,
        }

        for signal in signals:
            if signal.signal_type in active_types:
                return True

        return False

    def _extract_text(self, soup: BeautifulSoup) -> str:
        """Return page text, including button and input attribute text."""
        for element in soup(["script", "style", "noscript"]):
            element.decompose()

        text = soup.get_text(separator=" ", strip=True)

        for elem in soup.find_all(["button", "a", "input", "label"]):
            for attr in ["value", "placeholder", "aria-label", "title"]:
                if elem.get(attr):
                    text += " " + elem.get(attr)

        return text

    def analyze_many(self, crawl_results: List[CrawlResult]) -> List[DetectionResult]:
        """Analyze multiple crawl results."""
        return [self.analyze(result) for result in crawl_results]


def detect_age_verification(crawl_result: CrawlResult) -> DetectionResult:
    """Detect age verification for a single crawl result."""
    detector = Detector()
    return detector.analyze(crawl_result)
