#!/usr/bin/env python3
"""Compare age-verification behavior across US states."""

import asyncio
import json
import csv
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from enum import Enum

from .crawler import Crawler
from .geo_scan import GeoScanner
from .proxy_providers import get_oxylabs_credentials, get_proxy_url
from .patterns.passive import extract_targeted_states, detect_passive_indicators


class AVType(str, Enum):
    """Kind of age-verification behavior seen from a state."""
    HARD_VERIFICATION = "hard_verification"
    SOFT_VERIFICATION = "soft_verification"
    GEO_BLOCKED = "geo_blocked"
    CDN_BLOCKED = "cdn_blocked"
    CONFIGURED_NOT_SHOWN = "configured"
    NONE = "none"


@dataclass
class StateAVResult:
    """Result for a single state."""
    state_code: str
    state_name: str
    av_detected: bool
    av_type: AVType
    signals: List[str]
    signal_details: List[Dict]
    proxy_verified: bool = True
    proxy_ip: Optional[str] = None
    error: Optional[str] = None
    screenshot_path: Optional[str] = None


@dataclass
class SiteComparisonResult:
    """Comparison result for one site across all tested states."""
    url: str
    scan_timestamp: str

    config_states: List[str]
    config_raw: Optional[str] = None

    state_results: Dict[str, StateAVResult] = field(default_factory=dict)

    is_geo_targeted: bool = False
    av_states: List[str] = field(default_factory=list)
    no_av_states: List[str] = field(default_factory=list)
    blocked_states: List[str] = field(default_factory=list)
    cdn_blocked_states: List[str] = field(default_factory=list)
    av_type_summary: Dict[str, List[str]] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "url": self.url,
            "scan_timestamp": self.scan_timestamp,
            "config_states": self.config_states,
            "is_geo_targeted": self.is_geo_targeted,
            "av_states": self.av_states,
            "no_av_states": self.no_av_states,
            "blocked_states": self.blocked_states,
            "cdn_blocked_states": self.cdn_blocked_states,
            "av_type_summary": self.av_type_summary,
            "state_results": {
                code: {
                    "state_code": r.state_code,
                    "state_name": r.state_name,
                    "av_detected": r.av_detected,
                    "av_type": r.av_type.value,
                    "signals": r.signals,
                    "proxy_verified": r.proxy_verified,
                    "error": r.error,
                }
                for code, r in self.state_results.items()
            },
        }


def classify_av_type(signals: List[Dict]) -> AVType:
    """Pick an AVType from signals; cdn/geo block beats provider beats modal beats deep scan."""
    signal_types = set(s.get("type", "") for s in signals)

    if "cdn_block" in signal_types:
        return AVType.CDN_BLOCKED

    if "geo_block" in signal_types:
        return AVType.GEO_BLOCKED

    if "provider" in signal_types:
        for s in signals:
            if s.get("type") == "provider":
                evidence = s.get("evidence", "").lower()
                if any(p in evidence for p in ["yoti", "veriff", "jumio", "onfido", "verifymyage", "agechecker", "persona"]):
                    return AVType.HARD_VERIFICATION
        return AVType.SOFT_VERIFICATION

    if signal_types & {"modal", "keyword", "video_click"}:
        return AVType.SOFT_VERIFICATION

    if "deep_scan" in signal_types:
        return AVType.CONFIGURED_NOT_SHOWN

    return AVType.NONE


async def verify_proxy_location(state_code: str) -> Dict:
    """Check the proxy's exit IP resolves to the expected state."""
    from playwright.async_api import async_playwright

    creds = get_oxylabs_credentials()
    proxy = get_proxy_url(creds, state_code)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(proxy=proxy)
            page = await context.new_page()

            await page.goto("https://ipapi.co/json/", timeout=30000)
            content = await page.content()

            await browser.close()

            import re
            region_match = re.search(r'"region_code"\s*:\s*"([^"]+)"', content)
            ip_match = re.search(r'"ip"\s*:\s*"([^"]+)"', content)

            detected_state = region_match.group(1) if region_match else None
            detected_ip = ip_match.group(1) if ip_match else None

            return {
                "success": True,
                "expected_state": state_code,
                "detected_state": detected_state,
                "match": detected_state == state_code,
                "ip": detected_ip,
            }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "expected_state": state_code,
        }


async def phase1_config_scan(url: str) -> Dict:
    """Crawl the URL without a proxy and pull targeted states from the JS config."""
    async with Crawler() as crawler:
        result = await crawler.crawl(url)

        if not result.success:
            return {
                "success": False,
                "error": result.error,
                "states": [],
            }

        states = extract_targeted_states(result.html)

        passive = detect_passive_indicators(
            html=result.html,
            text="",
            scripts=result.scripts,
            cookies=result.cookies,
        )

        return {
            "success": True,
            "states": states,
            "passive_detected": passive.detected,
            "indicators": passive.indicators,
        }


async def phase2_verify_states(
    url: str,
    states: List[str],
    verify_proxies: bool = False,
    take_screenshots: bool = True,
) -> Dict[str, StateAVResult]:
    """Scan the URL from each state through the proxy and classify the AV type."""
    results = {}
    creds = get_oxylabs_credentials()

    async with GeoScanner(proxy_credentials=creds) as scanner:
        scan_result = await scanner.scan_url(
            url=url,
            states=states,
            include_control=False,
            parallel=True,
        )

        for code, state_result in scan_result.state_results.items():
            av_type = classify_av_type(state_result.signals)

            results[code] = StateAVResult(
                state_code=code,
                state_name=state_result.state_name,
                av_detected=state_result.av_detected,
                av_type=av_type,
                signals=[s.get("type", "") for s in state_result.signals],
                signal_details=state_result.signals,
                error=state_result.error,
                screenshot_path=state_result.screenshot_path,
            )

    if verify_proxies:
        for code in states:
            proxy_check = await verify_proxy_location(code)
            if code in results:
                results[code].proxy_verified = proxy_check.get("match", False)
                results[code].proxy_ip = proxy_check.get("ip")

    return results


async def compare_site_across_states(
    url: str,
    test_states: Optional[List[str]] = None,
    control_states: Optional[List[str]] = None,
    verify_proxies: bool = False,
    use_config_states: bool = True,
) -> SiteComparisonResult:
    """Run a config scan then per-state verification for one site.

    When no test_states are given, falls back to config states or a fixed default set,
    always merged with the control states.
    """
    timestamp = datetime.utcnow().isoformat()

    if control_states is None:
        control_states = ["CA", "WA"]

    config_states = []
    if use_config_states:
        print(f"Phase 1: Scanning {url} for state targeting config...")
        config_result = await phase1_config_scan(url)
        if config_result["success"]:
            config_states = config_result["states"]
            print(f"  Config states found: {config_states or 'None'}")

    if test_states:
        states_to_test = list(set(test_states + control_states))
    elif config_states:
        states_to_test = list(set(config_states + control_states))
    else:
        states_to_test = ["TX", "LA", "UT", "VA", "MT", "NC", "AR"] + control_states

    states_to_test = list(set(states_to_test))
    print(f"Phase 2: Testing from {len(states_to_test)} states: {', '.join(states_to_test)}")

    state_results = await phase2_verify_states(
        url=url,
        states=states_to_test,
        verify_proxies=verify_proxies,
    )

    av_states = []
    no_av_states = []
    blocked_states = []
    cdn_blocked_states = []
    av_type_summary = {}

    for code, result in state_results.items():
        if result.av_type == AVType.CDN_BLOCKED:
            cdn_blocked_states.append(code)
        elif result.av_detected:
            if result.av_type == AVType.GEO_BLOCKED:
                blocked_states.append(code)
            else:
                av_states.append(code)
        else:
            no_av_states.append(code)

        av_type_name = result.av_type.value
        if av_type_name not in av_type_summary:
            av_type_summary[av_type_name] = []
        av_type_summary[av_type_name].append(code)

    is_geo_targeted = bool(av_states or blocked_states) and bool(no_av_states)

    return SiteComparisonResult(
        url=url,
        scan_timestamp=timestamp,
        config_states=config_states,
        state_results=state_results,
        is_geo_targeted=is_geo_targeted,
        av_states=av_states,
        no_av_states=no_av_states,
        blocked_states=blocked_states,
        cdn_blocked_states=cdn_blocked_states,
        av_type_summary=av_type_summary,
    )


async def compare_multiple_sites(
    urls: List[str],
    test_states: Optional[List[str]] = None,
    output_dir: Optional[Path] = None,
    output_format: str = "both",
) -> List[SiteComparisonResult]:
    """Compare several sites and write the results as JSON and/or CSV."""
    if output_dir is None:
        output_dir = Path("output/geo_comparison")
    output_dir.mkdir(parents=True, exist_ok=True)

    results = []

    for i, url in enumerate(urls, 1):
        print(f"\n{'='*60}")
        print(f"[{i}/{len(urls)}] {url}")
        print('='*60)

        result = await compare_site_across_states(
            url=url,
            test_states=test_states,
        )
        results.append(result)

        print(f"\nSummary for {url}:")
        print(f"  Geo-targeted: {result.is_geo_targeted}")
        print(f"  AV states: {result.av_states}")
        print(f"  No AV states: {result.no_av_states}")
        print(f"  Blocked states: {result.blocked_states}")
        if result.cdn_blocked_states:
            print(f"  CDN blocked (unreliable): {result.cdn_blocked_states}")
        print(f"  AV types: {result.av_type_summary}")

    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")

    if output_format in ("json", "both"):
        json_path = output_dir / f"comparison_{timestamp}.json"
        with open(json_path, "w") as f:
            json.dump([r.to_dict() for r in results], f, indent=2)
        print(f"\nJSON saved to: {json_path}")

    if output_format in ("csv", "both"):
        csv_path = output_dir / f"comparison_{timestamp}.csv"
        with open(csv_path, "w", newline="") as f:
            writer = csv.writer(f)
            all_states = sorted(set(
                code for r in results for code in r.state_results.keys()
            ))
            header = ["URL", "Geo-Targeted", "Config States"] + all_states + ["AV States", "No AV States", "Blocked States", "CDN Blocked"]
            writer.writerow(header)

            for r in results:
                row = [
                    r.url,
                    "Yes" if r.is_geo_targeted else "No",
                    ",".join(r.config_states),
                ]
                for state in all_states:
                    sr = r.state_results.get(state)
                    if sr:
                        if sr.av_type == AVType.GEO_BLOCKED:
                            row.append("BLOCKED")
                        elif sr.av_type == AVType.CDN_BLOCKED:
                            row.append("CDN_BLOCKED")
                        elif sr.av_detected:
                            row.append(sr.av_type.value)
                        else:
                            row.append("none")
                    else:
                        row.append("-")
                row.extend([
                    ",".join(r.av_states),
                    ",".join(r.no_av_states),
                    ",".join(r.blocked_states),
                    ",".join(r.cdn_blocked_states),
                ])
                writer.writerow(row)
        print(f"CSV saved to: {csv_path}")

    return results


async def main():
    """Run the comparison on a sample set of sites."""
    sites = [
        "https://www.pornhub.com",
        "https://www.xvideos.com",
        "https://www.tnaflix.com",
        "https://www.spankbang.com",
        "https://www.xhamster.com",
    ]

    test_states = ["TX", "LA", "UT", "VA", "CA"]

    results = await compare_multiple_sites(
        urls=sites,
        test_states=test_states,
        output_format="both",
    )

    print("\n" + "="*80)
    print("FINAL SUMMARY")
    print("="*80)
    print(f"{'Site':<30} | {'Type':<20} | {'AV States':<20} | {'No AV':<10}")
    print("-"*80)

    for r in results:
        url_short = r.url.replace("https://www.", "")[:28]
        if r.blocked_states:
            av_type = "GEO_BLOCKED"
        elif r.is_geo_targeted:
            av_type = "GEO_TARGETED"
        elif r.av_states:
            av_type = "ALL_STATES"
        else:
            av_type = "NONE"

        print(f"{url_short:<30} | {av_type:<20} | {','.join(r.av_states):<20} | {','.join(r.no_av_states):<10}")


if __name__ == "__main__":
    asyncio.run(main())
