"""Programmatic use of the geo scanner.

Scans one URL from a few states and prints the per-state enforcement label.
Set OXYLABS_USERNAME and OXYLABS_PASSWORD to route each state through a
residential proxy exit in that state. Without them the scan runs from your
own IP, so per-state results will not reflect geo-blocking.

Run from the repo root:
    python examples/scan_api.py
"""

import asyncio

from geo_scanner import GeoScanner, get_oxylabs_credentials


async def run():
    try:
        credentials = get_oxylabs_credentials()
    except ValueError:
        credentials = None

    scanner = GeoScanner(
        proxy_credentials=credentials,
        verify_geo_ip=credentials is not None,
    )

    result = await scanner.scan_url(
        "https://www.example.com",
        states=["TX", "UT", "CA"],
    )

    print(f"{result.url}  ({result.successful_scans}/{result.total_states} states scanned)")
    for code, state in sorted(result.state_results.items()):
        label = state.enforcement or "none"
        verified = state.geo_ip_verified
        tag = "" if verified is None else f" geo_ip_verified={verified}"
        print(f"  {code}: {label}{tag}")


if __name__ == "__main__":
    asyncio.run(run())
