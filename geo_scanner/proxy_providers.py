"""Residential proxy providers for state-level geo-targeting."""

import os
from dataclasses import dataclass
from typing import Dict, Optional
from enum import Enum


class ProxyProvider(str, Enum):
    """Supported residential proxy providers."""
    BRIGHTDATA = "brightdata"
    OXYLABS = "oxylabs"
    SMARTPROXY = "smartproxy"
    CUSTOM = "custom"


STATE_NAMES = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas",
    "CA": "california", "CO": "colorado", "CT": "connecticut", "DE": "delaware",
    "FL": "florida", "GA": "georgia", "HI": "hawaii", "ID": "idaho",
    "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas",
    "KY": "kentucky", "LA": "louisiana", "ME": "maine", "MD": "maryland",
    "MA": "massachusetts", "MI": "michigan", "MN": "minnesota", "MS": "mississippi",
    "MO": "missouri", "MT": "montana", "NE": "nebraska", "NV": "nevada",
    "NH": "new_hampshire", "NJ": "new_jersey", "NM": "new_mexico", "NY": "new_york",
    "NC": "north_carolina", "ND": "north_dakota", "OH": "ohio", "OK": "oklahoma",
    "OR": "oregon", "PA": "pennsylvania", "RI": "rhode_island", "SC": "south_carolina",
    "SD": "south_dakota", "TN": "tennessee", "TX": "texas", "UT": "utah",
    "VT": "vermont", "VA": "virginia", "WA": "washington", "WV": "west_virginia",
    "WI": "wisconsin", "WY": "wyoming", "DC": "district_of_columbia",
}


@dataclass
class ProxyCredentials:
    """Credentials for a proxy provider."""
    provider: ProxyProvider
    username: str
    password: str
    host: Optional[str] = None
    port: Optional[int] = None


def get_oxylabs_credentials() -> ProxyCredentials:
    """Load Oxylabs credentials from OXYLABS_USERNAME and OXYLABS_PASSWORD."""
    username = os.environ.get("OXYLABS_USERNAME", "")
    password = os.environ.get("OXYLABS_PASSWORD", "")
    if not username or not password:
        raise ValueError(
            "OXYLABS_USERNAME and OXYLABS_PASSWORD environment variables must be set. "
            "See .env.example for setup instructions."
        )
    return ProxyCredentials(
        provider=ProxyProvider.OXYLABS,
        username=username,
        password=password,
    )


def get_proxy_url(credentials: ProxyCredentials, state_code: str) -> Dict[str, str]:
    """Return the Playwright proxy dict for a state; raises ValueError on an unknown state or provider."""
    state_name = STATE_NAMES.get(state_code.upper(), "").lower()
    if not state_name:
        raise ValueError(f"Unknown state code: {state_code}")

    if credentials.provider == ProxyProvider.BRIGHTDATA:
        return {
            "server": "brd.superproxy.io:22225",
            "username": f"{credentials.username}-country-us-state-{state_name}",
            "password": credentials.password,
        }

    elif credentials.provider == ProxyProvider.OXYLABS:
        return {
            "server": "pr.oxylabs.io:7777",
            "username": f"{credentials.username}-st-us_{state_name}",
            "password": credentials.password,
        }

    elif credentials.provider == ProxyProvider.SMARTPROXY:
        return {
            "server": "gate.smartproxy.com:7000",
            "username": f"{credentials.username}-country-us-state-{state_name}",
            "password": credentials.password,
        }

    elif credentials.provider == ProxyProvider.CUSTOM:
        if not credentials.host or not credentials.port:
            raise ValueError("Custom provider requires host and port")
        return {
            "server": f"{credentials.host}:{credentials.port}",
            "username": credentials.username,
            "password": credentials.password,
        }

    else:
        raise ValueError(f"Unsupported provider: {credentials.provider}")


def generate_all_state_proxies(credentials: ProxyCredentials, state_codes: list) -> Dict[str, Dict]:
    """Map each state code to its proxy config, skipping any that fail."""
    proxies = {}
    for state_code in state_codes:
        try:
            proxies[state_code] = get_proxy_url(credentials, state_code)
        except ValueError as e:
            print(f"Warning: {e}")
    return proxies


PROVIDER_DOCS = {
    ProxyProvider.BRIGHTDATA: {
        "name": "Bright Data",
        "signup_url": "https://brightdata.com/",
        "docs_url": "https://docs.brightdata.com/",
        "pricing": "~$10.50/GB for residential",
        "setup_instructions": """
1. Sign up at https://brightdata.com/
2. Create a 'Residential' zone
3. Get your customer ID and zone password
4. Username format: brd-customer-CUSTOMER_ID-zone-ZONE_NAME
5. Password: Your zone password
        """,
    },
    ProxyProvider.OXYLABS: {
        "name": "Oxylabs",
        "signup_url": "https://oxylabs.io/",
        "docs_url": "https://developers.oxylabs.io/proxies/residential-proxies/location-settings/select-state",
        "pricing": "~$10/GB for residential",
        "setup_instructions": """
1. Sign up at https://oxylabs.io/
2. Get your proxy username from dashboard (format: customer-XXXXX)
3. Get your proxy password from dashboard
4. Host: pr.oxylabs.io, Port: 7777
5. State targeting is automatic (us_texas, us_california, etc.)
        """,
    },
    ProxyProvider.SMARTPROXY: {
        "name": "SmartProxy (Decodo)",
        "signup_url": "https://smartproxy.com/",
        "docs_url": "https://help.smartproxy.com/",
        "pricing": "~$2.20/GB for residential (best value)",
        "setup_instructions": """
1. Sign up at https://smartproxy.com/
2. Get a residential proxy subscription
3. Get your username and password from dashboard
4. Username: Your SmartProxy username
5. Password: Your SmartProxy password
        """,
    },
}


def print_provider_info(provider: ProxyProvider) -> None:
    """Print setup information for a proxy provider."""
    info = PROVIDER_DOCS.get(provider)
    if info:
        print(f"\n=== {info['name']} Setup ===")
        print(f"Sign up: {info['signup_url']}")
        print(f"Documentation: {info['docs_url']}")
        print(f"Pricing: {info['pricing']}")
        print(f"\nSetup Instructions:{info['setup_instructions']}")
