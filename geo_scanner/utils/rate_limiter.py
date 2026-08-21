"""Per-domain rate limiting with token bucket algorithm."""

import asyncio
import time
from collections import defaultdict
from urllib.parse import urlparse
from typing import Dict


class RateLimiter:
    """Async rate limiter using token bucket algorithm."""

    def __init__(self, requests_per_second: float = 2.0, burst_size: int = 5):
        self.rate = requests_per_second
        self.burst_size = burst_size

        self._tokens: Dict[str, float] = defaultdict(lambda: float(burst_size))
        self._last_update: Dict[str, float] = defaultdict(time.monotonic)
        self._locks: Dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def _get_domain(self, url: str) -> str:
        parsed = urlparse(url)
        return parsed.netloc or parsed.path.split("/")[0] or url

    def _refill_tokens(self, domain: str) -> None:
        now = time.monotonic()
        elapsed = now - self._last_update[domain]
        self._last_update[domain] = now

        self._tokens[domain] = min(
            self.burst_size,
            self._tokens[domain] + elapsed * self.rate
        )

    async def acquire(self, url: str) -> None:
        """Block until a request is allowed under the rate limit."""
        domain = self._get_domain(url)

        async with self._locks[domain]:
            self._refill_tokens(domain)

            if self._tokens[domain] < 1:
                wait_time = (1 - self._tokens[domain]) / max(self.rate, 0.001)
                await asyncio.sleep(wait_time)
                self._refill_tokens(domain)

            self._tokens[domain] -= 1

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass

    def get_stats(self) -> Dict[str, Dict]:
        return {
            domain: {
                "tokens": self._tokens[domain],
                "last_update": self._last_update[domain],
            }
            for domain in self._tokens
        }


class AdaptiveRateLimiter(RateLimiter):
    """Rate limiter that backs off on 429/503 responses."""

    def __init__(
        self,
        requests_per_second: float = 2.0,
        burst_size: int = 5,
        min_rate: float = 0.1,
        backoff_factor: float = 0.5,
        recovery_factor: float = 1.1,
    ):
        super().__init__(requests_per_second, burst_size)
        self.min_rate = min_rate
        self.backoff_factor = backoff_factor
        self.recovery_factor = recovery_factor
        self._domain_rates: Dict[str, float] = defaultdict(lambda: requests_per_second)

    def report_response(self, url: str, status_code: int) -> None:
        domain = self._get_domain(url)

        if status_code in (429, 503):
            self._domain_rates[domain] = max(
                self.min_rate,
                self._domain_rates[domain] * self.backoff_factor
            )
        elif status_code < 400:
            self._domain_rates[domain] = min(
                self.rate,
                self._domain_rates[domain] * self.recovery_factor
            )

    async def acquire(self, url: str) -> None:
        domain = self._get_domain(url)

        async with self._locks[domain]:
            current_rate = self._domain_rates[domain]
            self._refill_tokens_adaptive(domain, current_rate)

            if self._tokens[domain] < 1:
                wait_time = (1 - self._tokens[domain]) / max(current_rate, 0.001)
                await asyncio.sleep(wait_time)
                self._refill_tokens_adaptive(domain, current_rate)

            self._tokens[domain] -= 1

    def _refill_tokens_adaptive(self, domain: str, rate: float) -> None:
        """Refill tokens with adaptive rate."""
        now = time.monotonic()
        elapsed = now - self._last_update[domain]
        self._last_update[domain] = now

        self._tokens[domain] = min(
            self.burst_size,
            self._tokens[domain] + elapsed * rate
        )
