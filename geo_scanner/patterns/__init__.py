"""Detection patterns for age verification."""

from .keywords import KEYWORD_PATTERNS, KEYWORD_WEIGHTS
from .providers import PROVIDER_SIGNATURES
from .forms import FORM_PATTERNS
from .geo import AGE_VERIFICATION_STATES, GEO_BLOCK_PATTERNS

__all__ = [
    "KEYWORD_PATTERNS",
    "KEYWORD_WEIGHTS",
    "PROVIDER_SIGNATURES",
    "FORM_PATTERNS",
    "AGE_VERIFICATION_STATES",
    "GEO_BLOCK_PATTERNS",
]
