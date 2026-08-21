"""Form and modal patterns for age verification detection."""

import re
from dataclasses import dataclass
from typing import List, Dict, Set
from bs4 import BeautifulSoup, Tag


@dataclass
class FormPattern:
    name: str
    description: str
    selectors: List[str]
    attribute_patterns: Dict[str, List[str]]
    context_required: bool
    weight: int


AGE_CONTEXT_PATTERNS = [
    r"\bage[_-]?verif",
    r"\bage[_-]?gate",
    r"\bage[_-]?check",
    r"\badult[_-]?verif",
    r"\bverify[_-]?age",
    r"\bconfirm[_-]?age",
    r"\bid[_-]?verif",
    r"\bidentity[_-]?verif",
    r"\bdob[_-]?verif",
    r"\bbirth[_-]?date[_-]?verif",
    r"\bkyc\b",
    r"\bknow[_-]?your[_-]?customer",
]

COMPILED_AGE_CONTEXT = [re.compile(p, re.IGNORECASE) for p in AGE_CONTEXT_PATTERNS]


def _has_age_context(elem: Tag, max_depth: int = 5) -> bool:
    """Return True if a parent within max_depth levels looks like an age-verification container."""
    current = elem.parent
    depth = 0

    while current and depth < max_depth:
        if current.name in ['html', 'body', '[document]']:
            break

        elem_class = " ".join(current.get("class", []))
        for pattern in COMPILED_AGE_CONTEXT:
            if pattern.search(elem_class):
                return True

        elem_id = current.get("id", "")
        for pattern in COMPILED_AGE_CONTEXT:
            if pattern.search(elem_id):
                return True

        for attr, value in current.attrs.items():
            if attr.startswith("data-"):
                if isinstance(value, list):
                    value = " ".join(value)
                for pattern in COMPILED_AGE_CONTEXT:
                    if pattern.search(str(value)):
                        return True

        current = current.parent
        depth += 1

    return False


def _get_nearby_text(elem: Tag, char_limit: int = 200) -> str:
    texts = []

    parent = elem.parent
    if parent:
        parent_text = parent.get_text(separator=" ", strip=True)
        texts.append(parent_text[:char_limit])

    elem_id = elem.get("id")
    if elem_id and parent:
        root = elem.find_parent(["form", "div", "section"]) or parent
        label = root.find("label", attrs={"for": elem_id})
        if label:
            texts.append(label.get_text(strip=True))

    for sibling in [elem.previous_sibling, elem.next_sibling]:
        if sibling and hasattr(sibling, 'get_text'):
            texts.append(sibling.get_text(strip=True)[:100])

    return " ".join(texts).lower()


AGE_VERIFICATION_TEXT_PATTERNS = [
    r"\b(?:21|18|19|20)\s*(?:years?\s*(?:of\s*age|old|or\s*older)|\+)",
    r"\bverify\s*(?:your\s*)?age\b",
    r"\bconfirm\s*(?:your\s*)?age\b",
    r"\bdate\s*of\s*birth\b",
    r"\blegal\s*(?:drinking\s*)?age\b",
    r"\bage\s*verif",
    r"\bid\s*verif",
    r"\bidentity\s*verif",
    r"\bupload\s*(?:your\s*)?(?:id|license|passport)\b",
    r"\bgovernment\s*(?:issued\s*)?id\b",
    r"\bdriver'?s?\s*license\b",
]

COMPILED_AGE_TEXT = [re.compile(p, re.IGNORECASE) for p in AGE_VERIFICATION_TEXT_PATTERNS]


def _has_age_text_nearby(elem: Tag) -> bool:
    """Return True if age-verification text appears near the element."""
    nearby_text = _get_nearby_text(elem)
    for pattern in COMPILED_AGE_TEXT:
        if pattern.search(nearby_text):
            return True
    return False


FORM_PATTERNS: List[FormPattern] = [
    FormPattern(
        name="dob_input",
        description="Date of birth input field",
        selectors=[
            "input[name*='date_of_birth']",
            "input[name*='dateofbirth']",
            "input[name*='birthdate']",
            "input[id*='date_of_birth']",
            "input[id*='dateofbirth']",
            "input[id*='birthdate']",
        ],
        attribute_patterns={
            "name": [r"date[_-]?of[_-]?birth", r"birth[_-]?date", r"dob(?![a-z])"],
            "id": [r"date[_-]?of[_-]?birth", r"birth[_-]?date", r"dob(?![a-z])"],
        },
        context_required=False,
        weight=25,
    ),
    FormPattern(
        name="dob_select_group",
        description="Date of birth select dropdowns (requires day+month+year)",
        selectors=[],
        attribute_patterns={
            "name": [r"birth[_-]?day", r"birth[_-]?month", r"birth[_-]?year", r"dob[_-]?day", r"dob[_-]?month", r"dob[_-]?year"],
            "id": [r"birth[_-]?day", r"birth[_-]?month", r"birth[_-]?year", r"dob[_-]?day", r"dob[_-]?month", r"dob[_-]?year"],
        },
        context_required=False,
        weight=25,
    ),
    FormPattern(
        name="age_checkbox",
        description="Age confirmation checkbox",
        selectors=[
            "input[type='checkbox'][name*='age_confirm']",
            "input[type='checkbox'][name*='age_verify']",
            "input[type='checkbox'][name*='over_21']",
            "input[type='checkbox'][name*='over_18']",
            "input[type='checkbox'][name*='is_adult']",
            "input[type='checkbox'][id*='age_confirm']",
            "input[type='checkbox'][id*='age_verify']",
        ],
        attribute_patterns={
            "name": [r"age[_-]?confirm", r"age[_-]?verif", r"over[_-]?(?:18|21)", r"is[_-]?adult", r"legal[_-]?age"],
            "id": [r"age[_-]?confirm", r"age[_-]?verif", r"over[_-]?(?:18|21)", r"is[_-]?adult", r"legal[_-]?age"],
        },
        context_required=True,
        weight=20,
    ),
    FormPattern(
        name="id_document_upload",
        description="Government ID document upload field",
        selectors=[
            "input[type='file'][name*='id_document']",
            "input[type='file'][name*='identity']",
            "input[type='file'][name*='passport']",
            "input[type='file'][name*='license_upload']",
            "input[type='file'][name*='drivers_license']",
            "input[type='file'][id*='id_document']",
            "input[type='file'][id*='identity_upload']",
        ],
        attribute_patterns={
            "name": [r"id[_-]?document", r"identity[_-]?(?:document|upload)", r"passport[_-]?upload", r"license[_-]?upload", r"drivers?[_-]?license"],
            "id": [r"id[_-]?document", r"identity[_-]?(?:document|upload)", r"passport[_-]?upload", r"license[_-]?upload", r"drivers?[_-]?license"],
            "accept": [r"image/"],
        },
        context_required=True,
        weight=35,
    ),
    FormPattern(
        name="selfie_capture",
        description="Selfie/liveness capture for ID verification",
        selectors=[
            "button[class*='selfie-capture']",
            "button[class*='take-selfie']",
            "div[class*='liveness-check']",
            "div[class*='face-verification']",
        ],
        attribute_patterns={
            "class": [r"selfie[_-]?capture", r"take[_-]?selfie", r"liveness[_-]?check", r"face[_-]?verif", r"biometric[_-]?check"],
            "id": [r"selfie[_-]?capture", r"liveness", r"face[_-]?verif", r"biometric"],
        },
        context_required=True,
        weight=40,
    ),
    FormPattern(
        name="id_front_back_upload",
        description="Front and back ID document upload",
        selectors=[
            "input[type='file'][name*='front_id']",
            "input[type='file'][name*='back_id']",
            "input[type='file'][name*='id_front']",
            "input[type='file'][name*='id_back']",
        ],
        attribute_patterns={
            "name": [r"(?:front|back)[_-]?(?:id|document|license)", r"(?:id|document|license)[_-]?(?:front|back)"],
            "id": [r"(?:front|back)[_-]?(?:id|document|license)", r"(?:id|document|license)[_-]?(?:front|back)"],
            "class": [r"id[_-]?(?:front|back)", r"document[_-]?(?:front|back)"],
        },
        context_required=True,
        weight=35,
    ),
    FormPattern(
        name="government_id_number",
        description="Government ID number entry",
        selectors=[
            "input[name*='passport_number']",
            "input[name*='license_number']",
            "input[name*='id_number']",
            "input[name*='ssn']",
        ],
        attribute_patterns={
            "name": [r"passport[_-]?number", r"(?:drivers?[_-]?)?license[_-]?number", r"national[_-]?id", r"ssn(?![a-z])", r"social[_-]?security"],
            "id": [r"passport[_-]?number", r"(?:drivers?[_-]?)?license[_-]?number", r"national[_-]?id", r"ssn(?![a-z])"],
            "placeholder": [r"passport", r"license\s*number", r"ssn", r"social\s*security", r"id\s*number"],
        },
        context_required=True,
        weight=25,
    ),
    FormPattern(
        name="id_expiry_field",
        description="ID document expiration date",
        selectors=[
            "input[name*='id_expir']",
            "input[name*='document_expir']",
            "input[name*='license_expir']",
        ],
        attribute_patterns={
            "name": [r"(?:id|document|license|passport)[_-]?expir"],
            "id": [r"(?:id|document|license|passport)[_-]?expir"],
            "placeholder": [r"expir.*date", r"valid.*until"],
        },
        context_required=True,
        weight=20,
    ),
]


MODAL_PATTERNS = {
    "classes": [
        r"\bage[_-]?gate\b",
        r"\bage[_-]?verif",
        r"\bage[_-]?check\b",
        r"\bage[_-]?modal\b",
        r"\bage[_-]?popup\b",
        r"\bage[_-]?overlay\b",
        r"\bage[_-]?wall\b",
        r"\bage[_-]?restrict",
        r"\badult[_-]?gate\b",
        r"\badult[_-]?verif",
        r"\bverify[_-]?age\b",
        r"\bconfirm[_-]?age\b",


        r"\bdisclaimer_background\b",
        r"\bdisclaimer_message\b",
        r"\bdisclaimer_text\b",

        r"\bage_disclaimer_window\b",
        r"\bage_verification_title\b",
        r"\bremoveAdLink\b.*\bgtm-event-avmodal\b",

        r"\bage-disclaimer-modal\b",
        r"\bparental-control-message\b",

        r"\bageDisclaimer\b",
        r"\bbuttonOver18\b",
        r"\bageDisclaimerExit\b",
        r"\bjs-closeAgeModal\b",
        r"\bgtm-event-age-verification\b",

        r"\bcustom-modal\b",
        r"\bage-no-check-button\b",

        r"\bage_verification\b",
        r"\bplus-18\b",

        r"\bverify-my-age\b",
        r"\bvma-modal\b",
        r"\bvma-wrapper\b",

        r"\bdisclaimer[_-]?(background|message|enter|modal|popup|window|opened)\b",
        r"\benter[_-]?disclaimer\b",
        r"\bwarning[_-]?modal\b",
        r"\bwarning[_-]?popup\b",
        r"\bcontent[_-]?warning\b",
        r"\badult[_-]?disclaimer\b",
        r"\b18[_-]?disclaimer\b",
        r"\bnsfw[_-]?(gate|modal|warning)\b",

        r"\bage[_-]?disclaimer\b",
        r"\bover18\b",
        r"\bunder18\b",
        r"\bover[_-]?18[_-]?(modal|gate|check|wall)\b",
        r"\badults[_-]?only\b",
        r"\bentry[_-]?(warning|gate|modal|screen)\b",
        r"\bsplash[_-]?(screen|page|modal|overlay)\b",
        r"\binterstitial\b",
        r"\blanding[_-]?(gate|modal|warning|page)\b",

        r"\bfullpage[_-]?(gate|modal|overlay)\b",
        r"\bfull[_-]?screen[_-]?(gate|modal|overlay)\b",
        r"\bblocking[_-]?(overlay|modal|screen)\b",
        r"\bcover[_-]?(screen|page|overlay)\b",
        r"(?<!\w-)block[_-]?(screen|page|overlay|content)\b",
        r"\bgate[_-]?(overlay|screen|modal)\b",
        r"\b(intro|welcome)[_-]?(modal|screen|gate)\b",

        r"\bvideo[_-]?(gate|warning|restricted)\b",
        r"\bplayer[_-]?(age|verif|warning)\b",
        r"\brestricted[_-]?(content|video|modal)\b",

        r"\bvisible.*modal\b",
        r"\bopen.*gate\b",
        r"\bactive.*disclaimer\b",

        r"\bage-gate__",
        r"\bage-gate--",

        r"\bjqverify\b",
        r"\bagegate-popup\b",
        r"\beasy-age-verifier\b",
        r"\bsilverbranch-age",
        r"\bjq-?verify",
        r"\bageWrap\b",
        r"\bageGateActive\b",

        r"\byoti-age",
        r"\bveriff-modal\b",
        r"\bjumio-iframe\b",
        r"\bsumsub-websdk\b",
        r"\bonfido-modal\b",
        r"\bpersona-widget\b",

        r"\bgeo[_-]?block",
        r"\bstate[_-]?block",
        r"\bregion[_-]?restrict",
        r"\blocation[_-]?block",

        r"\bage-verification-modal\b",
        r"\bage-restriction\b",
        r"\bage-consent\b",
        r"\bageChecker\b",
        r"\bage-popup-content\b",
        r"\bage-popup-backdrop\b",
        r"\bmodal-age\b",
        r"\bav-modal-container\b",
        r"\bav-overlay\b",

        r"\bmodal\s+.*age",
        r"\bmodal-dialog-centered.*age",

        r"\bgtm-event-avmodal\b",
        r"\bgtm-event-cookie-banner.*age\b",

        r"\bppc-layer\b",
        r"\bppc-form\b",
        r"\bppc-form-wrapper\b",

        r"\bagree-form\b",
        r"\bage-agreement\b",
        r"\badult-agreement\b",
    ],
    "ids": [
        r"^age[_-]?gate$",
        r"^age[_-]?verif",
        r"^age[_-]?modal$",
        r"^age[_-]?popup$",
        r"^adult[_-]?gate$",
        r"^verify[_-]?age$",
        r"^av[_-]?modal$",
        r"^av[_-]?gate$",


        r"^disclaimer_background$",
        r"^disclaimer$",

        r"^age_disclaimer_window$",
        r"^age_disclaimer$",
        r"^btn_agree$",
        r"^btn_disagree$",

        r"^accessButton$",
        r"^exitButton$",
        r"^ageDisclaimerMainBG$",
        r"^ageDisclaimerWrapper$",

        r"^age-check$",
        r"^register-age-verification$",
        r"^av-verification$",

        r"^ageagree$",

        r"^modalWrap",
        r"^ageDisclaimer",

        r"^disclaimer[_-]?(modal|popup|message|window)$",
        r"^adult[_-]?disclaimer$",
        r"^content[_-]?warning$",
        r"^nsfw[_-]?warning$",

        r"^over18",
        r"^adultWarning$",
        r"^entryPage$",
        r"^splashScreen$",

        r"^ageModal$",
        r"^verifyModal$",
        r"^ageVerificationModal$",
        r"^adult-modal$",

        r"^veriff-root$",
        r"^persona-widget$",
        r"^onfido-mount$",
        r"^embedded-container$",
        r"^yoti-age-verification$",
        r"^vma-container$",

        r"^sb-age-bg$",
        r"^ageGate$",
        r"^age_gate$",
        r"^verify-age-modal$",

    ],
    "data_attributes": [
        r"data-age-gate",
        r"data-age-verif",
        r"data-adult-gate",
        r"data-disclaimer",
        r"data-nsfw",
        r"data-event\s*=\s*['\"]?age[_-]?verif",
        r"data-label\s*=\s*['\"]?(over|under)18",
        r"data-age-check",
        r"data-av-modal",
    ],
    "aria_attributes": [
        r"role\s*=\s*['\"]?dialog",
        r"aria-modal\s*=\s*['\"]?true",
    ],
    "body_classes": [
        r"\bdisclaimer\b",
        r"\bage_verification\b",
        r"\bage-gate-active\b",
        r"\bwith-age-modal\b",
        r"\bhas-age-check\b",
        r"\badult-content\b",
    ],
}

COMPILED_MODAL_PATTERNS = {
    key: [re.compile(p, re.IGNORECASE) for p in patterns]
    for key, patterns in MODAL_PATTERNS.items()
}

AV_BUTTON_PATTERNS = {
    "classes": [
        r"\bgtm-event-age-verif",
        r"\bgtm-event-avmodal\b",

        r"\bage[_-]?verif",
        r"\bover[_-]?18\b",
        r"\bunder[_-]?18\b",
        r"\benter[_-]?site\b",
        r"\bexit[_-]?site\b",
        r"\bconfirm[_-]?age\b",
        r"\bverify[_-]?age\b",
        r"\bage[_-]?confirm\b",
        r"\badult[_-]?enter\b",

        r"\bbuttonOver18\b",
        r"\bageDisclaimerExit\b",
        r"\bjs-closeAgeModal\b",
        r"\bbutton-pink\b.*\bgtm-event\b",
        r"\bbutton-close\b.*\bgtm-event\b",
        r"\bage-no-check-button\b",
        r"\byes-button\b",
        r"\bno-button\b",
        r"\bclose-age-popup\b",

        r"\bverify-btn\b",
        r"\benter-btn\b",
        r"\bexit-btn\b",
        r"\bage-submit\b",
        r"\bage-gate__submit\b",
        r"\bage-gate__button\b",

        r"\bbutton-agree\b",
        r"\bbutton-disagree\b",
        r"\bbtn-agree\b",
        r"\bbtn-disagree\b",
        r"\bagree-btn\b",
        r"\bdisagree-btn\b",
    ],
    "ids": [
        r"^btn_agree$",
        r"^btn_disagree$",
        r"^accessButton$",
        r"^exitButton$",
        r"^ageagree$",
        r"^enterSiteButton$",
        r"^exitSiteButton$",
        r"^verifyAgeBtn$",
        r"^confirmAgeBtn$",
    ],
    "data_attributes": [
        r"data-event\s*=\s*['\"]?age[_-]?verif",
        r"data-label\s*=\s*['\"]?(over|under)[_-]?18",
        r"data-action\s*=\s*['\"]?(enter|exit|verify|confirm)",
        r"data-age",
        r"data-av-action",
        r"data-age-check",
    ],
}

COMPILED_AV_BUTTON_PATTERNS = {
    key: [re.compile(p, re.IGNORECASE) for p in patterns]
    for key, patterns in AV_BUTTON_PATTERNS.items()
}

COMPILED_BODY_CLASS_PATTERNS = [
    re.compile(p, re.IGNORECASE) for p in MODAL_PATTERNS.get("body_classes", [])
]


def detect_form_elements(soup: BeautifulSoup) -> List[Dict]:
    """Detect age-related form elements in the page."""
    detected = []
    seen_patterns: Set[str] = set()

    for pattern in FORM_PATTERNS:
        matches = []

        for selector in pattern.selectors:
            try:
                elements = soup.select(selector)
                for elem in elements:
                    if _validate_element(elem, pattern):
                        matches.append(_element_to_dict(elem))
            except Exception:
                continue

        for tag_name in ["input", "select", "button"]:
            for elem in soup.find_all(tag_name):
                if _matches_strict_patterns(elem, pattern):
                    if _validate_element(elem, pattern):
                        elem_dict = _element_to_dict(elem)
                        if elem_dict not in matches:
                            matches.append(elem_dict)

        if matches and pattern.name not in seen_patterns:
            detected.append({
                "pattern": pattern.name,
                "description": pattern.description,
                "weight": pattern.weight,
                "elements": matches[:3],
            })
            seen_patterns.add(pattern.name)

    detected = _validate_dob_selects(soup, detected)

    return detected


def _validate_element(elem: Tag, pattern: FormPattern) -> bool:
    """Return True if the element is a real AV field, not a generic form input."""
    if pattern.context_required:
        if not _has_age_context(elem) and not _has_age_text_nearby(elem):
            return False

    if pattern.name == "age_checkbox":
        if not _has_age_text_nearby(elem):
            return False

    if pattern.name == "id_document_upload":
        nearby = _get_nearby_text(elem)
        id_terms = [r"\bid\b", r"identity", r"passport", r"license", r"document"]
        if not any(re.search(t, nearby, re.IGNORECASE) for t in id_terms):
            return False

    return True


def _matches_strict_patterns(elem: Tag, pattern: FormPattern) -> bool:
    """Return True if any of the element's attributes match the pattern."""
    match_count = 0

    for attr, attr_patterns in pattern.attribute_patterns.items():
        value = elem.get(attr, "")
        if isinstance(value, list):
            value = " ".join(value)
        if not value:
            continue

        for pat in attr_patterns:
            if re.search(pat, str(value), re.IGNORECASE):
                match_count += 1
                break

    return match_count >= 1


def _validate_dob_selects(soup: BeautifulSoup, detected: List[Dict]) -> List[Dict]:
    """Drop the DOB select group unless day, month, and year selects all exist."""
    has_day = False
    has_month = False
    has_year = False

    for select in soup.find_all("select"):
        name = (select.get("name") or select.get("id") or "").lower()

        if re.search(r"birth[_-]?day|dob[_-]?day", name):
            has_day = True
        if re.search(r"birth[_-]?month|dob[_-]?month", name):
            has_month = True
        if re.search(r"birth[_-]?year|dob[_-]?year", name):
            has_year = True

    if not (has_day and has_month and has_year):
        detected = [d for d in detected if d["pattern"] != "dob_select_group"]

    return detected


def _element_to_dict(elem: Tag) -> Dict:
    """Return the element's tag, id, name, type, and class as a dict."""
    return {
        "tag": elem.name,
        "id": elem.get("id"),
        "name": elem.get("name"),
        "type": elem.get("type"),
        "class": " ".join(elem.get("class", [])),
    }


def detect_modal_overlay(soup: BeautifulSoup) -> Dict:
    """Detect age verification modals, overlays, splash screens, and AV buttons."""
    result = {
        "detected": False,
        "elements": [],
        "av_buttons_found": False,
        "is_full_page_gate": False,
        "body_class_detected": False,
    }

    body = soup.find("body")
    if body:
        body_class = " ".join(body.get("class", []))
        for pattern in COMPILED_BODY_CLASS_PATTERNS:
            if pattern.search(body_class):
                result["body_class_detected"] = True
                result["detected"] = True
                result["elements"].append({
                    "tag": "body",
                    "id": body.get("id", ""),
                    "class": body_class[:100],
                    "match_type": "body_class",
                })
                break

    av_buttons = _detect_av_buttons(soup)
    if av_buttons:
        result["av_buttons_found"] = True
        result["detected"] = True
        result["elements"].extend(av_buttons[:3])

    for elem in soup.find_all(["div", "section", "aside", "dialog", "main", "article"]):
        elem_class = " ".join(elem.get("class", []))
        elem_id = elem.get("id", "")

        matched = False
        match_type = None
        is_aria_dialog = False

        for pattern in COMPILED_MODAL_PATTERNS["classes"]:
            if pattern.search(elem_class):
                matched = True
                match_type = "class"
                break

        if not matched:
            for pattern in COMPILED_MODAL_PATTERNS["ids"]:
                if pattern.search(elem_id):
                    matched = True
                    match_type = "id"
                    break

        if not matched:
            for attr in elem.attrs:
                if attr.startswith("data-"):
                    attr_value = f"{attr}={elem.attrs[attr]}"
                    for pattern in COMPILED_MODAL_PATTERNS["data_attributes"]:
                        if pattern.search(attr_value):
                            matched = True
                            match_type = "data"
                            break

        if not matched:
            role = elem.get("role", "")
            aria_modal = elem.get("aria-modal", "")
            if role == "dialog" or aria_modal == "true":
                is_aria_dialog = True
                match_type = "aria"

        if matched or is_aria_dialog:
            modal_text = elem.get_text(separator=" ", strip=True).lower()
            age_indicators = [
                r"\b(?:18|21|19|20)\s*(?:\+|years?)",
                r"\bverify\s+(?:your\s+)?age\b",
                r"\bconfirm\s+(?:your\s+)?age\b",
                r"\blegal\s+age\b",
                r"\bdate\s+of\s+birth\b",
                r"\bare\s+you\s+(?:over|at\s+least)",
                r"\badult\s+(?:website|content|site)",
                r"\bi\s+am\s+(?:18|21|over)",
                r"\bage[_-]?restricted",
                r"\bexplicit\s+content",
                r"\bmature\s+(?:content|audience)",
                r"\bminors?\s+(?:not\s+)?(?:allowed|permitted)",
            ]

            has_age_text = any(re.search(p, modal_text) for p in age_indicators)

            if has_age_text or (result["av_buttons_found"] and is_aria_dialog):
                result["detected"] = True
                result["elements"].append({
                    "tag": elem.name,
                    "id": elem_id,
                    "class": elem_class[:100] if len(elem_class) > 100 else elem_class,
                    "match_type": match_type,
                })

                if _is_full_page_element(elem, elem_class):
                    result["is_full_page_gate"] = True

                if len(result["elements"]) >= 3:
                    break

    return result


def _detect_av_buttons(soup: BeautifulSoup) -> List[Dict]:
    """Detect age-verification buttons and links (enter/exit, over-18, verify age)."""
    av_buttons = []

    for elem in soup.find_all(["button", "a", "input"]):
        elem_class = " ".join(elem.get("class", []))
        elem_id = elem.get("id", "")
        matched = False
        match_type = None

        for pattern in COMPILED_AV_BUTTON_PATTERNS["classes"]:
            if pattern.search(elem_class):
                matched = True
                match_type = "class"
                break

        if not matched and "ids" in COMPILED_AV_BUTTON_PATTERNS:
            for pattern in COMPILED_AV_BUTTON_PATTERNS["ids"]:
                if pattern.search(elem_id):
                    matched = True
                    match_type = "id"
                    break

        if not matched:
            for attr, value in elem.attrs.items():
                if attr.startswith("data-"):
                    attr_str = f"{attr}={value}"
                    for pattern in COMPILED_AV_BUTTON_PATTERNS["data_attributes"]:
                        if pattern.search(attr_str):
                            matched = True
                            match_type = "data"
                            break
                if matched:
                    break

        if matched:
            btn_text = elem.get_text(strip=True).lower()
            age_btn_patterns = [
                r"\b(?:18|21|19|20)\s*(?:\+|or\s*older|years)",
                r"\bi\s*am\s*(?:18|21|over|an?\s*adult)",
                r"\benter\s*(?:site|here|adult|now)?\s*$",
                r"\bexit\s*(?:site|here|now)?\s*$",
                r"\bverify\s*(?:age|my\s*age|identity)",
                r"\bconfirm\s*(?:age|my\s*age)",
                r"\badult\s*(?:content|site|enter)",
                r"\bunder\s*(?:18|21)",
                r"\bover\s*(?:18|21)",
                r"\bnot\s*(?:18|21|of\s*legal\s*age)",
                r"^enter$",
                r"^exit$",
                r"^agree$",
                r"^disagree$",
            ]
            if any(re.search(p, btn_text) for p in age_btn_patterns) or match_type in ("data", "id"):
                av_buttons.append({
                    "tag": elem.name,
                    "id": elem_id[:30] if len(elem_id) > 30 else elem_id,
                    "class": elem_class[:50] if len(elem_class) > 50 else elem_class,
                    "text": btn_text[:50] if len(btn_text) > 50 else btn_text,
                    "match_type": f"button_{match_type}",
                })

    return av_buttons


def _is_full_page_element(elem: Tag, elem_class: str) -> bool:
    """Return True if the element looks like a full-page overlay or gate."""
    full_page_indicators = [
        r"\bfull[_-]?page\b",
        r"\bfull[_-]?screen\b",
        r"\boverlay\b",
        r"\bsplash\b",
        r"\binterstitial\b",
        r"\bblocking\b",
        r"\bfadeIn\b",
        r"\bvisible\b.*\bmodal\b",
    ]

    for pattern in full_page_indicators:
        if re.search(pattern, elem_class, re.IGNORECASE):
            return True

    elem_id = elem.get("id", "")
    if re.search(r"(wrap|wrapper|container).*modal", elem_id, re.IGNORECASE):
        return True

    return False


def calculate_form_score(detected_forms: List[Dict], modal_result: Dict) -> int:
    """Score form and modal detection on a 0-100 confidence scale."""
    if not detected_forms and not modal_result["detected"]:
        return 0

    score = 0

    strong_patterns = {
        "id_document_upload", "selfie_capture", "id_front_back_upload",
        "liveness_check", "government_id_number"
    }
    medium_patterns = {
        "dob_input", "dob_select_group", "age_checkbox", "id_expiry_field"
    }

    for form in detected_forms:
        pattern_name = form["pattern"]
        if pattern_name in strong_patterns:
            score += form["weight"]
        elif pattern_name in medium_patterns:
            score += form["weight"] // 2

    if modal_result["detected"]:
        base_modal_score = 30

        if modal_result.get("av_buttons_found"):
            base_modal_score += 25

        if modal_result.get("is_full_page_gate"):
            base_modal_score += 15

        score += base_modal_score

    strong_count = sum(1 for f in detected_forms if f["pattern"] in strong_patterns)
    if strong_count >= 2:
        score += 20

    return min(score, 100)
