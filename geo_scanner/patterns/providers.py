"""Known age verification provider signatures."""

from dataclasses import dataclass
from typing import List, Dict
import re


@dataclass
class ProviderSignature:
    """Signature for detecting a known AV provider."""

    name: str
    display_name: str
    script_patterns: List[str]
    dom_patterns: List[str]
    network_patterns: List[str]
    cookie_patterns: List[str]
    weight: int = 30

    def matches_script(self, url: str) -> bool:
        """Check if a script URL matches this provider."""
        return any(re.search(p, url, re.IGNORECASE) for p in self.script_patterns)

    def matches_dom(self, html: str) -> bool:
        """Check if HTML contains DOM patterns for this provider."""
        return any(re.search(p, html, re.IGNORECASE) for p in self.dom_patterns)

    def matches_network(self, url: str) -> bool:
        """Check if a network request matches this provider."""
        return any(re.search(p, url, re.IGNORECASE) for p in self.network_patterns)

    def matches_cookie(self, cookie_name: str) -> bool:
        """Check if a cookie name matches this provider."""
        return any(re.search(p, cookie_name, re.IGNORECASE) for p in self.cookie_patterns)


PROVIDER_SIGNATURES: Dict[str, ProviderSignature] = {
    "yoti": ProviderSignature(
        name="yoti",
        display_name="Yoti",
        script_patterns=[
            r"yoti\.com",
            r"yotibutton",
            r"yoti-sdk",
            r"yoti.*\.js",
            r"@getyoti/react-face-capture",
            r"getyoti",
        ],
        dom_patterns=[
            r"yoti-button",
            r"yoti-share-button",
            r"data-yoti",
            r"class=\"[^\"]*yoti[^\"]*\"",
            r"id=\"[^\"]*yoti[^\"]*\"",
            r"Yoti\.FaceCaptureModule",
            r"FaceCapture",
            r"clientSdkId",
        ],
        network_patterns=[
            r"api\.yoti\.com",
            r"yoti\.com/share",
            r"age\.yoti\.com",
        ],
        cookie_patterns=[
            r"yoti",
        ],
        weight=35,
    ),
    "veriff": ProviderSignature(
        name="veriff",
        display_name="Veriff",
        script_patterns=[
            r"veriff\.com",
            r"veriff-sdk",
            r"veriff.*\.js",
            r"cdn\.veriff\.me",
            r"@veriff/js-sdk",
            r"@veriff/incontext-sdk",
        ],
        dom_patterns=[
            r"veriff-",
            r"data-veriff",
            r"class=\"[^\"]*veriff[^\"]*\"",
            r"id=\"[^\"]*veriff[^\"]*\"",
            r"id=\"veriff-root\"",
            r"parentId.*veriff",
        ],
        network_patterns=[
            r"api\.veriff\.com",
            r"magic\.veriff\.com",
            r"cdn\.veriff\.me",
        ],
        cookie_patterns=[
            r"veriff",
        ],
        weight=35,
    ),
    "jumio": ProviderSignature(
        name="jumio",
        display_name="Jumio",
        script_patterns=[
            r"jumio\.com",
            r"netverify",
            r"jumio-sdk",
        ],
        dom_patterns=[
            r"jumio-",
            r"netverify",
            r"data-jumio",
            r"class=\"[^\"]*jumio[^\"]*\"",
        ],
        network_patterns=[
            r"api\.jumio\.com",
            r"netverify\.com",
        ],
        cookie_patterns=[
            r"jumio",
            r"netverify",
        ],
        weight=35,
    ),
    "onfido": ProviderSignature(
        name="onfido",
        display_name="Onfido",
        script_patterns=[
            r"onfido\.com",
            r"onfido-sdk",
            r"onfido.*\.js",
        ],
        dom_patterns=[
            r"onfido-",
            r"data-onfido",
            r"class=\"[^\"]*onfido[^\"]*\"",
            r"onfido-mount",
        ],
        network_patterns=[
            r"api\.onfido\.com",
            r"sdk\.onfido\.com",
        ],
        cookie_patterns=[
            r"onfido",
        ],
        weight=35,
    ),
    "agechecker": ProviderSignature(
        name="agechecker",
        display_name="AgeChecker.Net",
        script_patterns=[
            r"agechecker\.net",
            r"agechecker.*\.js",
        ],
        dom_patterns=[
            r"agechecker\.net",
            r"age-checker-widget",
            r"data-agechecker",
        ],
        network_patterns=[
            r"api\.agechecker\.net",
            r"verify\.agechecker\.net",
        ],
        cookie_patterns=[
            r"agechecker_",
            r"agechecker_session",
        ],
        weight=35,
    ),
    "shufti_pro": ProviderSignature(
        name="shufti_pro",
        display_name="Shufti Pro",
        script_patterns=[
            r"shuftipro\.com",
            r"shufti.*\.js",
        ],
        dom_patterns=[
            r"shuftipro",
            r"shufti-",
            r"data-shufti",
        ],
        network_patterns=[
            r"api\.shuftipro\.com",
            r"shuftipro\.com",
        ],
        cookie_patterns=[
            r"shufti",
        ],
        weight=35,
    ),
    "idnow": ProviderSignature(
        name="idnow",
        display_name="IDnow",
        script_patterns=[
            r"idnow\.io",
            r"idnow.*\.js",
        ],
        dom_patterns=[
            r"idnow-",
            r"data-idnow",
        ],
        network_patterns=[
            r"api\.idnow\.io",
            r"go\.idnow\.de",
        ],
        cookie_patterns=[
            r"idnow",
        ],
        weight=35,
    ),
    "trulioo": ProviderSignature(
        name="trulioo",
        display_name="Trulioo",
        script_patterns=[
            r"trulioo\.com",
            r"trulioo.*\.js",
        ],
        dom_patterns=[
            r"trulioo-",
            r"data-trulioo",
        ],
        network_patterns=[
            r"api\.trulioo\.com",
            r"gateway\.trulioo\.com",
        ],
        cookie_patterns=[
            r"trulioo",
        ],
        weight=35,
    ),
    "au10tix": ProviderSignature(
        name="au10tix",
        display_name="AU10TIX",
        script_patterns=[
            r"au10tix\.com",
            r"au10tix.*\.js",
        ],
        dom_patterns=[
            r"au10tix",
            r"data-au10tix",
        ],
        network_patterns=[
            r"api\.au10tix\.com",
        ],
        cookie_patterns=[
            r"au10tix",
        ],
        weight=35,
    ),
    "persona": ProviderSignature(
        name="persona",
        display_name="Persona",
        script_patterns=[
            r"withpersona\.com",
            r"persona-sdk",
            r"persona\.js",
        ],
        dom_patterns=[
            r"persona-widget",
            r"data-persona-",
            r"persona-verification",
            r"persona-inquiry",
        ],
        network_patterns=[
            r"api\.withpersona\.com",
            r"withpersona\.com/verify",
        ],
        cookie_patterns=[
            r"persona_inquiry",
            r"persona_session",
            r"withpersona",
        ],
        weight=35,
    ),
    "veratad": ProviderSignature(
        name="veratad",
        display_name="Veratad",
        script_patterns=[
            r"veratad\.com",
            r"veratad.*\.js",
        ],
        dom_patterns=[
            r"veratad-widget",
            r"data-veratad",
            r"veratad-verification",
        ],
        network_patterns=[
            r"api\.veratad\.com",
            r"agewire\.veratad\.com",
        ],
        cookie_patterns=[
            r"veratad_session",
            r"veratad_age",
        ],
        weight=30,
    ),
    "civic": ProviderSignature(
        name="civic",
        display_name="Civic",
        script_patterns=[
            r"civic\.com/pass",
            r"civic-pass",
            r"civic-sdk",
        ],
        dom_patterns=[
            r"civic-pass",
            r"civic-verification",
            r"data-civic-",
        ],
        network_patterns=[
            r"api\.civic\.com",
            r"getcivicliveness\.com",
        ],
        cookie_patterns=[
            r"civic_pass",
            r"civic_session",
        ],
        weight=30,
    ),
    "ageid": ProviderSignature(
        name="ageid",
        display_name="AgeID",
        script_patterns=[
            r"ageid\.com",
            r"ageid.*\.js",
            r"age-id\.com",
        ],
        dom_patterns=[
            r"id=\"age_gate\"",
            r"ageid-widget",
            r"ageid-verification",
            r"data-ageid-",
        ],
        network_patterns=[
            r"api\.ageid\.com",
            r"verify\.ageid\.com",
            r"age-id\.com/api",
        ],
        cookie_patterns=[
            r"ageid_session",
            r"ageid_verified",
        ],
        weight=40,
    ),
    "la_wallet": ProviderSignature(
        name="la_wallet",
        display_name="LA Wallet",
        script_patterns=[
            r"la-?wallet",
            r"lawallet\.com",
        ],
        dom_patterns=[
            r"la-?wallet",
            r"lawallet",
            r"louisiana\s*(digital\s*)?id",
        ],
        network_patterns=[
            r"lawallet\.com",
            r"api\.envoc\.com",
            r"la\.gov.*wallet",
        ],
        cookie_patterns=[
            r"lawallet",
            r"la_wallet",
        ],
        weight=40,
    ),
    "verifymyage": ProviderSignature(
        name="verifymyage",
        display_name="VerifyMy.Age",
        script_patterns=[
            r"verifymyage\.com",
            r"verifymyage.*\.js",
            r"verifymyagejs",
        ],
        dom_patterns=[
            r"verifymyage",
            r"verify-my-age",
            r"data-verifymyage",
        ],
        network_patterns=[
            r"api\.verifymyage\.com",
            r"verifymyage\.com",
        ],
        cookie_patterns=[
            r"verifymyage",
            r"vma_",
        ],
        weight=40,
    ),
    "agechecked": ProviderSignature(
        name="agechecked",
        display_name="AgeChecked",
        script_patterns=[
            r"agechecked\.com",
            r"agechecked.*\.js",
        ],
        dom_patterns=[
            r"agechecked",
            r"age-checked",
            r"data-agechecked",
        ],
        network_patterns=[
            r"api\.agechecked\.com",
            r"agechecked\.com",
        ],
        cookie_patterns=[
            r"agechecked",
            r"age_checked",
        ],
        weight=40,
    ),
    "privately_sa": ProviderSignature(
        name="privately_sa",
        display_name="Privately SA (Yoti Partner)",
        script_patterns=[
            r"privately\.eu",
            r"privately-sa\.com",
            r"privately-age",
        ],
        dom_patterns=[
            r"privately-age",
            r"privately-verification",
            r"data-privately-",
        ],
        network_patterns=[
            r"api\.privately\.eu",
            r"age\.privately\.eu",
        ],
        cookie_patterns=[
            r"privately_age",
            r"privately_session",
        ],
        weight=40,
    ),
    "aristotle": ProviderSignature(
        name="aristotle",
        display_name="Aristotle Integrity",
        script_patterns=[
            r"aristotle\.com",
            r"integrity\.aristotle\.com",
        ],
        dom_patterns=[
            r"aristotle-",
            r"data-aristotle",
        ],
        network_patterns=[
            r"api\.aristotle\.com",
            r"integrity\.aristotle\.com",
        ],
        cookie_patterns=[
            r"aristotle",
        ],
        weight=35,
    ),
    "facetec": ProviderSignature(
        name="facetec",
        display_name="FaceTec",
        script_patterns=[
            r"facetec\.com",
            r"facetec.*\.js",
            r"liveness3d",
        ],
        dom_patterns=[
            r"facetec",
            r"face-tec",
            r"liveness-check",
            r"3d-liveness",
        ],
        network_patterns=[
            r"api\.facetec\.com",
            r"facetec\.com",
        ],
        cookie_patterns=[
            r"facetec",
        ],
        weight=40,
    ),
    "ondato": ProviderSignature(
        name="ondato",
        display_name="Ondato",
        script_patterns=[
            r"ondato\.com",
            r"ondato.*\.js",
        ],
        dom_patterns=[
            r"ondato",
            r"data-ondato",
        ],
        network_patterns=[
            r"api\.ondato\.com",
            r"kyc\.ondato\.com",
        ],
        cookie_patterns=[
            r"ondato",
        ],
        weight=35,
    ),
    "idenfy": ProviderSignature(
        name="idenfy",
        display_name="Idenfy",
        script_patterns=[
            r"idenfy\.com",
            r"idenfy.*\.js",
        ],
        dom_patterns=[
            r"idenfy",
            r"data-idenfy",
        ],
        network_patterns=[
            r"api\.idenfy\.com",
            r"idenfy\.com",
        ],
        cookie_patterns=[
            r"idenfy",
        ],
        weight=35,
    ),
    "sumsub": ProviderSignature(
        name="sumsub",
        display_name="Sumsub",
        script_patterns=[
            r"sumsub\.com",
            r"sumsub.*\.js",
            r"websdk\.sumsub",
        ],
        dom_patterns=[
            r"sumsub",
            r"data-sumsub",
            r"sum-sub",
        ],
        network_patterns=[
            r"api\.sumsub\.com",
            r"cockpit\.sumsub\.com",
        ],
        cookie_patterns=[
            r"sumsub",
        ],
        weight=35,
    ),
    "geocomply": ProviderSignature(
        name="geocomply",
        display_name="GeoComply",
        script_patterns=[
            r"geocomply\.com",
            r"geocomply.*\.js",
            r"geoguard",
        ],
        dom_patterns=[
            r"geocomply",
            r"geoguard",
            r"data-geocomply",
        ],
        network_patterns=[
            r"api\.geocomply\.com",
            r"geocomply\.com",
            r"geoguard\.net",
        ],
        cookie_patterns=[
            r"geocomply",
            r"geoguard",
        ],
        weight=35,
    ),
    "checkout_age": ProviderSignature(
        name="checkout_age",
        display_name="Checkout Age Verification",
        script_patterns=[
            r"age-verification-checkout\.js",
            r"checkout-age-verify\.js",
        ],
        dom_patterns=[
            r"checkout-age-verification",
            r"age-verify-at-checkout",
            r"data-age-verification-checkout",
        ],
        network_patterns=[
            r"age-verification/checkout",
            r"verify-age/checkout",
        ],
        cookie_patterns=[
            r"age_verified_checkout",
            r"checkout_age_verified",
        ],
        weight=25,
    ),
    "bluecheck": ProviderSignature(
        name="bluecheck",
        display_name="BlueCheck",
        script_patterns=[
            r"bluecheck\.me",
            r"bluecheck.*\.js",
        ],
        dom_patterns=[
            r"bluecheck",
            r"data-bluecheck",
        ],
        network_patterns=[
            r"api\.bluecheck\.me",
            r"bluecheck\.me",
        ],
        cookie_patterns=[
            r"bluecheck",
        ],
        weight=35,
    ),
    "dutchie_verify": ProviderSignature(
        name="dutchie_verify",
        display_name="Dutchie Age Verification",
        script_patterns=[
            r"dutchie\.com/embed",
            r"dutchie-plus",
        ],
        dom_patterns=[
            r"dutchie-age-gate",
            r"dutchie-verification",
            r"data-dutchie-age",
        ],
        network_patterns=[
            r"api\.dutchie\.com/age",
            r"dutchie\.com/verify",
        ],
        cookie_patterns=[
            r"dutchie_age",
            r"dutchie_verified",
        ],
        weight=35,
    ),
    "jane_age": ProviderSignature(
        name="jane_age",
        display_name="Jane Technologies",
        script_patterns=[
            r"iheartjane\.com/embed",
            r"api\.iheartjane\.com",
        ],
        dom_patterns=[
            r"jane-age-gate",
            r"iheartjane-age",
            r"data-jane-age",
        ],
        network_patterns=[
            r"api\.iheartjane\.com/age",
            r"iheartjane\.com/verify",
        ],
        cookie_patterns=[
            r"jane_age_verified",
            r"iheartjane_age",
        ],
        weight=35,
    ),
    "hyperverge": ProviderSignature(
        name="hyperverge",
        display_name="HyperVerge",
        script_patterns=[
            r"hyperverge\.co",
            r"hv-camera-web",
            r"hyperverge.*\.js",
        ],
        dom_patterns=[
            r"hyperverge",
            r"hv-camera",
            r"data-hyperverge",
        ],
        network_patterns=[
            r"api\.hyperverge\.co",
            r"ind\.hyperverge\.co",
        ],
        cookie_patterns=[
            r"hyperverge",
            r"hv_session",
        ],
        weight=35,
    ),
    "incode": ProviderSignature(
        name="incode",
        display_name="Incode",
        script_patterns=[
            r"incode\.com",
            r"incode-sdk",
            r"incode.*\.js",
        ],
        dom_patterns=[
            r"incode-",
            r"data-incode",
            r"incode-container",
        ],
        network_patterns=[
            r"api\.incode\.com",
            r"saas\.incode\.com",
        ],
        cookie_patterns=[
            r"incode",
        ],
        weight=35,
    ),
    "daon": ProviderSignature(
        name="daon",
        display_name="Daon",
        script_patterns=[
            r"daon\.com",
            r"identityx",
            r"daon.*\.js",
        ],
        dom_patterns=[
            r"daon-",
            r"identityx",
            r"data-daon",
        ],
        network_patterns=[
            r"api\.daon\.com",
            r"identityx\.daon\.com",
        ],
        cookie_patterns=[
            r"daon",
            r"identityx",
        ],
        weight=35,
    ),
    "authenticid": ProviderSignature(
        name="authenticid",
        display_name="AuthenticID",
        script_patterns=[
            r"authenticid\.com",
            r"authentic-?id.*\.js",
        ],
        dom_patterns=[
            r"authenticid",
            r"authentic-id",
            r"data-authenticid",
        ],
        network_patterns=[
            r"api\.authenticid\.com",
            r"verify\.authenticid\.com",
        ],
        cookie_patterns=[
            r"authenticid",
        ],
        weight=35,
    ),
    "token_of_trust": ProviderSignature(
        name="token_of_trust",
        display_name="Token of Trust",
        script_patterns=[
            r"tokenoftrust\.com",
            r"tot-sdk",
            r"tokenoftrust.*\.js",
        ],
        dom_patterns=[
            r"tokenoftrust",
            r"token-of-trust",
            r"tot-verification",
        ],
        network_patterns=[
            r"api\.tokenoftrust\.com",
            r"tokenoftrust\.com/verify",
        ],
        cookie_patterns=[
            r"tokenoftrust",
            r"tot_",
        ],
        weight=35,
    ),
    "privo": ProviderSignature(
        name="privo",
        display_name="PRIVO",
        script_patterns=[
            r"privo\.com",
            r"privo-id",
            r"privo.*\.js",
        ],
        dom_patterns=[
            r"privo-",
            r"privo-widget",
            r"data-privo",
        ],
        network_patterns=[
            r"api\.privo\.com",
            r"privoid\.privo\.com",
        ],
        cookie_patterns=[
            r"privo",
        ],
        weight=35,
    ),
    "k_id": ProviderSignature(
        name="k_id",
        display_name="k-ID",
        script_patterns=[
            r"k-id\.com",
            r"kid-sdk",
        ],
        dom_patterns=[
            r"k-id-",
            r"kid-verification",
            r"data-kid-",
        ],
        network_patterns=[
            r"api\.k-id\.com",
        ],
        cookie_patterns=[
            r"k_id",
            r"kid_",
        ],
        weight=35,
    ),
    "microblink": ProviderSignature(
        name="microblink",
        display_name="Microblink",
        script_patterns=[
            r"microblink\.com",
            r"blinkid",
            r"microblink.*\.js",
        ],
        dom_patterns=[
            r"microblink",
            r"blinkid",
            r"data-microblink",
        ],
        network_patterns=[
            r"api\.microblink\.com",
            r"blinkid\.microblink\.com",
        ],
        cookie_patterns=[
            r"microblink",
            r"blinkid",
        ],
        weight=35,
    ),
    "ageverify_plugin": ProviderSignature(
        name="ageverify_plugin",
        display_name="AgeVerify Plugin",
        script_patterns=[
            r"ageverify\.co",
            r"ageverify\.com",
            r"ageverify.*\.js",
        ],
        dom_patterns=[
            r"ageverify",
            r"av-modal",
            r"av-popup",
            r"data-ageverify",
        ],
        network_patterns=[
            r"ageverify\.co",
            r"ageverify\.com",
        ],
        cookie_patterns=[
            r"ageverify",
            r"av_verified",
        ],
        weight=35,
    ),
    "age_gate_wp": ProviderSignature(
        name="age_gate_wp",
        display_name="Age Gate (WordPress)",
        script_patterns=[
            r"age-gate/public/js",
            r"agegate.*\.js",
        ],
        dom_patterns=[
            r"age-gate__",
            r"age-gate--",
            r"class=\"[^\"]*age-gate[^\"]*\"",
            r"data-age-gate",
        ],
        network_patterns=[
            r"age-gate/",
        ],
        cookie_patterns=[
            r"age_gate",
            r"age-gate",
        ],
        weight=30,
    ),
    "verifymyage_new": ProviderSignature(
        name="verifymyage_new",
        display_name="VerifyMy",
        script_patterns=[
            r"verifymy\.io",
            r"verifymyage\.com",
            r"verifymy.*\.js",
        ],
        dom_patterns=[
            r"verifymy",
            r"verify-my-age",
            r"data-verifymy",
        ],
        network_patterns=[
            r"oauth\.verifymyage\.com",
            r"sandbox\.verifymyage\.com",
            r"api\.verifymy\.io",
        ],
        cookie_patterns=[
            r"verifymy",
            r"vma_session",
        ],
        weight=40,
    ),
    "didit": ProviderSignature(
        name="didit",
        display_name="Didit",
        script_patterns=[
            r"didit\.me",
            r"didit-sdk",
        ],
        dom_patterns=[
            r"didit-",
            r"data-didit",
        ],
        network_patterns=[
            r"api\.didit\.me",
            r"didit\.me/verify",
        ],
        cookie_patterns=[
            r"didit",
        ],
        weight=35,
    ),
    "agego": ProviderSignature(
        name="agego",
        display_name="AgeGo",
        script_patterns=[
            r"agego\.com",
            r"agego.*\.js",
        ],
        dom_patterns=[
            r"agego",
            r"age-go",
            r"data-agego",
            r"ageVerify",
            r"requireAgeVerification",
        ],
        network_patterns=[
            r"agego\.com",
        ],
        cookie_patterns=[
            r"agego",
        ],
        weight=40,
    ),
    "pumpverify": ProviderSignature(
        name="pumpverify",
        display_name="PumpVerify",
        script_patterns=[
            r"pumpverify\.com",
            r"cdnm\.techpump\.com",
        ],
        dom_patterns=[
            r"pump-verify__disclaimer",
            r"pumpVerifyModal",
            r"pumpVerifyEnabled",
            r"loginPopupPump",
            r"isPumpVerifyEnabled",
        ],
        network_patterns=[
            r"pumpverify\.com",
        ],
        cookie_patterns=[
            r"pumpverify",
        ],
        weight=40,
    ),
}


def detect_providers(
    html: str,
    script_urls: List[str],
    network_urls: List[str],
    cookies: List[str],
) -> List[Dict]:
    """Detect known age verification providers from page scripts, DOM, network, and cookies."""
    detected = []

    for provider_id, signature in PROVIDER_SIGNATURES.items():
        matches = {
            "script": False,
            "dom": False,
            "network": False,
            "cookie": False,
        }

        for url in script_urls:
            if signature.matches_script(url):
                matches["script"] = True
                break

        if signature.matches_dom(html):
            matches["dom"] = True

        for url in network_urls:
            if signature.matches_network(url):
                matches["network"] = True
                break

        for cookie in cookies:
            if signature.matches_cookie(cookie):
                matches["cookie"] = True
                break

        should_detect = matches["dom"] or matches["cookie"]

        if should_detect:
            detected.append({
                "provider": signature.display_name,
                "provider_id": provider_id,
                "matches": matches,
                "weight": signature.weight,
            })

    return detected


def calculate_provider_score(detected_providers: List[Dict]) -> int:
    """Score detected providers on a 0-100 confidence scale."""
    if not detected_providers:
        return 0

    max_weight = max(p["weight"] for p in detected_providers)

    best_provider = max(detected_providers, key=lambda p: sum(p["matches"].values()))
    match_count = sum(best_provider["matches"].values())

    score = max_weight + (match_count - 1) * 5

    return min(score, 100)
