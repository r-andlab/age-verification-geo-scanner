"""Deep scanning for detecting age verification at checkout/registration flows."""

import logging
import re
from dataclasses import dataclass
from typing import List, Dict, Optional, Set
from urllib.parse import urljoin

from playwright.async_api import Page, BrowserContext, TimeoutError as PlaywrightTimeout

logger = logging.getLogger(__name__)

MAX_ADDITIONAL_HTML_SIZE = 500000


@dataclass
class DeepScanResult:
    pages_crawled: List[str]
    interactions_performed: List[str]
    av_triggered: bool
    av_trigger_method: Optional[str]
    av_page_url: Optional[str]
    additional_html: str
    additional_scripts: List[str]
    additional_cookies: List[str]
    errors: List[str]

    def to_dict(self) -> Dict:
        return {
            "pages_crawled": self.pages_crawled,
            "interactions_performed": self.interactions_performed,
            "av_triggered": self.av_triggered,
            "av_trigger_method": self.av_trigger_method,
            "av_page_url": self.av_page_url,
            "errors": self.errors,
        }


CHECKOUT_PATHS = [
    "/checkout",
    "/cart",
    "/basket",
    "/bag",
    "/order",
]

REGISTRATION_PATHS = [
    "/register",
    "/signup",
    "/sign-up",
    "/create-account",
    "/account/register",
    "/account/create",
    "/join",
    "/touroku",
    "/nyuukai",
]

PRODUCT_PATHS = [
    "/products",
    "/shop",
    "/store",
    "/menu",
    "/wines",
    "/spirits",
    "/beer",
]

ADD_TO_CART_SELECTORS = [
    'button:has-text("Add to Cart")',
    'button:has-text("Add to Bag")',
    'button:has-text("Add to Basket")',
    'button:has-text("Buy Now")',
    'button:has-text("Add")',
    '[data-action="add-to-cart"]',
    '[class*="add-to-cart"]',
    '[id*="add-to-cart"]',
    'input[value*="Add to Cart"]',
    'a:has-text("Add to Cart")',
]

CHECKOUT_SELECTORS = [
    'button:has-text("Checkout")',
    'button:has-text("Proceed to Checkout")',
    'button:has-text("Go to Checkout")',
    'a:has-text("Checkout")',
    'a:has-text("Proceed to Checkout")',
    '[class*="checkout-button"]',
    '[data-action="checkout"]',
    '[href*="/checkout"]',
]

SIGNUP_SELECTORS = [
    'a:has-text("Sign Up")',
    'a:has-text("Register")',
    'a:has-text("Create Account")',
    'a:has-text("Join")',
    'button:has-text("Sign Up")',
    'button:has-text("Register")',
    'button:has-text("Create Account")',
    '[href*="/register"]',
    '[href*="/signup"]',
    '[href*="/sign-up"]',
    '[href*="/create-account"]',
    '[data-action="signup"]',
    '[data-action="register"]',
]

AV_INDICATORS = [
    '[class*="age-gate"]',
    '[class*="agegate"]',
    '[class*="age-verify"]',
    '[class*="age-verification"]',
    '[id*="age-gate"]',
    '[id*="agegate"]',
    '[id*="age-verify"]',
    'input[name*="birth"]',
    'input[name*="dob"]',
    'input[name*="age"]',
    'select[name*="birth"]',
    'select[name*="year"]',
    ':has-text("verify your age")',
    ':has-text("confirm your age")',
    ':has-text("date of birth")',
    ':has-text("are you 21")',
    ':has-text("are you 18")',
    ':has-text("legal age")',
    'input[placeholder*="生年月日"]',
    'input[placeholder*="出生日期"]',
    ':has-text("年齢確認")',
    ':has-text("年龄验证")',
]


class DeepScanner:
    """Scans checkout/registration flows for hidden age verification."""

    def __init__(self, timeout: int = 10000):
        self.timeout = timeout

    async def scan(
        self,
        page: Page,
        context: BrowserContext,
        base_url: str,
    ) -> DeepScanResult:
        pages_crawled = []
        interactions_performed = []
        additional_html = ""
        additional_scripts: Set[str] = set()
        additional_cookies: Set[str] = set()
        errors = []
        av_triggered = False
        av_trigger_method = None
        av_page_url = None

        def track_script(request):
            if request.resource_type == "script":
                additional_scripts.add(request.url)

        page.on("request", track_script)

        try:
            logger.debug(f"Starting deep scan of {base_url}")

            for path in REGISTRATION_PATHS:
                try:
                    result = await self._check_page(page, base_url, path)
                    if result:
                        pages_crawled.append(result["url"])
                        if len(additional_html) < MAX_ADDITIONAL_HTML_SIZE:
                            additional_html += result["html"][:MAX_ADDITIONAL_HTML_SIZE - len(additional_html)]
                        if result.get("av_found"):
                            av_triggered = True
                            av_trigger_method = "registration_page"
                            av_page_url = result["url"]
                            break
                except Exception as e:
                    errors.append(f"Error checking {path}: {str(e)[:100]}")

            if not av_triggered:
                try:
                    result = await self._try_signup_flow(page, base_url)
                    if result:
                        interactions_performed.append("signup_click")
                        if len(additional_html) < MAX_ADDITIONAL_HTML_SIZE:
                            html_chunk = result.get("html", "")
                            additional_html += html_chunk[:MAX_ADDITIONAL_HTML_SIZE - len(additional_html)]
                        if result.get("av_found"):
                            av_triggered = True
                            av_trigger_method = "signup_button"
                            av_page_url = result.get("url")
                except Exception as e:
                    errors.append(f"Signup flow error: {str(e)[:100]}")

            if not av_triggered:
                try:
                    result = await self._try_add_to_cart_flow(page, context, base_url)
                    if result:
                        interactions_performed.extend(result.get("interactions", []))
                        if len(additional_html) < MAX_ADDITIONAL_HTML_SIZE:
                            html_chunk = result.get("html", "")
                            additional_html += html_chunk[:MAX_ADDITIONAL_HTML_SIZE - len(additional_html)]
                        if result.get("av_found"):
                            av_triggered = True
                            av_trigger_method = result.get("trigger", "add_to_cart")
                            av_page_url = result.get("url")
                except Exception as e:
                    errors.append(f"Add to cart flow error: {str(e)[:100]}")

            if not av_triggered:
                for path in CHECKOUT_PATHS:
                    try:
                        result = await self._check_page(page, base_url, path)
                        if result:
                            pages_crawled.append(result["url"])
                            if len(additional_html) < MAX_ADDITIONAL_HTML_SIZE:
                                additional_html += result["html"][:MAX_ADDITIONAL_HTML_SIZE - len(additional_html)]
                            if result.get("av_found"):
                                av_triggered = True
                                av_trigger_method = "checkout_page"
                                av_page_url = result["url"]
                                break
                    except Exception as e:
                        errors.append(f"Error checking {path}: {str(e)[:100]}")

            cookies = await context.cookies()
            additional_cookies = {c["name"] for c in cookies}

        except Exception as e:
            errors.append(f"Deep scan error: {str(e)[:100]}")

        return DeepScanResult(
            pages_crawled=pages_crawled,
            interactions_performed=interactions_performed,
            av_triggered=av_triggered,
            av_trigger_method=av_trigger_method,
            av_page_url=av_page_url,
            additional_html=additional_html,
            additional_scripts=list(additional_scripts),
            additional_cookies=list(additional_cookies),
            errors=errors,
        )

    async def _check_page(
        self,
        page: Page,
        base_url: str,
        path: str,
    ) -> Optional[Dict]:
        """Check a specific page for age verification."""
        url = urljoin(base_url, path)

        try:
            response = await page.goto(url, timeout=self.timeout, wait_until="domcontentloaded")

            if not response or response.status >= 400:
                return None

            await page.wait_for_timeout(2000)

            av_found = await self._check_for_av(page)

            html = await page.content()

            return {
                "url": url,
                "html": html,
                "av_found": av_found,
            }

        except PlaywrightTimeout:
            return None
        except Exception as e:
            logger.debug(f"Error checking {url}: {e}")
            return None

    async def _try_signup_flow(self, page: Page, base_url: str) -> Optional[Dict]:
        """Try to click signup button and check for age verification."""
        try:
            await page.goto(base_url, timeout=self.timeout, wait_until="domcontentloaded")
            await page.wait_for_timeout(1000)
        except Exception:
            return None

        for selector in SIGNUP_SELECTORS:
            try:
                element = await page.wait_for_selector(selector, timeout=2000, state="visible")
                if element:
                    await element.click()
                    await page.wait_for_timeout(2000)

                    av_found = await self._check_for_av(page)

                    html = await page.content()

                    return {
                        "html": html,
                        "av_found": av_found,
                        "url": page.url,
                    }
            except Exception:
                continue

        return None

    async def _try_add_to_cart_flow(
        self,
        page: Page,
        context: BrowserContext,
        base_url: str,
    ) -> Optional[Dict]:
        """Try to add item to cart and proceed to checkout."""
        interactions = []
        combined_html = ""

        try:
            await page.goto(base_url, timeout=self.timeout, wait_until="domcontentloaded")
            await page.wait_for_timeout(1000)
        except Exception:
            return None

        product_link = None
        for path in PRODUCT_PATHS:
            try:
                product_link = await page.wait_for_selector(
                    f'a[href*="{path}"]',
                    timeout=2000,
                    state="visible"
                )
                if product_link:
                    break
            except Exception:
                continue

        if product_link:
            try:
                await product_link.click()
                await page.wait_for_timeout(2000)
                interactions.append("product_page")
            except Exception:
                pass

        for selector in ADD_TO_CART_SELECTORS:
            try:
                add_btn = await page.wait_for_selector(selector, timeout=2000, state="visible")
                if add_btn:
                    await add_btn.click()
                    await page.wait_for_timeout(2000)
                    interactions.append("add_to_cart")

                    av_found = await self._check_for_av(page)
                    if av_found:
                        return {
                            "html": await page.content(),
                            "av_found": True,
                            "trigger": "add_to_cart",
                            "url": page.url,
                            "interactions": interactions,
                        }
                    break
            except Exception:
                continue

        for selector in CHECKOUT_SELECTORS:
            try:
                checkout_btn = await page.wait_for_selector(selector, timeout=2000, state="visible")
                if checkout_btn:
                    await checkout_btn.click()
                    await page.wait_for_timeout(3000)
                    interactions.append("checkout")

                    av_found = await self._check_for_av(page)
                    combined_html = await page.content()

                    return {
                        "html": combined_html,
                        "av_found": av_found,
                        "trigger": "checkout_button",
                        "url": page.url,
                        "interactions": interactions,
                    }
            except Exception:
                continue

        return {
            "html": combined_html,
            "av_found": False,
            "interactions": interactions,
        } if interactions else None

    async def _check_for_av(self, page: Page) -> bool:
        """Check if age verification is present on the current page."""
        for selector in AV_INDICATORS:
            try:
                element = await page.wait_for_selector(selector, timeout=500, state="visible")
                if element:
                    return True
            except Exception:
                continue

        try:
            content = await page.content()
            content_lower = content.lower()

            av_patterns = [
                r"verify\s*(your\s*)?age",
                r"confirm\s*(your\s*)?age",
                r"date\s*of\s*birth",
                r"are\s*you\s*(at\s*least\s*)?(18|21)",
                r"must\s*be\s*(18|21)",
                r"age\s*verification\s*required",
                r"legal\s*(drinking\s*)?age",
            ]

            for pattern in av_patterns:
                if re.search(pattern, content_lower):
                    modal_check = await page.query_selector('[class*="modal"]:visible, [class*="popup"]:visible, [class*="overlay"]:visible')
                    form_check = await page.query_selector('form:has(input[name*="birth"]), form:has(select[name*="year"])')

                    if modal_check or form_check:
                        return True

        except Exception:
            pass

        return False


async def perform_deep_scan(
    page: Page,
    context: BrowserContext,
    base_url: str,
    timeout: int = 10000,
) -> DeepScanResult:
    scanner = DeepScanner(timeout=timeout)
    return await scanner.scan(page, context, base_url)
