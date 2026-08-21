"""Detect age-verification enforcement across US states."""

from .geo_scan import GeoScanner, GeoScanResult, StateResult, ProxyConfig
from .proxy_providers import (
    ProxyCredentials,
    ProxyProvider,
    get_oxylabs_credentials,
    get_proxy_url,
)
from .states import US_STATES, AV_LAW_STATES, CONTROL_STATES, get_state

__version__ = "0.1.0"

__all__ = [
    "GeoScanner",
    "GeoScanResult",
    "StateResult",
    "ProxyConfig",
    "ProxyCredentials",
    "ProxyProvider",
    "get_oxylabs_credentials",
    "get_proxy_url",
    "US_STATES",
    "AV_LAW_STATES",
    "CONTROL_STATES",
    "get_state",
    "__version__",
]
