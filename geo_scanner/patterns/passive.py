"""Passive detection of age verification infrastructure (SDKs, cookies, compliance text)."""

import re
from typing import Dict, List, Optional
from dataclasses import dataclass, field


@dataclass
class PassiveDetectionResult:
    detected: bool
    confidence: int
    indicators: List[Dict]
    industry_detected: Optional[str]
    compliance_text_found: List[str]
    av_cookies_found: List[str]
    av_scripts_found: List[str]
    targeted_states: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "detected": self.detected,
            "confidence": self.confidence,
            "indicators": self.indicators,
            "industry_detected": self.industry_detected,
            "compliance_text_found": self.compliance_text_found,
            "av_cookies_found": self.av_cookies_found,
            "av_scripts_found": self.av_scripts_found,
            "targeted_states": self.targeted_states,
        }


AV_COOKIE_PATTERNS = [
    r"^age[_-]?verified",
    r"^age[_-]?check",
    r"^age[_-]?gate",
    r"^over[_-]?(18|21)",
    r"^adult[_-]?verified",
    r"^dob[_-]?verified",
    r"^av[_-]?session",
    r"^av[_-]?passed",
    r"^av[_-]?verified",
    r"^legal[_-]?age",
    r"age_verification",
    r"agegate",
    r"age_gate",
]

AV_SDK_PATTERNS = [
    (r"veriff\.com", "Veriff SDK"),
    (r"cdn\.veriff", "Veriff SDK"),
    (r"jumio\.com", "Jumio SDK"),
    (r"netverify\.com", "Jumio SDK"),
    (r"onfido\.com", "Onfido SDK"),
    (r"sdk\.onfido", "Onfido SDK"),
    (r"yoti\.com", "Yoti SDK"),
    (r"withpersona\.com", "Persona SDK"),
    (r"persona-js", "Persona SDK"),
    (r"trulioo\.com", "Trulioo SDK"),
    (r"au10tix\.com", "AU10TIX SDK"),
    (r"sumsub\.com", "Sumsub SDK"),
    (r"idenfy\.com", "Idenfy SDK"),
    (r"ondato\.com", "Ondato SDK"),

    (r"agechecker\.net", "AgeChecker SDK"),
    (r"ageverif\.com", "AgeVerif SDK"),
    (r"ageid\.com", "AgeID SDK"),
    (r"verifymyage\.com", "VerifyMyAge SDK"),
    (r"agechecked\.com", "AgeChecked SDK"),
    (r"agecheck\.io", "AgeCheck SDK"),
    (r"ageprotect\.com", "AgeProtect SDK"),
    (r"diageoagegate\.com", "Diageo Age Gate"),

    (r"geocomply\.com", "GeoComply SDK"),
    (r"geoguard\.net", "GeoGuard SDK"),

    (r"/agegate[/_-]?.*\.js", "Age Gate Script"),
    (r"/age[_-]?gate\.js", "Age Gate Script"),
    (r"/age[_-]?verif[ication]*\.js", "Age Verification Script"),
    (r"agegate\.js", "Age Gate Script"),
    (r"age-gate\.js", "Age Gate Script"),
]

AV_CSS_PATTERNS = [
    (r"age[_-]?disclaimer\.css", "Age disclaimer CSS", 25),
    (r"age[_-]?gate\.css", "Age gate CSS", 25),
    (r"age[_-]?verif[ication]*\.css", "Age verification CSS", 25),
    (r"adult[_-]?warning\.css", "Adult warning CSS", 20),
    (r"over[_-]?18\.css", "Over 18 CSS", 20),
]

AV_RESOURCE_PATTERNS = [
    (r"/ageverification/", "AV resource directory", 20),
    (r"/age-verification/", "AV resource directory", 20),
    (r"/age_verification/", "AV resource directory", 20),
    (r"/agegate/", "Age gate directory", 20),
    (r"/age-gate/", "Age gate directory", 20),
]

ANALYTICS_AV_PATTERNS = [
    (r"data-event\s*=\s*['\"]?age[_-]?verif", "AV event tracking", 20),
    (r"data-label\s*=\s*['\"]?(over|under)[_-]?18", "AV label tracking", 15),
    (r"ep\.event.*=.*av[_-]?(?:modal|verification|gate)", "GA AV event", 20),
    (r"gtag.*['\"]?age[_-]?verif", "Google Tag AV", 15),
    (r"gtm.*age[_-]?verif", "GTM AV tracking", 15),
    (r"content_group['\"]?\s*[:=]\s*['\"]?av[_-]?modal", "GA content group AV", 20),
    (r"event_category['\"]?\s*[:=]\s*['\"]?age", "GA event category AV", 15),
]

JS_CONFIG_AV_PATTERNS = [
    (r"['\"]?show_disclaimer['\"]?\s*:\s*true", "JS config show_disclaimer", 30),
    (r"xv\.disclaimer\.display\s*\(", "xvideos disclaimer JS call", 35),
    (r"['\"]?disclaimer['\"]?\s*:\s*\{[^}]*['\"]?en['\"]?:", "disclaimer config object", 25),

    (r"['\"]?ageGateEnabled['\"]?\s*:\s*true", "JS config ageGateEnabled", 30),
    (r"['\"]?age_gate['\"]?\s*:\s*true", "JS config age_gate", 30),
    (r"['\"]?showAgeGate['\"]?\s*:\s*true", "JS config showAgeGate", 30),
    (r"['\"]?requireAgeVerification['\"]?\s*:\s*true", "JS config requireAgeVerification", 30),
    (r"['\"]?isAgeRestricted['\"]?\s*:\s*true", "JS config isAgeRestricted", 25),
    (r"['\"]?adultContent['\"]?\s*:\s*true", "JS config adultContent", 20),

    (r"['\"]?ageVerify['\"]?\s*:\s*\{[^}]*['\"]?enabled['\"]?\s*:\s*true", "ageVerify config enabled", 30),
    (r"['\"]?age_verify['\"]?\s*:\s*\{[^}]*['\"]?enabled['\"]?\s*:\s*true", "age_verify config enabled", 30),
    (r"['\"]?ageVerification['\"]?\s*:\s*\{[^}]*['\"]?enabled['\"]?\s*:\s*true", "ageVerification config enabled", 30),
    (r"['\"]?countries['\"]?\s*:\s*\{[^}]*['\"]?US['\"]?\s*:\s*\[", "US state AV targeting", 25),
    (r"['\"]?countries['\"]?\s*:\s*\{[^}]*['\"]?GB['\"]?\s*:\s*\[", "UK AV targeting", 25),


    (r"ageVerification\s*\.\s*init\s*\(", "ageVerification init call", 30),
    (r"ageGate\s*\.\s*show\s*\(", "ageGate show call", 30),
    (r"showAgeModal\s*\(\s*\)", "showAgeModal call", 25),
    (r"displayAgeVerification\s*\(", "displayAgeVerification call", 25),

    (r"""['"<]div[^>]*id\s*=\s*['"\\]?age[_-]?verif""", "JS template age-verification id", 35),
    (r"""['"<]div[^>]*class\s*=\s*['"\\][^'"]*age[_-]?gate""", "JS template age-gate class", 35),
    (r"""['"<]div[^>]*class\s*=\s*['"\\][^'"]*age[_-]?modal""", "JS template age-modal class", 35),

    (r"window\.closeAV\s*\(", "window.closeAV function", 35),
    (r"closeAgeVerification\s*\(", "closeAgeVerification function", 30),
    (r"closeAgeGate\s*\(", "closeAgeGate function", 30),
    (r"dismissAgeModal\s*\(", "dismissAgeModal function", 30),
    (r"hideAgePopup\s*\(", "hideAgePopup function", 30),

    (r"""onclick\s*=\s*['"\\]?window\.closeAV""", "AV close onclick handler", 35),
    (r"""18\+.*<button""", "18+ text with button in JS", 30),

    (r"\.disclaimer-overlay\s*\{", "disclaimer-overlay CSS class", 30),
    (r"\.disclaimer-opened\b", "disclaimer-opened CSS trigger class", 30),
    (r"\.age-gate-overlay\s*\{", "age-gate-overlay CSS class", 35),
    (r"\.age-modal\s*\{", "age-modal CSS class", 30),
    (r"\.age-verification-modal\s*\{", "age-verification-modal CSS class", 35),
    (r"\.age-popup\s*\{", "age-popup CSS class", 30),
    (r"\.adult-warning\s*\{", "adult-warning CSS class", 30),
    (r"\.content-warning-overlay\s*\{", "content-warning-overlay CSS class", 25),
]

COMPLIANCE_TEXT_PATTERNS = [
    (r"(adult\s*)?signature\s*required\s*(at|upon|for)\s*delivery", "delivery_signature"),
    (r"id\s*(will\s*be\s*)?(required|checked|verified)\s*(at|upon)\s*delivery", "delivery_id_check"),
    (r"age\s*verif\w*\s*(at|upon|during)\s*(delivery|checkout)", "delivery_verification"),
    (r"must\s*be\s*(18|21)\s*to\s*(receive|accept)\s*delivery", "delivery_age_requirement"),

    (r"age\s*verif\w*\s*(required\s*)?(at|during)\s*checkout", "checkout_verification"),
    (r"(we|you)\s*(will|may)\s*verify\s*(your\s*)?age", "verification_notice"),
    (r"(we\s*)?require\s*(age|id|identity)\s*verification", "verification_required"),

    (r"(we\s*)?compl(y|iance)\s*with\s*(all\s*)?(age|tobacco|alcohol|gambling)\s*(verification\s*)?(law|regulation)", "regulatory_compliance"),
    (r"pact\s*act\s*compli(ant|ance)", "pact_act"),
    (r"tobacco\s*21", "tobacco_21"),
    (r"(responsible\s*)?(retailer|vendor)\s*(certification|program)", "responsible_retailer"),

    (r"by\s*(placing\s*an?\s*)?order.*you\s*(confirm|certify|agree).*legal\s*age", "order_age_confirmation"),
    (r"(customers?|users?)\s*must\s*be\s*(at\s*least\s*)?(18|21)", "customer_age_requirement"),
    (r"(we\s*)?(only\s*)?(sell|ship)\s*to\s*(customers?|individuals?)\s*(who\s*are\s*)?(18|21)\s*(\+|or\s*older)", "sales_age_restriction"),
]

INDUSTRY_INDICATORS = {
    "alcohol": [
        (r"\b(wine|wines|winery|vineyard)\b", 10),
        (r"\b(beer|beers|brewery|brewing|craft\s*beer)\b", 10),
        (r"\b(whiskey|whisky|bourbon|scotch)\b", 15),
        (r"\b(vodka|gin|rum|tequila|brandy|cognac)\b", 15),
        (r"\b(liquor|spirits|cocktail)\b", 10),
        (r"\b(alcohol|alcoholic\s*beverage)\b", 15),
        (r"\badd\s*to\s*cart.*(\d+\s*ml|\d+\s*oz|bottle|750ml|1L)\b", 10),
        (r"\b(champagne|prosecco|sparkling\s*wine)\b", 10),
    ],
    "tobacco": [
        (r"\b(cigar|cigars|cigarette|cigarettes)\b", 15),
        (r"\b(tobacco|pipe\s*tobacco)\b", 15),
        (r"\b(vape|vaping|e-?cigarette|e-?cig)\b", 15),
        (r"\b(nicotine|nic\s*salt)\b", 15),
        (r"\b(hookah|shisha)\b", 10),
    ],
    "cannabis": [
        (r"\b(cannabis|marijuana|weed)\b", 20),
        (r"\b(dispensary|dispensaries)\b", 20),
        (r"\b(thc|cbd\s*products?)\b", 15),
        (r"\b(edibles?|gummies?|tincture)\b", 10),
        (r"\b(recreational|medical)\s*(cannabis|marijuana)\b", 20),
    ],
    "gambling": [
        (r"\b(place\s*(a\s*)?bet|bet\s*now|bet\s*slip)\b", 25),
        (r"\b(your\s*balance|deposit\s*now|withdraw)\b", 20),
        (r"\b(my\s*bets|active\s*bets|pending\s*bets)\b", 25),
        (r"\b(add\s*to\s*betslip|betting\s*odds)\b", 25),
        (r"\b(sportsbook\s*bonus|welcome\s*bonus.*bet)\b", 20),
        (r"\b(responsible\s*gambling|gambling\s*help|gamble\s*responsibly)\b", 15),
        (r"\b(licensed\s*gambling|gambling\s*license)\b", 15),
        (r"\b(play\s*now|spin\s*now|play\s*slots)\b", 20),
        (r"\b(live\s*dealer|live\s*casino)\b", 25),
    ],
    "adult_content": [
        (r"\b(adult\s*content|adult\s*entertainment)\b", 20),
        (r"\b(18\+|21\+)\s*(only|content|site)\b", 15),
        (r"\bexplicit\s*(content|material)\b", 15),
        (r"\bmature\s*audiences?\s*only\b", 10),
    ],
}


def extract_targeted_states(html: str) -> List[str]:
    """Return US state codes flagged for age verification in inline JS config.

    Matches things like "countries":{"US":["TX","LA","UT"]}.
    """
    targeted_states = []

    patterns = [
        r'"US"\s*:\s*\[([^\]]+)\]',
        r'"us"\s*:\s*\[([^\]]+)\]',
        r'["\']?states["\']?\s*:\s*\[([^\]]+)\]',
        r'["\']?targetStates["\']?\s*:\s*\[([^\]]+)\]',
        r'["\']?avStates["\']?\s*:\s*\[([^\]]+)\]',
    ]

    for pattern in patterns:
        matches = re.findall(pattern, html, re.IGNORECASE)
        for match in matches:
            states = re.findall(r'["\']([A-Z]{2})["\']', match.upper())
            state_names = re.findall(r'["\'](\w+)["\']', match.lower())

            for state in states:
                if state not in targeted_states:
                    targeted_states.append(state)

            state_name_to_code = {
                "texas": "TX", "louisiana": "LA", "utah": "UT",
                "virginia": "VA", "arkansas": "AR", "montana": "MT",
                "mississippi": "MS", "north_carolina": "NC", "ohio": "OH",
                "florida": "FL", "indiana": "IN", "idaho": "ID",
                "tennessee": "TN", "kentucky": "KY", "nebraska": "NE",
            }
            for name in state_names:
                code = state_name_to_code.get(name.replace("-", "_"))
                if code and code not in targeted_states:
                    targeted_states.append(code)

    return targeted_states


def detect_passive_indicators(
    html: str,
    text: str,
    scripts: List[str],
    cookies: List[str],
) -> PassiveDetectionResult:
    """Detect AV infrastructure even when not visible (checkout, registration, region-specific)."""
    indicators = []
    confidence = 0
    av_cookies = []
    av_scripts = []
    compliance_text = []
    industry_detected = None

    for cookie in cookies:
        cookie_lower = cookie.lower()
        for pattern in AV_COOKIE_PATTERNS:
            if re.search(pattern, cookie_lower, re.IGNORECASE):
                av_cookies.append(cookie)
                confidence += 15
                indicators.append({
                    "type": "av_cookie",
                    "value": cookie,
                    "weight": 15,
                })
                break

    for script_url in scripts:
        script_lower = script_url.lower()
        for pattern, sdk_name in AV_SDK_PATTERNS:
            if re.search(pattern, script_lower, re.IGNORECASE):
                av_scripts.append(script_url)
                confidence += 20
                indicators.append({
                    "type": "av_sdk",
                    "value": sdk_name,
                    "url": script_url,
                    "weight": 20,
                })
                break

    for script_url in scripts:
        script_lower = script_url.lower()
        for pattern, description, weight in AV_CSS_PATTERNS:
            if re.search(pattern, script_lower, re.IGNORECASE):
                av_scripts.append(script_url)
                confidence += weight
                indicators.append({
                    "type": "av_css",
                    "value": description,
                    "url": script_url,
                    "weight": weight,
                })
                break

    all_urls = scripts + [html]
    for url_or_html in all_urls:
        for pattern, description, weight in AV_RESOURCE_PATTERNS:
            if re.search(pattern, url_or_html, re.IGNORECASE):
                confidence += weight
                indicators.append({
                    "type": "av_resource_dir",
                    "value": description,
                    "weight": weight,
                })
                break

    for pattern, description, weight in ANALYTICS_AV_PATTERNS:
        if re.search(pattern, html, re.IGNORECASE):
            confidence += weight
            indicators.append({
                "type": "analytics_av",
                "value": description,
                "weight": weight,
            })

    js_config_detected = False
    for pattern, description, weight in JS_CONFIG_AV_PATTERNS:
        if re.search(pattern, html, re.IGNORECASE):
            js_config_detected = True
            confidence += weight
            indicators.append({
                "type": "js_config_av",
                "value": description,
                "weight": weight,
            })
            break

    search_text = (text + " " + html).lower()
    for pattern, compliance_type in COMPLIANCE_TEXT_PATTERNS:
        if re.search(pattern, search_text, re.IGNORECASE):
            compliance_text.append(compliance_type)
            confidence += 10
            indicators.append({
                "type": "compliance_text",
                "value": compliance_type,
                "weight": 10,
            })

    industry_scores: Dict[str, int] = {}
    for industry, patterns in INDUSTRY_INDICATORS.items():
        score = 0
        for pattern, weight in patterns:
            if re.search(pattern, search_text, re.IGNORECASE):
                score += weight
        if score >= 20:
            industry_scores[industry] = score

    if industry_scores:
        industry_detected = max(industry_scores, key=industry_scores.get)
        industry_score = industry_scores[industry_detected]

        if industry_score >= 30:
            confidence += 10
            indicators.append({
                "type": "industry",
                "value": industry_detected,
                "score": industry_score,
                "weight": 10,
            })

    confidence = min(confidence, 100)

    has_av_scripts = len(av_scripts) > 0

    has_strong_cookies = len(av_cookies) >= 2

    has_compliance_industry = len(compliance_text) >= 2 and industry_detected

    has_analytics_av = any(ind["type"] == "analytics_av" for ind in indicators)

    has_av_resources = any(ind["type"] == "av_resource_dir" for ind in indicators)

    has_js_config_av = any(ind["type"] == "js_config_av" for ind in indicators)

    detected = (has_av_scripts or has_strong_cookies or has_compliance_industry
                or has_analytics_av or has_av_resources or has_js_config_av)

    if not detected and industry_detected:
        confidence = min(confidence, 20)

    targeted_states = extract_targeted_states(html)
    if targeted_states:
        indicators.append({
            "type": "geo_targeted_av",
            "value": f"AV enabled for states: {', '.join(targeted_states)}",
            "states": targeted_states,
            "weight": 25,
        })
        if not detected:
            detected = True
            confidence = max(confidence, 30)

    return PassiveDetectionResult(
        detected=detected,
        confidence=confidence if detected else min(confidence, 15),
        indicators=indicators,
        industry_detected=industry_detected,
        compliance_text_found=compliance_text,
        av_cookies_found=av_cookies,
        av_scripts_found=av_scripts,
        targeted_states=targeted_states,
    )
