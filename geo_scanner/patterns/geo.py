"""Geo-based age gate detection for US state laws (Texas, Louisiana, Utah, etc.)."""

import re
from typing import Dict, List, Optional, Pattern
from dataclasses import dataclass


AGE_VERIFICATION_STATES: Dict[str, str] = {
    "TX": "Texas",
    "LA": "Louisiana",
    "UT": "Utah",
    "AR": "Arkansas",
    "VA": "Virginia",
    "MS": "Mississippi",
    "MT": "Montana",
    "NC": "North Carolina",
    "IN": "Indiana",
    "ID": "Idaho",
    "KS": "Kansas",
    "KY": "Kentucky",
    "NE": "Nebraska",
    "OK": "Oklahoma",
    "FL": "Florida",
}


@dataclass
class GeoDetectionResult:
    detected: bool
    geo_blocked: bool
    state_specific: bool
    vpn_blocked: bool
    cdn_blocked: bool
    states_mentioned: List[str]
    patterns_matched: List[str]
    score: int

    def to_dict(self) -> Dict:
        return {
            "detected": self.detected,
            "geo_blocked": self.geo_blocked,
            "state_specific": self.state_specific,
            "vpn_blocked": self.vpn_blocked,
            "cdn_blocked": self.cdn_blocked,
            "states_mentioned": self.states_mentioned,
            "patterns_matched": self.patterns_matched,
            "score": self.score,
        }


GEO_BLOCK_PATTERNS: List[str] = [
    r"(this\s*)?(content|site|website)\s*(is\s*)?(not\s*)?(available|accessible)\s*(in\s*)?your\s*(region|location|state|country|jurisdiction)",
    r"(we\s*)?(have\s*)?(disabled|blocked|restricted)\s*access\s*(to\s*this\s*site)?\s*(in|from)\s*your\s*(state|region|location|jurisdiction)",
    r"access\s*(to\s*this\s*site)?\s*(is\s*)?(not\s*)?(available|blocked|restricted)\s*(in|from)\s*your\s*(state|region|jurisdiction)",
    r"(unavailable|inaccessible)\s*(in|from)\s*your\s*(state|region|location|jurisdiction)",

    r"(this\s*)?(site|content|service)\s*(is\s*)?(unavailable|blocked|restricted)\s*(in|for)\s*(your\s*)?(jurisdiction|location|region)",
    r"(we\s*)?cannot\s*(provide|offer)\s*(this\s*)?(service|content|access)\s*(in|to)\s*your\s*(state|region|jurisdiction)",
    r"(sorry|unfortunately).{0,20}(not\s*available|unavailable|blocked)\s*(in|from)\s*your\s*(state|location|region|jurisdiction)",

    r"due\s*to\s*(state|local|government|new)\s*(law|legislation|regulation|requirements?)[^.]{0,80}(not\s*available|unavailable|blocked|restricted|disabled|no\s*longer\s*available)",
    r"comply(ing)?\s*with\s*(state|local|new)\s*(law|legislation|regulation|age\s*verification)[^.]{0,80}(not\s*available|unavailable|blocked|restricted|disabled|no\s*longer\s*available)",
    r"(age\s*verification|id\s*verification)\s*(is\s*)?(now\s*)?(required|mandatory)\s*(by|under|per)\s*(state\s*)?(law|legislation)",

    r"(texas|louisiana|utah|arkansas|virginia|mississippi|montana|north\s*carolina|indiana|idaho|kansas|kentucky|nebraska|oklahoma|florida|south\s*carolina|tennessee|alabama|arizona|georgia|wyoming|south\s*dakota|north\s*dakota|ohio|missouri)\s*(age\s*verification\s*)?\b(law|legislation|act|bill|senate\s*bill|house\s*bill)\b",
    r"(hb|sb|act)\s*\d+\s*(requires?|mandates?)\s*(age|id|identity)\s*verif",
    r"(your\s*)?(state|jurisdiction)\s*(now\s*)?requires?\s*(age|id|identity)\s*verification",

    r"(vpn|proxy|anonymizer)\s*(use\s*)?(is\s*)?(detected|blocked|not\s*allowed|prohibited)",
    r"(please\s*)?(disable|turn\s*off)\s*(your\s*)?(vpn|proxy)\s*(to\s*access|to\s*continue|to\s*verify)",
    r"cannot\s*(access|view|verify)\s*(this\s*)?(site|content|your\s*age)\s*(while|when)\s*(using|connected\s*to)\s*(a\s*)?(vpn|proxy)",

    r"(you\s*)?(will\s*be|are\s*being)\s*redirected\s*to\s*(complete\s*)?(age|id|identity)\s*verif",
    r"redirecting\s*(you\s*)?to\s*(our\s*)?(age|id|identity)\s*verification\s*(partner|provider|page)",

    r"unfortunately.{0,30}not\s*available\s*in\s*your\s*(state|region|area)",
    r"this\s*(website|site)\s*is\s*not\s*available.{0,30}due\s*to.{0,20}legislation",
    r"access.{0,20}restricted\s*based\s*on\s*your\s*location",
    r"complying\s*with.{0,20}state\s*law",
    r"we.{0,20}disabled\s*access.{0,20}your\s*(state|region)",
    r"content.{0,20}not\s*accessible.{0,20}your\s*(jurisdiction|location|state)",

    r"disable\s*access\s*to\s*(our\s*)?(website|site).{0,20}in\s+\w+",
    r"elected\s*officials.{0,40}requiring\s*us\s*to\s*verify\s*your\s*age",

    r"is\s*(unavailable|not\s*available)\s*in\s*the\s*state\s*of\s+\w+",

    r"we'?re\s*sorry,?\s*it'?s\s*come\s*to\s*this",

    r"\b(hb\s*1181|act\s*440|hb\s*142|sb\s*287|sb\s*1515|act\s*689|hb\s*1315|hb\s*1126|sb\s*544|hb\s*498|sb\s*394|hb\s*278|lb\s*1092|sb\s*1959)\b",
]

CDN_BLOCK_PATTERNS: List[str] = [
    r"sorry,?\s*you\s*have\s*been\s*blocked",
    r"you\s*are\s*unable\s*to\s*access",
    r"cloudflare\s*ray\s*id",
    r"why\s*have\s*i\s*been\s*blocked",
    r"this\s*website\s*is\s*using\s*a\s*security\s*service",
    r"the\s*action\s*you\s*just\s*performed\s*triggered\s*the\s*security\s*solution",
    r"performance\s*&?\s*security\s*by\s*cloudflare",

    r"access\s*denied\s*-?\s*sucuri",
    r"blocked\s*by\s*(the\s*)?(firewall|waf|security)",
    r"your\s*(ip|request)\s*(has\s*been|was)\s*(blocked|banned|denied)",
    r"automated\s*(access|request|traffic)\s*(is\s*)?(not\s*)?allowed",
    r"bot\s*(detection|protection|blocked)",
    r"suspicious\s*activity\s*(detected|from\s*your)",

    r"access\s*denied.*akamai",
    r"reference\s*#\d+\.\w+\.\w+",

    r"request\s*blocked\s*by\s*aws\s*waf",

    r"press\s*&?\s*hold\s*to\s*confirm",
    r"blocked\s*by\s*perimeterx",

    r"blocked\s*by\s*datadome",

    r"checking\s*(your|the)\s*browser",
    r"please\s*(complete|solve)\s*(the\s*)?captcha",
    r"verify\s*you\s*are\s*(a\s*)?human",
    r"one\s*more\s*step",
]

COMPILED_CDN_PATTERNS: List[Pattern] = [
    re.compile(p, re.IGNORECASE) for p in CDN_BLOCK_PATTERNS
]

STATE_LEGAL_CONTEXT_PATTERNS: List[str] = [
    r"\b(texas|louisiana|utah|arkansas|virginia|mississippi|montana|north\s*carolina|indiana|idaho|kansas|kentucky|nebraska|oklahoma|florida|south\s*carolina|tennessee|alabama|arizona|georgia|wyoming|south\s*dakota|north\s*dakota|ohio|missouri)\b.{0,30}\b(law|legislation|regulation|requirement|act|bill|statute|mandate|compliance)\b",
    r"\b(law|legislation|regulation|requirement|act|bill|statute|mandate|compliance)\b.{0,30}\b(texas|louisiana|utah|arkansas|virginia|mississippi|montana|north\s*carolina|indiana|idaho|kansas|kentucky|nebraska|oklahoma|florida|south\s*carolina|tennessee|alabama|arizona|georgia|wyoming|south\s*dakota|north\s*dakota|ohio|missouri)\b",

    r"\b(texas|louisiana|utah|arkansas|virginia|mississippi|montana|north\s*carolina|indiana|idaho|kansas|kentucky|nebraska|oklahoma|florida|south\s*carolina|tennessee|alabama|arizona|georgia|wyoming|south\s*dakota|north\s*dakota|ohio|missouri)\b.{0,30}\bage\s*verif",
    r"\bage\s*verif.{0,30}\b(texas|louisiana|utah|arkansas|virginia|mississippi|montana|north\s*carolina|indiana|idaho|kansas|kentucky|nebraska|oklahoma|florida|south\s*carolina|tennessee|alabama|arizona|georgia|wyoming|south\s*dakota|north\s*dakota|ohio|missouri)\b",

    r"\b(texas|louisiana|utah|arkansas|virginia|mississippi|montana|north\s*carolina|indiana|idaho|kansas|kentucky|nebraska|oklahoma|florida|south\s*carolina|tennessee|alabama|arizona|georgia|wyoming|south\s*dakota|north\s*dakota|ohio|missouri)\b.{0,30}\b(blocked|unavailable|restricted|disabled)\b",

    r"\b(tx|la|ut|ar|va|ms|mt|nc|in|id|ks|ky|ne|ok|fl|sc|tn|al|az|ga|wy|sd|nd|oh|mo)\s+(law|legislation|act|bill|statute|hb|sb)\b",
]

COMPILED_GEO_PATTERNS: List[Pattern] = [
    re.compile(p, re.IGNORECASE) for p in GEO_BLOCK_PATTERNS
]

COMPILED_STATE_LEGAL_PATTERNS: List[Pattern] = [
    re.compile(p, re.IGNORECASE) for p in STATE_LEGAL_CONTEXT_PATTERNS
]


def detect_cdn_block(text: str, html: Optional[str] = None) -> bool:
    """Detect if page is a CDN/WAF block page (Cloudflare, etc.)."""
    search_text = text.lower()
    if html:
        search_text += " " + html.lower()

    for pattern in COMPILED_CDN_PATTERNS:
        if pattern.search(search_text):
            return True
    return False


BOT_CHALLENGE_PATTERNS: List[str] = [
    r"checking\s*(your|the)\s*browser",
    r"just\s*a\s*moment",
    r"cf[-_]?challenge",
    r"turnstile",

    r"hcaptcha\.com",
    r"h-captcha",

    r"recaptcha",
    r"google\.com/recaptcha",

    r"press\s*&?\s*hold\s*to\s*confirm",
    r"human\s*challenge",
    r"px-captcha",

    r"datadome.*captcha",
    r"dd\.captcha",

    r"please\s*(complete|solve)\s*(the\s*)?captcha",
    r"verify\s*you\s*are\s*(a\s*)?human",
    r"bot\s*(detection|protection|check)",
    r"are\s*you\s*(a\s*)?robot",
]

COMPILED_BOT_PATTERNS: List[Pattern] = [
    re.compile(p, re.IGNORECASE) for p in BOT_CHALLENGE_PATTERNS
]


def detect_bot_challenge(text: str, html: Optional[str] = None) -> Optional[str]:
    """Return the matched snippet if the page is a bot challenge (Cloudflare, CAPTCHA, etc.), else None."""
    search_text = text.lower()
    if html:
        search_text += " " + html.lower()

    for pattern in COMPILED_BOT_PATTERNS:
        match = pattern.search(search_text)
        if match:
            return match.group(0)
    return None


def detect_geo_restrictions(text: str, html: Optional[str] = None) -> GeoDetectionResult:
    """Detect geo-based age gate patterns in page content."""
    patterns_matched: List[str] = []
    states_mentioned: List[str] = []

    geo_blocked = False
    vpn_blocked = False
    cdn_blocked = False

    search_text = text.lower()
    if html:
        search_text += " " + _extract_legal_sections(html)

    cdn_blocked = detect_cdn_block(text, html)

    for pattern in COMPILED_GEO_PATTERNS:
        matches = pattern.findall(search_text)
        if matches:
            patterns_matched.append(pattern.pattern)
            if "vpn" in pattern.pattern.lower() or "proxy" in pattern.pattern.lower():
                vpn_blocked = True
            if "blocked" in pattern.pattern.lower() or "unavailable" in pattern.pattern.lower():
                geo_blocked = True

    for pattern in COMPILED_STATE_LEGAL_PATTERNS:
        matches = pattern.findall(search_text)
        if matches:
            for match in matches:
                match_text = match if isinstance(match, str) else " ".join(match)
                match_lower = match_text.lower()

                for state_code, state_name in AGE_VERIFICATION_STATES.items():
                    state_lower = state_name.lower()
                    code_lower = state_code.lower()

                    if state_lower in match_lower or f" {code_lower} " in f" {match_lower} ":
                        if state_name not in states_mentioned:
                            states_mentioned.append(state_name)

    score = 0
    if patterns_matched:
        score += 25
        score += min(len(patterns_matched) * 5, 15)
    if states_mentioned and patterns_matched:
        score += 10

    if vpn_blocked:
        score += 10

    detected = bool(patterns_matched)
    state_specific = bool(states_mentioned) and detected

    return GeoDetectionResult(
        detected=detected,
        geo_blocked=geo_blocked,
        state_specific=state_specific,
        vpn_blocked=vpn_blocked,
        cdn_blocked=cdn_blocked,
        states_mentioned=states_mentioned if detected else [],
        patterns_matched=patterns_matched,
        score=score,
    )


def _extract_legal_sections(html: str) -> str:
    """Extract HTML sections likely to contain legal notices."""
    import re

    legal_text = []

    legal_patterns = [
        r'<(?:div|section|aside)[^>]*(?:class|id)=["\'][^"\']*(?:legal|notice|warning|alert|modal|popup|gate|block|restriction)[^"\']*["\'][^>]*>(.*?)</(?:div|section|aside)>',
        r'<(?:p|span)[^>]*(?:class|id)=["\'][^"\']*(?:legal|notice|warning|alert)[^"\']*["\'][^>]*>(.*?)</(?:p|span)>',
    ]

    html_lower = html.lower()
    for pattern in legal_patterns:
        matches = re.findall(pattern, html_lower, re.DOTALL | re.IGNORECASE)
        for match in matches:
            clean_text = re.sub(r'<[^>]+>', ' ', match)
            legal_text.append(clean_text)

    return " ".join(legal_text)


def get_state_law_info(state_name: str) -> Optional[Dict]:
    """Return a state's age verification law details, or None if unknown."""
    laws = {
        "Texas": {
            "law": "HB 1181",
            "effective_date": "September 1, 2023",
            "description": "Requires age verification for sites with >33% adult content",
            "method_required": "Government ID or digital ID",
            "penalty": "Up to $10,000 per violation",
        },
        "Louisiana": {
            "law": "Act 440 (HB 142)",
            "effective_date": "January 1, 2023",
            "description": "First state to require age verification for adult sites",
            "method_required": "Digital ID (LA Wallet), Government ID, or transaction data",
            "penalty": "Up to $5,000 per day + $10,000 per violation",
        },
        "Utah": {
            "law": "SB 287",
            "effective_date": "May 3, 2023",
            "description": "Requires reasonable age verification methods",
            "method_required": "Government ID or commercially reasonable method",
            "penalty": "Civil liability for damages",
        },
        "Virginia": {
            "law": "SB 1515",
            "effective_date": "July 1, 2023",
            "description": "Age verification for adult content sites",
            "method_required": "Commercial database or reasonable verification",
            "penalty": "Civil liability for damages",
        },
        "Arkansas": {
            "law": "Act 689 (HB 1315)",
            "effective_date": "July 1, 2023",
            "description": "Age verification for adult content",
            "method_required": "ID verification",
            "penalty": "Civil liability",
        },
        "Mississippi": {
            "law": "HB 1126",
            "effective_date": "July 1, 2024",
            "description": "Age verification for adult websites",
            "method_required": "Age verification service",
            "penalty": "Civil liability",
        },
        "Montana": {
            "law": "SB 544",
            "effective_date": "January 1, 2024",
            "description": "Age verification requirements",
            "method_required": "Reasonable verification",
            "penalty": "Civil liability",
        },
        "North Carolina": {
            "law": "HB 8",
            "effective_date": "January 1, 2024",
            "description": "Age verification for adult content websites",
            "method_required": "Age verification service",
            "penalty": "Civil liability for damages",
        },
        "Indiana": {
            "law": "SB 17",
            "effective_date": "July 1, 2024",
            "description": "Age verification for adult content",
            "method_required": "Reasonable verification method",
            "penalty": "Civil liability",
        },
        "Idaho": {
            "law": "HB 498",
            "effective_date": "July 1, 2024",
            "description": "Age verification requirements",
            "method_required": "Government ID or reasonable method",
            "penalty": "Civil liability",
        },
        "Kansas": {
            "law": "SB 394",
            "effective_date": "July 1, 2024",
            "description": "Age verification for adult websites",
            "method_required": "Age verification service",
            "penalty": "Civil liability",
        },
        "Kentucky": {
            "law": "HB 278",
            "effective_date": "July 1, 2024",
            "description": "Age verification requirements",
            "method_required": "Reasonable verification",
            "penalty": "Civil liability",
        },
        "Nebraska": {
            "law": "LB 1092",
            "effective_date": "July 1, 2024",
            "description": "Age verification for adult content",
            "method_required": "Age verification service",
            "penalty": "Civil liability",
        },
        "Oklahoma": {
            "law": "SB 1959",
            "effective_date": "November 1, 2024",
            "description": "Age verification requirements",
            "method_required": "Reasonable verification method",
            "penalty": "Civil liability",
        },
        "Florida": {
            "law": "HB 3",
            "effective_date": "January 1, 2025",
            "description": "Age verification for adult content websites",
            "method_required": "Age verification service",
            "penalty": "Civil liability for damages",
        },
    }

    return laws.get(state_name)
