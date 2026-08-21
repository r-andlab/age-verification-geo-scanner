"""Result and configuration data classes for geo scans."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ProxyConfig:
    """Proxy configuration for a specific state."""
    server: str
    username: Optional[str] = None
    password: Optional[str] = None


@dataclass
class StateResult:
    """Result of scanning a URL from one state."""
    state_code: str
    state_name: str

    success: bool
    error: Optional[str] = None
    error_type: Optional[str] = None

    av_detected: bool = False
    enforcement: Optional[str] = None
    verification_method: Optional[str] = None

    signals: List[Dict[str, Any]] = field(default_factory=list)

    classification_signals: List[str] = field(default_factory=list)

    screenshot_path: Optional[str] = None
    page_title: Optional[str] = None
    final_url: Optional[str] = None

    scan_time_ms: int = 0

    geo_ip_verified: Optional[bool] = None
    geo_ip_actual_state: Optional[str] = None

    @property
    def signal_count(self) -> int:
        return len(self.signals)

    @property
    def signal_types(self) -> List[str]:
        """Unique signal types detected."""
        return list(set(s.get("type", "") for s in self.signals if s.get("type")))

    def to_dict(self) -> Dict:
        return {
            "state_code": self.state_code,
            "state_name": self.state_name,
            "success": self.success,
            "error": self.error,
            "error_type": self.error_type,
            "av_detected": 1 if self.av_detected else 0,
            "enforcement": self.enforcement,
            "verification_method": self.verification_method,
            "signal_count": self.signal_count,
            "signal_types": self.signal_types,
            "signals": self.signals,
            "classification_signals": self.classification_signals,
            "screenshot_path": self.screenshot_path,
            "page_title": self.page_title,
            "final_url": self.final_url,
            "scan_time_ms": self.scan_time_ms,
            "geo_ip_verified": self.geo_ip_verified,
            "geo_ip_actual_state": self.geo_ip_actual_state,
        }


@dataclass
class GeoScanResult:
    """Result of scanning a URL across multiple states."""
    url: str
    scan_timestamp: str
    total_states: int
    successful_scans: int
    failed_scans: int

    states_with_av: List[str]
    states_without_av: List[str]

    state_results: Dict[str, StateResult]

    def to_dict(self) -> Dict:
        enforcement_counts = {
            "geo_block": 0, "id_verification": 0, "account_wall": 0,
            "click_through": 0,
        }
        for result in self.state_results.values():
            if result.success and result.enforcement in enforcement_counts:
                enforcement_counts[result.enforcement] += 1

        return {
            "url": self.url,
            "scan_timestamp": self.scan_timestamp,
            "total_states": self.total_states,
            "successful_scans": self.successful_scans,
            "failed_scans": self.failed_scans,
            "summary": {
                "states_with_av": self.states_with_av,
                "states_without_av": self.states_without_av,
                "av_count": len(self.states_with_av),
                "no_av_count": len(self.states_without_av),
                "enforcement_counts": enforcement_counts,
            },
            "state_results": {
                code: result.to_dict()
                for code, result in self.state_results.items()
            },
        }
