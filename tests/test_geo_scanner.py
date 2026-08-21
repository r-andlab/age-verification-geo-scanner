"""Browser-free tests for the pure logic of the geo scanner.

These cover the state registry, the result data classes and taxonomy, proxy URL
construction, the rate limiter, the content-detection helpers, and the login-wall
classifier. None of them launch a browser or touch the network.
"""

import asyncio

import pytest

from geo_scanner import (
    GeoScanner,
    GeoScanResult,
    StateResult,
    ProxyProvider,
    ProxyCredentials,
    get_oxylabs_credentials,
    get_proxy_url,
    US_STATES,
    AV_LAW_STATES,
    CONTROL_STATES,
    get_state,
)
from geo_scanner.states import ALL_STATES
from geo_scanner.geo_scan import KNOWN_WITHDRAWAL_HOSTS, _STATE_NAME_TO_CODE
from geo_scanner.patterns.geo import detect_cdn_block, detect_bot_challenge
from geo_scanner.utils.rate_limiter import RateLimiter


class TestStates:
    def test_av_law_state_count(self):
        assert len(AV_LAW_STATES) == 25

    def test_av_and_control_partition_all_states(self):
        assert set(AV_LAW_STATES).isdisjoint(CONTROL_STATES)
        assert set(AV_LAW_STATES) | set(CONTROL_STATES) == set(ALL_STATES)

    def test_known_membership(self):
        assert "TX" in AV_LAW_STATES
        assert "CA" in CONTROL_STATES

    def test_get_state(self):
        assert get_state("TX").has_av_law is True
        assert get_state("CA").has_av_law is False
        assert get_state("ZZ") is None

    def test_all_codes_are_two_upper_letters(self):
        assert all(len(c) == 2 and c.isupper() for c in US_STATES)


class TestTaxonomy:
    def test_state_result_av_detected_is_int(self):
        off = StateResult(state_code="CA", state_name="California", success=True)
        on = StateResult(state_code="TX", state_name="Texas", success=True, av_detected=True)
        assert off.to_dict()["av_detected"] == 0
        assert on.to_dict()["av_detected"] == 1

    def test_enforcement_counts_are_the_five_way_labels(self):
        result = GeoScanResult(
            url="https://example.com", scan_timestamp="t", total_states=0,
            successful_scans=0, failed_scans=0, states_with_av=[], states_without_av=[],
            state_results={},
        )
        counts = result.to_dict()["summary"]["enforcement_counts"]
        assert set(counts) == {"geo_block", "id_verification", "account_wall", "click_through"}
        assert "content_filtered" not in counts

    def test_enforcement_counts_tally_states(self):
        results = {
            "TX": StateResult(state_code="TX", state_name="Texas", success=True,
                              av_detected=True, enforcement="id_verification"),
            "UT": StateResult(state_code="UT", state_name="Utah", success=True,
                              av_detected=True, enforcement="geo_block"),
            "CA": StateResult(state_code="CA", state_name="California", success=True,
                              enforcement=None),
        }
        result = GeoScanResult(
            url="https://example.com", scan_timestamp="t", total_states=3,
            successful_scans=3, failed_scans=0, states_with_av=["TX", "UT"],
            states_without_av=["CA"], state_results=results,
        )
        counts = result.to_dict()["summary"]["enforcement_counts"]
        assert counts["id_verification"] == 1
        assert counts["geo_block"] == 1
        assert counts["account_wall"] == 0


class TestProxyCredentials:
    def test_oxylabs_credentials_require_env(self, monkeypatch):
        monkeypatch.delenv("OXYLABS_USERNAME", raising=False)
        monkeypatch.delenv("OXYLABS_PASSWORD", raising=False)
        with pytest.raises(ValueError):
            get_oxylabs_credentials()

    def test_oxylabs_credentials_from_env(self, monkeypatch):
        monkeypatch.setenv("OXYLABS_USERNAME", "user")
        monkeypatch.setenv("OXYLABS_PASSWORD", "pass")
        creds = get_oxylabs_credentials()
        assert creds.provider == ProxyProvider.OXYLABS
        assert creds.username == "user"


class TestProxyUrl:
    def _creds(self, provider):
        return ProxyCredentials(provider=provider, username="user", password="pass")

    def test_oxylabs_url_encodes_state(self):
        url = get_proxy_url(self._creds(ProxyProvider.OXYLABS), "TX")
        assert url["server"] == "pr.oxylabs.io:7777"
        assert url["username"].endswith("-st-us_texas")

    def test_brightdata_url_encodes_state(self):
        url = get_proxy_url(self._creds(ProxyProvider.BRIGHTDATA), "TX")
        assert "state-texas" in url["username"]

    def test_unknown_state_raises(self):
        with pytest.raises(ValueError):
            get_proxy_url(self._creds(ProxyProvider.OXYLABS), "ZZ")

    def test_custom_without_host_raises(self):
        with pytest.raises(ValueError):
            get_proxy_url(self._creds(ProxyProvider.CUSTOM), "TX")


class TestRateLimiter:
    def test_get_domain(self):
        rl = RateLimiter()
        assert rl._get_domain("https://a.example.com/path?q=1") == "a.example.com"
        assert rl._get_domain("a.example.com") == "a.example.com"

    def test_acquire_consumes_a_token(self):
        rl = RateLimiter(requests_per_second=1000, burst_size=2)
        asyncio.run(rl.acquire("https://a.com"))
        assert rl._tokens["a.com"] == pytest.approx(1.0, abs=0.05)

    def test_acquire_waits_when_tokens_exhausted(self):
        rl = RateLimiter(requests_per_second=1000, burst_size=1)

        async def drain():
            await rl.acquire("https://a.com")
            await rl.acquire("https://a.com")

        asyncio.run(asyncio.wait_for(drain(), timeout=5))


class TestDetectionHelpers:
    def test_bot_challenge_positive(self):
        assert detect_bot_challenge("Just a moment while we check your browser")

    def test_bot_challenge_negative(self):
        assert detect_bot_challenge("Welcome to our video library") is None

    def test_cdn_block_positive(self):
        assert detect_cdn_block("Sorry, you have been blocked") is True

    def test_cdn_block_negative(self):
        assert detect_cdn_block("Enter the site to browse videos") is False


class TestLoginWallClassifier:
    def test_wall_with_av_language_is_id_verification(self):
        scanner = GeoScanner()
        label, _ = scanner._classify_login_wall("Access is required by law in your state")
        assert label == "id_verification"

    def test_plain_wall_is_account_wall(self):
        scanner = GeoScanner()
        label, _ = scanner._classify_login_wall("Please sign in to continue")
        assert label == "account_wall"


class TestConstants:
    def test_withdrawal_hosts(self):
        assert "defendonlineprivacy" in KNOWN_WITHDRAWAL_HOSTS

    def test_state_name_to_code(self):
        assert _STATE_NAME_TO_CODE["Texas"] == "TX"
