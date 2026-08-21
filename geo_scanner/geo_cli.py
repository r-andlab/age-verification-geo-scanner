"""CLI for geo-based age verification scanning."""

import argparse
import asyncio
import hashlib
import json
import logging
import sys
from pathlib import Path
from typing import Optional, List

from tqdm import tqdm

from .config import Settings, update_settings
from .geo_scan import GeoScanner, GeoScanResult, ProxyConfig
from .geo_reporter import generate_all_reports
from .states import (
    US_STATES,
    get_state,
    get_all_state_codes,
    AV_LAW_STATES,
    CONTROL_STATES,
)
from .proxy_providers import (
    ProxyCredentials,
    ProxyProvider,
    print_provider_info,
    get_oxylabs_credentials,
)


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[logging.StreamHandler(sys.stderr)],
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("playwright").setLevel(logging.WARNING)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="av-geo-scan",
        description="Scan a website for age verification across different US states",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Scan from all states with AV laws + control states
  %(prog)s --url https://example.com --output results.json

  # Scan from specific states only
  %(prog)s --url https://example.com --states TX,LA,UT,CA,NY

  # Scan from all states with AV laws only
  %(prog)s --url https://example.com --av-law-states-only

  # Use residential proxies for accurate state-level IP targeting
  %(prog)s --url https://example.com \\
    --proxy-provider smartproxy \\
    --proxy-username YOUR_USERNAME \\
    --proxy-password YOUR_PASSWORD

  # List available states
  %(prog)s --list-states

  # List supported proxy providers
  %(prog)s --list-proxy-providers
        """,
    )

    parser.add_argument(
        "-u", "--url",
        type=str,
        help="URL to scan (adult content website)",
    )

    parser.add_argument(
        "-o", "--output",
        type=Path,
        default=Path("output/geo_scan.json"),
        help="Output JSON file (default: output/geo_scan.json)",
    )
    parser.add_argument(
        "--screenshot-dir",
        type=Path,
        default=Path("output/geo_screenshots"),
        help="Directory for screenshots (default: output/geo_screenshots)",
    )
    parser.add_argument(
        "--html-dir",
        type=Path,
        default=None,
        help="Directory to save page HTML per state (for future LLM analysis)",
    )

    parser.add_argument(
        "-s", "--states",
        type=str,
        help="Comma-separated list of state codes (e.g., TX,LA,UT,CA)",
    )
    parser.add_argument(
        "--av-law-states-only",
        action="store_true",
        help="Only scan states with AV laws (no control states)",
    )
    parser.add_argument(
        "--control-states-only",
        action="store_true",
        help="Only scan control states (no AV laws)",
    )
    parser.add_argument(
        "--all-states",
        action="store_true",
        help="Scan all available states",
    )

    parser.add_argument(
        "--use-proxies",
        action="store_true",
        help="Use state-specific proxies for IP-based detection",
    )
    parser.add_argument(
        "--proxy-config",
        type=Path,
        help="Path to proxy configuration JSON file",
    )
    parser.add_argument(
        "--proxy-provider",
        type=str,
        choices=["brightdata", "oxylabs", "smartproxy", "custom"],
        help="Residential proxy provider to use for state-level geo-targeting",
    )
    parser.add_argument(
        "--proxy-username",
        type=str,
        help="Proxy provider username/customer ID",
    )
    parser.add_argument(
        "--proxy-password",
        type=str,
        help="Proxy provider password",
    )
    parser.add_argument(
        "--proxy-host",
        type=str,
        help="Custom proxy host (only for --proxy-provider custom)",
    )
    parser.add_argument(
        "--proxy-port",
        type=int,
        help="Custom proxy port (only for --proxy-provider custom)",
    )
    parser.add_argument(
        "--list-proxy-providers",
        action="store_true",
        help="List supported proxy providers with setup instructions",
    )
    parser.add_argument(
        "--verify-geo-ip",
        action="store_true",
        help="Confirm each proxy exit IP geolocates to the intended state via an "
             "ipinfo.io lookup; warns on a mismatch (requires proxies)",
    )

    parser.add_argument(
        "-c", "--concurrency",
        type=int,
        default=5,
        help="Number of parallel state scans (default: 5)",
    )
    parser.add_argument(
        "-t", "--timeout",
        type=int,
        default=30,
        help="Page load timeout in seconds (default: 30)",
    )
    parser.add_argument(
        "--sequential",
        action="store_true",
        help="Run scans sequentially instead of parallel",
    )

    parser.add_argument(
        "--list-states",
        action="store_true",
        help="List all available states and exit",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Verbose output",
    )
    parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="Suppress progress bar",
    )
    parser.add_argument(
        "--no-headless",
        action="store_true",
        help="Run browser in visible mode",
    )

    parser.add_argument(
        "--html-report",
        action="store_true",
        help="Generate HTML report with screenshots",
    )
    parser.add_argument(
        "--csv-report",
        action="store_true",
        help="Generate CSV comparison report",
    )
    parser.add_argument(
        "--all-reports",
        action="store_true",
        help="Generate all report formats (JSON, HTML, CSV)",
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=Path("output/geo_reports"),
        help="Directory for generated reports (default: output/geo_reports)",
    )

    parser.add_argument(
        "--url-file",
        type=Path,
        help="File containing URLs to scan (one per line)",
    )

    return parser.parse_args()


def list_states() -> None:
    """Print all available states."""
    print("\nAvailable US States:")
    print("-" * 40)
    for code in get_all_state_codes():
        state = get_state(code)
        if state:
            print(f"  {code:4} {state.name}")

    print(f"\nTotal: {len(US_STATES)} states available")


def list_proxy_providers() -> None:
    """Print supported proxy providers with setup instructions."""
    print("\n" + "=" * 70)
    print("SUPPORTED RESIDENTIAL PROXY PROVIDERS")
    print("=" * 70)
    print("\nResidential proxies are required for accurate state-level geo-targeting.")
    print("Without them, the website will see your real IP location.\n")

    for provider in [ProxyProvider.BRIGHTDATA, ProxyProvider.OXYLABS, ProxyProvider.SMARTPROXY]:
        print_provider_info(provider)
        print()

    print("-" * 70)
    print("USAGE EXAMPLE:")
    print("-" * 70)
    print("""
  # Using SmartProxy (recommended - best value)
  av-geo-scan --url https://example.com \\
    --proxy-provider smartproxy \\
    --proxy-username YOUR_USERNAME \\
    --proxy-password YOUR_PASSWORD

  # Using BrightData
  av-geo-scan --url https://example.com \\
    --proxy-provider brightdata \\
    --proxy-username brd-customer-XXXX-zone-residential \\
    --proxy-password YOUR_ZONE_PASSWORD

  # Using custom proxy
  av-geo-scan --url https://example.com \\
    --proxy-provider custom \\
    --proxy-host proxy.example.com \\
    --proxy-port 8080 \\
    --proxy-username user \\
    --proxy-password pass
""")


def load_proxy_config(config_path: Path) -> dict:
    """Load proxy configuration from JSON file."""
    with open(config_path) as f:
        data = json.load(f)

    proxies = {}
    for state_code, proxy_info in data.items():
        proxies[state_code] = ProxyConfig(
            server=proxy_info["server"],
            username=proxy_info.get("username"),
            password=proxy_info.get("password"),
        )
    return proxies


def print_summary(result: GeoScanResult) -> None:
    """Print scan summary to console."""
    print("\n" + "=" * 70)
    print("GEO-BASED AGE VERIFICATION SCAN RESULTS")
    print("=" * 70)
    print(f"URL:              {result.url}")
    print(f"Timestamp:        {result.scan_timestamp}")
    print(f"States Scanned:   {result.total_states}")
    print(f"Successful:       {result.successful_scans}")
    print(f"Failed:           {result.failed_scans}")
    print("-" * 70)

    print(f"\nStates WITH AV (1) - {len(result.states_with_av)} states:")
    for code in result.states_with_av:
        state_result = result.state_results[code]
        state = get_state(code)
        signal_types = ", ".join(state_result.signal_types[:3]) if state_result.signal_types else ""
        print(f"  {code:4} {state.name if state else 'Unknown':20} "
              f"- {state_result.signal_count} signals ({signal_types})")

    print(f"\nStates WITHOUT AV (0) - {len(result.states_without_av)} states:")
    for code in result.states_without_av:
        state = get_state(code)
        print(f"  {code:4} {state.name if state else 'Unknown':20}")

    print("=" * 70)


def print_detailed_results(result: GeoScanResult) -> None:
    """Print detailed per-state results with all signals."""
    print("\n" + "=" * 70)
    print("DETAILED STATE-BY-STATE RESULTS (All Signals)")
    print("=" * 70)

    for code, state_result in sorted(result.state_results.items()):
        state = get_state(code)
        print(f"\n{code} - {state.name if state else 'Unknown'}")
        print("-" * 40)

        if not state_result.success:
            print(f"  Status:     FAILED")
            print(f"  Error:      {state_result.error}")
            continue

        print(f"  AV Detected:  {1 if state_result.av_detected else 0}")
        print(f"  Signals:      {state_result.signal_count}")

        if state_result.signals:
            print(f"  Signal Details:")
            for signal in state_result.signals:
                print(f"    - [{signal.get('type', '?')}] {signal.get('name', '?')}")
                print(f"      Evidence: {signal.get('evidence', '')[:60]}")
                print(f"      Location: {signal.get('location', '')[:60]}")

        print(f"  Final URL:  {state_result.final_url}")
        print(f"  Page Title: {state_result.page_title}")
        print(f"  Screenshot: {state_result.screenshot_path}")
        print(f"  Scan Time:  {state_result.scan_time_ms}ms")


async def run_geo_scan(
    url: str,
    output_file: Path,
    screenshot_dir: Path,
    states: Optional[List[str]],
    settings: Settings,
    proxies: dict,
    use_proxies: bool,
    parallel: bool,
    quiet: bool,
    verbose: bool,
    generate_html: bool = False,
    generate_csv: bool = False,
    generate_all: bool = False,
    report_dir: Optional[Path] = None,
    proxy_credentials: Optional[ProxyCredentials] = None,
    html_dir: Optional[Path] = None,
    verify_geo_ip: bool = False,
) -> int:
    """Run the geo-based scan."""
    logger = logging.getLogger(__name__)

    progress_bar: Optional[tqdm] = None
    if not quiet:
        total = len(states) if states else len(AV_LAW_STATES) + len(CONTROL_STATES)
        progress_bar = tqdm(total=total, desc="Scanning states", unit="state")

    def progress_callback(completed: int, total: int, state_code: str) -> None:
        if progress_bar:
            progress_bar.update(1)
            progress_bar.set_postfix_str(f"{state_code}")

    async with GeoScanner(
        settings=settings,
        screenshot_dir=screenshot_dir,
        html_dir=html_dir,
        proxies=proxies,
        use_proxies=use_proxies,
        proxy_credentials=proxy_credentials,
        verify_geo_ip=verify_geo_ip,
    ) as scanner:
        result = await scanner.scan_url(
            url=url,
            states=states,
            parallel=parallel,
            progress_callback=progress_callback,
        )

    if progress_bar:
        progress_bar.close()

    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, "w") as f:
        json.dump(result.to_dict(), f, indent=2)
    logger.info(f"Results saved to {output_file}")

    if generate_all or generate_html or generate_csv:
        report_output_dir = report_dir or Path("output/geo_reports")
        reports = generate_all_reports(result, report_output_dir)

        if not quiet:
            print(f"\nReports generated:")
            for fmt, path in reports.items():
                if generate_all or (generate_html and fmt == "html") or (generate_csv and fmt == "csv"):
                    print(f"  {fmt.upper()}: {path}")

    if not quiet:
        print_summary(result)
        if verbose:
            print_detailed_results(result)

    return 0


def main() -> int:
    args = parse_args()

    if args.list_states:
        list_states()
        return 0

    if args.list_proxy_providers:
        list_proxy_providers()
        return 0

    if not args.url and not args.url_file:
        print("Error: --url or --url-file is required (use --list-states to see available states)", file=sys.stderr)
        return 1

    setup_logging(args.verbose)

    states = None
    if args.states:
        states = [s.strip().upper() for s in args.states.split(",")]
        invalid = [s for s in states if s not in US_STATES]
        if invalid:
            print(
                f"Error: unknown state code(s): {', '.join(invalid)}. "
                "Run --list-states to see valid codes.",
                file=sys.stderr,
            )
            return 1
    elif args.av_law_states_only:
        states = AV_LAW_STATES.copy()
    elif args.control_states_only:
        states = CONTROL_STATES.copy()
    elif args.all_states:
        states = get_all_state_codes()
    else:
        states = AV_LAW_STATES + CONTROL_STATES

    proxies = {}
    if args.proxy_config:
        try:
            proxies = load_proxy_config(args.proxy_config)
        except Exception as e:
            print(f"Error loading proxy config: {e}", file=sys.stderr)
            return 1

    proxy_credentials = None
    if args.proxy_provider:
        provider = ProxyProvider(args.proxy_provider)

        if provider == ProxyProvider.OXYLABS and not args.proxy_username:
            proxy_credentials = get_oxylabs_credentials()
            print("Using Oxylabs residential proxies with default credentials")
        elif provider == ProxyProvider.CUSTOM:
            if not args.proxy_host or not args.proxy_port:
                print("Error: --proxy-host and --proxy-port are required for custom proxy provider", file=sys.stderr)
                return 1
            if not args.proxy_username or not args.proxy_password:
                print("Error: --proxy-username and --proxy-password are required for custom proxy provider", file=sys.stderr)
                return 1
            proxy_credentials = ProxyCredentials(
                provider=provider,
                username=args.proxy_username,
                password=args.proxy_password,
                host=args.proxy_host,
                port=args.proxy_port,
            )
            print(f"Using custom proxy for state-level geo-targeting")
        else:
            if not args.proxy_username or not args.proxy_password:
                print("Error: --proxy-username and --proxy-password are required when using --proxy-provider", file=sys.stderr)
                return 1
            proxy_credentials = ProxyCredentials(
                provider=provider,
                username=args.proxy_username,
                password=args.proxy_password,
                host=args.proxy_host,
                port=args.proxy_port,
            )
            print(f"Using {provider.value} residential proxies for state-level geo-targeting")

    use_proxies = args.use_proxies or bool(args.proxy_config)
    if not use_proxies and proxy_credentials is None and states and len(states) > 1:
        print(
            "WARNING: no proxy configured, so every state is scanned from your real "
            "IP and per-state results will not reflect geo-blocking. Pass "
            "--proxy-provider or --proxy-config (see --list-proxy-providers).",
            file=sys.stderr,
        )

    settings = update_settings(
        concurrency=args.concurrency,
        timeout=args.timeout * 1000,
        headless=not args.no_headless,
        verbose=args.verbose,
    )

    urls = []
    if args.url_file:
        if not args.url_file.exists():
            print(f"Error: URL file not found: {args.url_file}", file=sys.stderr)
            return 1
        with open(args.url_file) as f:
            urls = [line.strip() for line in f if line.strip() and not line.startswith("#")]
    elif args.url:
        urls = [args.url]

    if not urls:
        print("Error: No URLs to scan (provide --url or --url-file)", file=sys.stderr)
        return 1

    try:
        for i, url in enumerate(urls):
            if len(urls) > 1:
                print(f"\n[{i+1}/{len(urls)}] Scanning: {url}")

                base_name = url.replace("https://", "").replace("http://", "")
                base_name = base_name.replace("/", "_").replace("?", "_")[:30]
                base_name = f"{base_name}_{hashlib.md5(url.encode()).hexdigest()[:8]}"
                output_file = args.output.parent / f"geo_scan_{base_name}.json"
                screenshot_subdir = args.screenshot_dir / base_name
            else:
                output_file = args.output
                screenshot_subdir = args.screenshot_dir

            html_subdir = None
            if args.html_dir:
                html_subdir = args.html_dir / base_name if len(urls) > 1 else args.html_dir

            result = asyncio.run(run_geo_scan(
                url=url,
                output_file=output_file,
                screenshot_dir=screenshot_subdir,
                states=states,
                settings=settings,
                proxies=proxies,
                use_proxies=use_proxies,
                parallel=not args.sequential,
                quiet=args.quiet,
                verbose=args.verbose,
                generate_html=args.html_report,
                generate_csv=args.csv_report,
                generate_all=args.all_reports,
                report_dir=args.report_dir,
                proxy_credentials=proxy_credentials,
                html_dir=html_subdir,
                verify_geo_ip=args.verify_geo_ip,
            ))
            if result != 0:
                return result

        return 0
    except KeyboardInterrupt:
        print("\nScan interrupted by user")
        return 130
    except Exception as e:
        logging.error(f"Scan failed: {e}")
        if args.verbose:
            raise
        return 1


if __name__ == "__main__":
    sys.exit(main())
