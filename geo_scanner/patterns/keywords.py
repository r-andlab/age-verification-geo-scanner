"""Regex keyword patterns for age-verification detection, tiered by confidence."""

import re
from typing import Dict, List, Pattern

HIGH_CONFIDENCE_KEYWORDS: List[str] = [
    r"age\s*verification\s*(required|is\s*required|needed)",
    r"verify\s*your\s*age\s*(to\s*continue|to\s*enter|to\s*access|before|first)",
    r"confirm\s*your\s*age\s*(to\s*continue|to\s*enter|to\s*access|before|first)",
    r"please\s*verify\s*(your\s*)?age",
    r"please\s*confirm\s*(your\s*)?age",
    r"age\s*gate",
    r"age\s*check\s*(required|is\s*required)",

    r"you\s*must\s*be\s*(at\s*least\s*)?(18|21|19|20)\s*(years?\s*old|\+|or\s*older)\s*(to\s*enter|to\s*view|to\s*access|to\s*continue)",
    r"must\s*be\s*(18|21)\s*(or\s*older|\+)\s*to\s*(enter|view|access|continue|purchase)",
    r"(18|21)\s*\+\s*(only|to\s*enter|to\s*view|required)\s*-?\s*(site|content|access)?",

    r"are\s*you\s*(at\s*least\s*)?(18|21|19|20)\s*(years?\s*old|or\s*older|\+)\s*\?",
    r"are\s*you\s*of\s*legal\s*(drinking\s*)?age\s*\?",
    r"(are|is)\s*(you|the\s*user)\s*over\s*(18|21)",

    r"enter\s*your\s*(date\s*of\s*)?birth(date)?(\s*to\s*continue|\s*to\s*verify)?",
    r"date\s*of\s*birth\s*verification",
    r"verify\s*your\s*(date\s*of\s*)?birth",
    r"provide\s*your\s*date\s*of\s*birth",

    r"id\s*verification\s*(required|is\s*required|needed)",
    r"identity\s*verification\s*(required|is\s*required|needed)",
    r"upload\s*(your\s*)?(id|identification|driver'?s?\s*license|passport)",
    r"scan\s*(your\s*)?(id|identification|driver'?s?\s*license)",
    r"proof\s*of\s*age\s*(required|is\s*required|needed)",

    r"this\s*(website|site)\s*contains\s*(adult|explicit|pornographic)\s*content.*(must\s*be|verify|confirm)",
    r"(adult|explicit)\s*content\s*warning.*(must\s*be|verify|confirm|18|21)",
    r"by\s*(entering|continuing)\s*(this\s*site|you)\s*(agree|confirm|certify|affirm|acknowledge)\s*(that\s*)?(you\s*are|to\s*be)\s*(18|21|of\s*legal\s*age)",
    r"certify\s*(that\s*)?(i\s*am|you\s*are)\s*(at\s*least\s*)?(18|21)",
    r"confirm\s*(that\s*)?(you\s*are|i\s*am)\s*(at\s*least\s*)?(18|21)\s*(years?\s*old)?",

    r"this\s*is\s*an?\s*adult\s*(website|site)",
    r"(you\s*)?affirm\s*(that\s*)?(you\s*are|i\s*am)\s*(at\s*least\s*)?(18|21)",
    r"(you\s*)?acknowledge\s*(that\s*)?(you\s*are|i\s*am)\s*(at\s*least\s*)?(18|21)",
    r"contains\s*age[_-]?restricted\s*materials?",
    r"sexually\s*explicit\s*content",
    r"nudity\s*and\s*explicit",

    r"(in\s*)?compliance\s*with\s*(state\s*)?(age\s*verification|hb\s*\d+|sb\s*\d+)",
    r"pursuant\s*to\s*(texas|louisiana|utah|virginia|montana)\s*(law|hb|sb)",
    r"required\s*by\s*(state\s*)?law\s*to\s*verify",
    r"age\s*verification\s*law\s*(requires?|mandates?)",
    r"defendonlineprivacy",

    r"(this\s*)?(website|site|content)\s*(is\s*)?(not\s*)?(available|accessible)\s*(in\s*your|in\s*this)\s*(state|region|location)",
    r"we\s*(have\s*)?(disabled|blocked|restricted)\s*access\s*(from|in)\s*(your|this)\s*(state|region)",
    r"access\s*(to\s*this\s*site\s*)?(is\s*)?(restricted|blocked|disabled)\s*(in|from)\s*(your|this)",
    r"due\s*to\s*(state\s*)?(age\s*verification|new\s*)?(laws?|legislation|requirements?)",

    r"18歳以上",
    r"年齢確認",
    r"年齢認証",
    r"成人向け",
    r"あなたは18歳以上ですか",

    r"年龄验证",
    r"我已年满18岁",
    r"未满18岁禁止",
    r"已满18周岁",
]

MEDIUM_CONFIDENCE_KEYWORDS: List[str] = [
    r"restricted\s*to\s*(adults?|those)\s*(18|21)\s*(and|or)\s*(over|older)",
    r"for\s*adults?\s*(18|21)\s*(\+|and\s*over)\s*only",
    r"(18|21)\s*\+\s*only",
    r"adults?\s*only\s*-\s*(18|21)",

    r"legal\s*drinking\s*age\s*(required|verification|to\s*purchase)",
    r"legal\s*gambling\s*age\s*(required|verification)",
    r"must\s*be\s*of\s*legal\s*age\s*(to\s*purchase|to\s*enter|to\s*access|in\s*your)",

    r"kyc\s*verification\s*(required|process|check)",
    r"know\s*your\s*customer\s*verification",
    r"geolocation\s*(check|verification)\s*(required|failed|in\s*progress)",
    r"verify\s*(your\s*)?(identity|location)\s*(to\s*continue|to\s*play|to\s*bet)",
    r"self-?exclusion\s*(program|option|available)",

    r"age\s*verification\s*(at|upon)\s*delivery",
    r"id\s*(required|checked|verified)\s*(at|upon)\s*delivery",
    r"adult\s*signature\s*required\s*(at|upon|for)\s*delivery",

    r"pact\s*act\s*(compliance|compliant|requires)",
    r"tobacco\s*21\s*(law|compliance|requires)",
    r"must\s*be\s*21\s*to\s*(purchase|buy)\s*(tobacco|vape|nicotine)",

    r"(21|18)\s*\+\s*(to\s*)?(purchase|buy)\s*(cannabis|marijuana)",
    r"medical\s*marijuana\s*card\s*(required|verification)",
    r"mmj\s*card\s*(required|verification)",
    r"valid\s*id\s*required\s*(for|at)\s*(purchase|pickup|delivery)",

    r"\bnsfw\b\s*(content|warning|18\+)",
    r"adult\s*entertainment\s*(18|21)",
    r"explicit\s*(content|material)\s*warning",
    r"mature\s*audiences?\s*only",
    r"not\s*suitable\s*for\s*(minors|children|those\s*under)",
    r"(leave|exit)\s*(this\s*)?(site|immediately)\s*if\s*(you\s*are\s*)?(under|not)\s*(18|21|of\s*legal\s*age)",
    r"18\s*u\.?s\.?c\.?\s*2257",
    r"2257\s*(compliance|statement)",

    r"la\s*wallet\s*(age\s*)?(verification|verify)",
    r"digital\s*id\s*(verification|required|needed)",
    r"mobile\s*driver'?s?\s*license\s*(verification|required)",
    r"use\s*(your\s*)?(la\s*wallet|digital\s*id)\s*to\s*verify",

    r"facial\s*age\s*(estimation|verification|scan)",
    r"selfie\s*(verification|required|to\s*verify)",
    r"take\s*a\s*selfie\s*to\s*(verify|confirm|prove)",
    r"liveness\s*(check|detection|verification)",
    r"biometric\s*(age\s*)?(verification|check)",

    r"vpn\s*(detected|blocked|not\s*allowed)",
    r"(please\s*)?(disable|turn\s*off)\s*(your\s*)?vpn",
    r"vpn\s*users?\s*(are\s*)?(not\s*)?(allowed|permitted|blocked)",
    r"proxy\s*(detected|blocked|not\s*allowed)",
]

LOW_CONFIDENCE_KEYWORDS: List[str] = [
    r"i\s*(am|'m)\s*(over\s*)?(18|21)\s*(years?\s*old)?",
    r"yes,?\s*i\s*(am|'m)\s*(18|21|of\s*legal\s*age)",
]

BUTTON_TEXT_PATTERNS: List[str] = [
    r"i\s*am\s*(18|21)\s*(or\s*older|\+|years)",
    r"i\s*am\s*(18|21)\s*or\s*older\s*-?\s*enter",
    r"i\s*am\s*under\s*(18|21)\s*-?\s*exit",
    r"yes,?\s*i('m|\s*am)\s*(18|21|of\s*legal\s*age|an?\s*adult)",
    r"verify\s*(my\s*)?age",
    r"confirm\s*(my\s*)?age",
    r"i('m|\s*am)\s*of\s*legal\s*age",
    r"i\s*(agree|accept)\s*and\s*(enter|continue)",
    r"\benter\s*(adult\s*)?(site|content)",
    r"\bview\s+adult\s+content",
    r"i\s*certify\s*(i\s*am|that)",
    r"(i\s*am|i'm)\s*an?\s*adult",
    r"exit\s*(site|here)\s*if\s*under",
    r"leave\s*site",
    r"i\s*am\s*not\s*(18|21|of\s*legal\s*age)",
    r"enter\s*-?\s*i\s*am\s*(18|21)",
    r"(18|21)\s*years?\s*old\s*or\s*older",

    r"i\s*agree\s*-?\s*i\s*(am|'m)\s*(18|21)",
    r"i\s*understand\s*and\s*(wish\s*to\s*)?(enter|continue|proceed)",
    r"proceed\s*to\s*(site|content|adult)",
    r"\b(access|enter)\s+(now|site|content)\b",
    r"i\s*(have\s*)?(read|accept)\s*(and|the)\s*(agree|terms)",
    r"(yes|no),?\s*i\s*(am|'m)\s*(not\s*)?(18|21|over|under)",
    r"(over|under)\s*(18|21)\s*(enter|exit|yes|no)?",
    r"start\s*(age\s*)?(verification|verify)",
    r"verify\s*(with|using)\s*(id|yoti|la\s*wallet|selfie)",
    r"scan\s*(my\s*)?(id|face|selfie)",
    r"take\s*(a\s*)?selfie",
    r"use\s*la\s*wallet",
    r"continue\s*with\s*(verification|yoti|id)",
]

FALSE_POSITIVE_INDICATORS: List[str] = [
    r"drink\s*responsibly",
    r"gamble\s*responsibly",
    r"please\s*drink\s*responsibly",
    r"enjoy\s*responsibly",
    r"responsible\s*(drinking|gaming|gambling)",

    r"terms\s*(of\s*service|and\s*conditions)",
    r"privacy\s*policy",
    r"cookie\s*policy",

    r"by\s*entering\s*(this\s*site|you)\s*agree\s*to\s*(our|the)\s*(terms|privacy)",
    r"enter\s*site",
    r"continue\s*to\s*site",
]

COMPILED_FALSE_POSITIVES = [re.compile(p, re.IGNORECASE) for p in FALSE_POSITIVE_INDICATORS]

KEYWORD_WEIGHTS: Dict[str, int] = {
    "high": 30,
    "medium": 15,
    "low": 3,
    "button": 10,
}

def _compile_patterns(patterns: List[str]) -> List[Pattern]:
    """Compile patterns case-insensitively."""
    return [re.compile(p, re.IGNORECASE) for p in patterns]


KEYWORD_PATTERNS: Dict[str, List[Pattern]] = {
    "high": _compile_patterns(HIGH_CONFIDENCE_KEYWORDS),
    "medium": _compile_patterns(MEDIUM_CONFIDENCE_KEYWORDS),
    "low": _compile_patterns(LOW_CONFIDENCE_KEYWORDS),
    "button": _compile_patterns(BUTTON_TEXT_PATTERNS),
}


def find_keywords(text: str) -> Dict[str, List[str]]:
    """Return matched keyword patterns grouped by confidence level."""
    results: Dict[str, List[str]] = {
        "high": [],
        "medium": [],
        "low": [],
        "button": [],
    }

    for level, patterns in KEYWORD_PATTERNS.items():
        for pattern in patterns:
            matches = pattern.findall(text)
            if matches:
                results[level].append(pattern.pattern)

    return results


def calculate_keyword_score(matches: Dict[str, List[str]]) -> int:
    """Score keyword matches on a 0-100 confidence scale."""
    score = 0

    if matches.get("high"):
        high_count = min(len(matches["high"]), 3)
        score += KEYWORD_WEIGHTS["high"] * high_count

    if matches.get("medium"):
        medium_count = min(len(matches["medium"]), 2)
        score += KEYWORD_WEIGHTS["medium"] * medium_count

    if matches.get("low"):
        low_count = min(len(matches["low"]), 2)
        score += KEYWORD_WEIGHTS["low"] * low_count

    if matches.get("button"):
        button_count = min(len(matches["button"]), 2)
        score += KEYWORD_WEIGHTS["button"] * button_count

    if not matches.get("high") and not matches.get("medium") and not matches.get("low"):
        score = min(score, 15)
    elif not matches.get("high") and not matches.get("medium"):
        score = min(score, 25)

    return min(score, 100)


def has_false_positive_indicators(text: str) -> bool:
    """Return True if text contains false-positive phrases such as "drink responsibly" footers."""
    for pattern in COMPILED_FALSE_POSITIVES:
        if pattern.search(text):
            return True
    return False


def adjust_score_for_context(score: int, text: str, matches: Dict[str, List[str]]) -> int:
    """Lower the score for likely false positives, but only when no high/medium keyword matched.

    Real age gates that also carry Terms/Privacy boilerplate keep their score.
    """
    if matches.get("high"):
        return score

    if matches.get("medium"):
        return score

    if matches.get("button"):
        if has_false_positive_indicators(text) and not matches.get("low"):
            score = int(score * 0.75)
        return score

    if has_false_positive_indicators(text):
        score = score // 2

    return score
