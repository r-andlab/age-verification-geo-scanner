"""Retry utilities with exponential backoff."""

import asyncio
import functools
import logging
import random
from typing import Callable, TypeVar, Tuple, Type, Optional

logger = logging.getLogger(__name__)

T = TypeVar("T")


class RetryError(Exception):
    def __init__(self, message: str, last_exception: Optional[Exception] = None):
        super().__init__(message)
        self.last_exception = last_exception


async def retry_with_backoff(
    func: Callable[..., T],
    *args,
    max_retries: int = 3,
    initial_delay: float = 1.0,
    max_delay: float = 60.0,
    exponential_base: float = 2.0,
    jitter: bool = True,
    retryable_exceptions: Tuple[Type[Exception], ...] = (Exception,),
    on_retry: Optional[Callable[[int, Exception], None]] = None,
    **kwargs,
) -> T:
    """Execute async function with exponential backoff. Raises RetryError if all attempts fail."""
    last_exception = None

    for attempt in range(max_retries + 1):
        try:
            return await func(*args, **kwargs)
        except retryable_exceptions as e:
            last_exception = e

            if attempt == max_retries:
                break

            delay = min(
                initial_delay * (exponential_base ** attempt),
                max_delay
            )

            if jitter:
                delay = delay * (1 + random.random() * 0.5)

            logger.warning(
                f"Attempt {attempt + 1}/{max_retries + 1} failed: {e}. "
                f"Retrying in {delay:.2f}s..."
            )

            if on_retry:
                on_retry(attempt + 1, e)

            await asyncio.sleep(delay)

    raise RetryError(
        f"All {max_retries + 1} attempts failed",
        last_exception=last_exception
    )


def with_retry(
    max_retries: int = 3,
    initial_delay: float = 1.0,
    max_delay: float = 60.0,
    exponential_base: float = 2.0,
    jitter: bool = True,
    retryable_exceptions: Tuple[Type[Exception], ...] = (Exception,),
):
    """Decorator to add retry logic to an async function."""
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs) -> T:
            return await retry_with_backoff(
                func,
                *args,
                max_retries=max_retries,
                initial_delay=initial_delay,
                max_delay=max_delay,
                exponential_base=exponential_base,
                jitter=jitter,
                retryable_exceptions=retryable_exceptions,
                **kwargs,
            )
        return wrapper
    return decorator


class RetryState:
    def __init__(self, max_retries: int = 3):
        self.max_retries = max_retries
        self.attempts = 0
        self.last_exception: Optional[Exception] = None
        self.success = False

    def record_attempt(self, exception: Optional[Exception] = None) -> None:
        self.attempts += 1
        if exception:
            self.last_exception = exception
        else:
            self.success = True

    def should_retry(self) -> bool:
        return not self.success and self.attempts <= self.max_retries

    def get_delay(
        self,
        initial_delay: float = 1.0,
        exponential_base: float = 2.0,
        max_delay: float = 60.0,
        jitter: bool = True,
    ) -> float:
        """Calculate delay for next retry."""
        delay = min(
            initial_delay * (exponential_base ** (self.attempts - 1)),
            max_delay
        )
        if jitter:
            delay = delay * (1 + random.random() * 0.5)
        return delay
