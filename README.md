# Age Verification Geo Scanner

Loads an adult website from residential IPs in US states and records the compliance
mechanism each state is shown. This is the compliance-detection pipeline from our study of
state age-verification (AV) laws. For each (site, state) pair it renders the page, interacts
with it as a first-time visitor, and assigns one of five enforcement labels.

The tool reads public pages. It never registers, pays, solves a CAPTCHA, or uploads a
document.

## Enforcement labels

For each (site, state) pair the classifier assigns the strongest enforcement the visitor
encounters. A geo-block is a location barrier on its own. The other four form a verification
ladder, ordered by how much they demand of the visitor: `id_verification` > `account_wall`
> `click_through` > `none`.

| Label | Meaning |
| --- | --- |
| `geo_block` | Content is withheld based on location. The page matches a geo-restriction or withdrawal pattern (for example "not available in your state" or a statute citation), or redirects off-domain to a known withdrawal host, and no content sits behind it. |
| `id_verification` | A real age or identity check: a known verification provider or an age or ID form, on the page or behind the gate the visitor clears. |
| `account_wall` | A login, registration, or subscription wall withholds the content. |
| `click_through` | A one-click self-attestation that collects nothing, such as an "I am 18, Enter" pop-up. |
| `none` | Nothing on the page withholds the content. |

## Install

```bash
git clone <your-repo-url> age-verification-geo-scanner
cd age-verification-geo-scanner
pip install -e .
python -m playwright install chromium
```

Requires Python 3.9 or newer.

## Quickstart

Query one URL from the AV-law states plus the control states, writing JSON:

```bash
av-geo-scan --url https://www.example.com --output results.json
```

More forms:

```bash
av-geo-scan --url https://www.example.com --states TX,UT,VA,CA,NY
av-geo-scan --url https://www.example.com --av-law-states-only
av-geo-scan --url https://www.example.com --all-reports --report-dir reports/
av-geo-scan --url-file urls.txt --output out/results.json
av-geo-scan --list-states
av-geo-scan --list-proxy-providers
```

## Proxies and vantage points

Each state is queried through a residential proxy exit in that state. The crawler drives
Chromium via Playwright, uses a fresh browser context per visit (no cookies, cache, or state
carried across visits), and sets the browser timezone, locale, and geolocation to the state.

Set up proxies in one of two ways.

Use a provider with per-state sessions. For Oxylabs, set the credentials in the environment
and pass the provider:

```bash
export OXYLABS_USERNAME=your_username
export OXYLABS_PASSWORD=your_password
av-geo-scan --url https://www.example.com --proxy-provider oxylabs --verify-geo-ip
```

`smartproxy`, `brightdata`, and `custom` also work. Pass `--proxy-username` and
`--proxy-password`, and add `--proxy-host` and `--proxy-port` for `custom`.

Or pass a per-state proxy map as JSON (see `examples/proxy_config.sample.json`):

```bash
av-geo-scan --url https://www.example.com --proxy-config proxies.json
```

Copy `.env.example` to `.env` or export the variables yourself.

## Geo-IP verification

Proxy providers sometimes route a session to the wrong state. `--verify-geo-ip` confirms
through an ipinfo.io lookup that each exit IP geolocates to the intended state, and records
the result (`geo_ip_verified` and `geo_ip_actual_state` in the output). Use these fields to
drop mismatched sessions.

## Output

Every scan writes a JSON file. `--html-report`, `--csv-report`, and `--all-reports` add an
HTML report and a CSV. See [docs/OUTPUT_SCHEMA.md](docs/OUTPUT_SCHEMA.md) for the fields.

## Data

`data/enforcement_by_state.csv` holds the enforcement label recorded for each of the 948
websites in all 50 states, one row per (site, state) pair. Column and label documentation is
in [data/README.md](data/README.md).

## Analysis

Analysis code lives in [analysis/](analysis/), one subfolder per part. The compliance
analysis reproduces the results in Section 5.1 of the paper from `data/enforcement_by_state.csv`.
Run it from the repo root:

```bash
python analysis/compliance/compliance_summary.py
```

See [analysis/compliance/README.md](analysis/compliance/README.md) for the compliance
definition and outputs. Subfolders for the consumption and circumvention studies will be added
alongside it.

## Statistics

All code to reproduce the statistical analysis is found in `stats`, including a [stats/README.md](stats/README.md) 

## Library use

```python
import asyncio
from geo_scanner import GeoScanner, get_oxylabs_credentials

async def main():
    scanner = GeoScanner(proxy_credentials=get_oxylabs_credentials(), verify_geo_ip=True)
    result = await scanner.scan_url("https://www.example.com", states=["TX", "CA", "UT"])
    for code, state in sorted(result.state_results.items()):
        print(code, state.enforcement or "none")

asyncio.run(main())
```

See [examples/scan_api.py](examples/scan_api.py) for a runnable version, and
`python -m geo_scanner.geo_compare` to compare several sites.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The tests do not launch a browser or hit the network.

## Notes on use

This tool is for research and compliance measurement. It reads public pages. It does not
submit identity documents, solve challenges, or bypass blocks. Because residential exits
belong to real devices, follow the terms of service of the sites and proxy providers you use,
and the laws that apply to you.

## License

Apache 2.0. See [LICENSE](LICENSE).
