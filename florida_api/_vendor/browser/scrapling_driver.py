"""
browser/scrapling_driver.py
============================
A Playwright-backed browser session that presents a Selenium-compatible
interface to Florida county helpers. Uses Patchright (the stealth fork of
Playwright) which is bundled with scrapling[fetchers].

Design goals
------------
* Persistent session — keep the same browser page open across sequential
  navigation steps (navigate_to_url → navigate_to_search → search_case_number
  → navigate_to_files → trigger_download …).
* Selenium-compatible surface — county helpers call find_element(), click(),
  send_keys(), execute_script(), current_url, etc. on `driver`. Those map to
  Playwright equivalents here so the helper code needs zero changes.
* step_runner verifiers call element_exists_id/xpath(driver, …) which in turn
  call driver.find_element(). Those work via the same mapping.
* Download support — exposes a `files_dir` attribute and handles CDP-based
  download-directory setting, mirroring what set_download_dir() does for
  SeleniumBase drivers.

Usage
-----
    from browser.scrapling_driver import ScraplingDriver

    with ScraplingDriver(headless=False) as driver:
        driver.get("https://example.com")
        el = driver.find_element("id", "myInput")
        el.send_keys("hello")
        el.submit()
        driver.execute_script("window.scrollBy(0,300)")
        print(driver.current_url)

Or use the context-manager-free API:

    driver = ScraplingDriver(headless=False)
    driver.start()
    …
    driver.quit()
"""

from __future__ import annotations

import json
import os
import random
import tempfile
import time
import traceback
from typing import Any, List, Optional

# ---------------------------------------------------------------------------
# Lazy Patchright import (so this module doesn't blow up when imported on a
# machine that hasn't run `python -m patchright install chromium` yet).
# ---------------------------------------------------------------------------
_patchright_available: Optional[bool] = None


def _ensure_patchright() -> None:
    global _patchright_available
    if _patchright_available is None:
        try:
            from patchright.sync_api import sync_playwright  # noqa: F401
            _patchright_available = True
        except ImportError:
            _patchright_available = False
    if not _patchright_available:
        raise ImportError(
            "patchright is not installed. Run: pip install 'scrapling[fetchers]' "
            "and then: python -m patchright install chromium"
        )


# ---------------------------------------------------------------------------
# ScraplingElement — thin wrapper around a Playwright Locator / ElementHandle
# ---------------------------------------------------------------------------

class ScraplingElement:
    """
    Mimics the subset of selenium.webdriver.remote.webelement.WebElement that
    Florida county helpers actually use.
    """

    def __init__(self, locator, page, driver=None):
        """
        locator : Playwright Locator (preferred) or ElementHandle
        page    : the live Playwright Page (needed for execute_script fallbacks)
        driver  : parent ScraplingDriver instance (for Selenium WebElement._parent compatibility)
        """
        self._locator = locator
        self._page = page
        self._parent = driver
        self._driver = driver

    @property
    def parent(self):
        """Return parent WebDriver instance (Selenium WebElement.parent compatibility)."""
        return self._parent

    # ── Basic interactions ────────────────────────────────────────────────

    def click(self):
        try:
            tag = self.tag_name
            if tag == "option":
                self._locator.evaluate("""el => {
                    const select = el.closest('select');
                    if (select) {
                        if (!select.multiple) {
                            Array.from(select.options).forEach(o => o.selected = false);
                            el.selected = true;
                        } else {
                            el.selected = !el.selected;
                        }
                        select.dispatchEvent(new Event('input', { bubbles: true }));
                        select.dispatchEvent(new Event('change', { bubbles: true }));
                    } else {
                        el.click();
                    }
                }""")
                return
        except Exception:
            pass

        # Human-like mouse trajectory & natural click
        try:
            self._locator.scroll_into_view_if_needed(timeout=5_000)
            box = self._locator.bounding_box()
            if box and box["width"] > 0 and box["height"] > 0 and self._page:
                # Pick a natural target point (within inner 25%-75% of element, avoiding dead-center)
                target_x = box["x"] + box["width"] * random.uniform(0.25, 0.75)
                target_y = box["y"] + box["height"] * random.uniform(0.25, 0.75)

                # Move cursor along trajectory emitting realistic mousemove events
                self._page.mouse.move(target_x, target_y, steps=random.randint(12, 22))

                # Human hover hesitation before pressing down
                time.sleep(random.uniform(0.05, 0.12))

                # Realistic click hold duration (mousedown -> pause -> mouseup)
                self._page.mouse.down()
                time.sleep(random.uniform(0.05, 0.11))
                self._page.mouse.up()

                # Post-click settling pause
                time.sleep(random.uniform(0.04, 0.10))
                return
        except Exception:
            pass

        # Fallback: Playwright native click
        try:
            self._locator.click(timeout=10_000)
        except Exception:
            # JS-click fallback
            try:
                self._locator.evaluate("el => el.click()")
            except Exception:
                pass

    def hover(self):
        """Simulate realistic cursor movement to hover over this element."""
        try:
            self._locator.scroll_into_view_if_needed(timeout=5_000)
            box = self._locator.bounding_box()
            if box and self._page:
                target_x = box["x"] + box["width"] * random.uniform(0.3, 0.7)
                target_y = box["y"] + box["height"] * random.uniform(0.3, 0.7)
                self._page.mouse.move(target_x, target_y, steps=random.randint(10, 20))
                time.sleep(random.uniform(0.06, 0.14))
                return
        except Exception:
            pass
        try:
            self._locator.hover(timeout=5_000)
        except Exception:
            pass

    def send_keys(self, text: str):
        # Map Selenium special keys
        backspace = "\ue003"  # Keys.BACK_SPACE unicode
        enter = "\ue007"      # Keys.ENTER unicode
        tab = "\ue004"        # Keys.TAB unicode
        escape = "\ue00c"     # Keys.ESCAPE unicode

        if text in (backspace, "\b"):
            self._locator.press("Backspace")
        elif text in (enter, "\r", "\n"):
            self._locator.press("Enter")
        elif text in (tab, "\t"):
            self._locator.press("Tab")
        elif text == escape:
            self._locator.press("Escape")
        else:
            # Human-variable typing cadence
            try:
                self._locator.focus()
                # Brief cognitive pause before typing begins
                time.sleep(random.uniform(0.08, 0.20))

                for char in text:
                    self._locator.press(char)
                    # Natural variable speed: ~50ms to 130ms per keystroke
                    delay = random.uniform(0.05, 0.13)
                    if char in " .-_/@":
                        # Human pauses slightly longer at word boundaries / symbols
                        delay += random.uniform(0.06, 0.14)
                    elif char.isupper():
                        # Shift key micro-delay
                        delay += random.uniform(0.03, 0.08)
                    time.sleep(delay)
            except Exception:
                # Fallback to Playwright type with random jitter
                self._locator.type(text, delay=random.randint(40, 80))

    def clear(self):
        try:
            self._locator.fill("")
        except Exception:
            try:
                self._locator.triple_click()
                time.sleep(random.uniform(0.04, 0.08))
                self._locator.press("Backspace")
            except Exception:
                pass

    def submit(self):
        time.sleep(random.uniform(0.05, 0.12))
        self._locator.press("Enter")

    # ── Attribute / property access ───────────────────────────────────────

    def get_attribute(self, name: str) -> Optional[str]:
        try:
            if name == "value":
                prop_val = self._locator.evaluate(
                    "el => ('value' in el && el.value !== undefined && el.value !== null) ? String(el.value) : el.getAttribute('value')"
                )
                if prop_val is not None:
                    return prop_val
            val = self._locator.get_attribute(name)
            if val is not None:
                return val
            return self._locator.evaluate(f"el => el.getAttribute('{name}')")
        except Exception:
            return None

    def get_dom_attribute(self, name: str) -> Optional[str]:
        """Return the value of an attribute declared on the element (Selenium 4 compatibility).

        Required by selenium.webdriver.support.ui.Select to detect 'multiple'
        attribute without throwing AttributeError.
        """
        try:
            return self._locator.evaluate(
                """(el, attr) => {
                    if (!el.hasAttribute(attr)) return null;
                    const val = el.getAttribute(attr);
                    return (val === '' && typeof el[attr] === 'boolean' && el[attr]) ? 'true' : val;
                }""",
                name,
            )
        except Exception:
            return None

    def get_property(self, name: str):
        """Return a DOM property value (e.g. 'value', 'checked')."""
        try:
            return self._locator.evaluate(f"el => el['{name}']")
        except Exception:
            return None

    def value_of_css_property(self, property_name: str) -> str:
        """Return the computed CSS property value (Selenium compatibility).

        Used by Select._has_css_property_and_visible to check visibility/display.
        """
        try:
            return self._locator.evaluate(
                "(el, prop) => window.getComputedStyle(el).getPropertyValue(prop) || ''",
                property_name,
            ) or ""
        except Exception:
            return ""

    @property
    def tag_name(self) -> str:
        """Return the element's HTML tag name in lower-case (e.g. 'select', 'input').

        Required by selenium.webdriver.support.ui.Select and other Selenium
        helpers that check ``webelement.tag_name`` before proceeding.
        """
        try:
            return self._locator.evaluate("el => el.tagName.toLowerCase()")
        except Exception:
            return ""

    @property
    def text(self) -> str:
        try:
            t = self._locator.inner_text(timeout=2_000)
            if t:
                return t
        except Exception:
            pass
        try:
            return (self._locator.text_content(timeout=2_000) or "").strip()
        except Exception:
            return ""

    @property
    def value(self) -> str:
        """Return the element's current value (input / select / textarea)."""
        try:
            return self._locator.input_value()
        except Exception:
            return ""

    @property
    def accessible_name(self) -> str:
        return self.get_attribute("aria-label") or ""

    @property
    def aria_role(self) -> str:
        return self.get_attribute("role") or ""

    @property
    def id(self) -> str:
        return self.get_attribute("id") or ""

    @property
    def location(self) -> dict:
        """Return element bounding-box top-left as {'x': …, 'y': …}."""
        try:
            bb = self._locator.bounding_box()
            if bb:
                return {"x": bb["x"], "y": bb["y"]}
        except Exception:
            pass
        return {"x": 0, "y": 0}

    @property
    def location_once_scrolled_into_view(self) -> dict:
        self.scroll_into_view()
        return self.location

    @property
    def size(self) -> dict:
        """Return element dimensions as {'width': …, 'height': …}."""
        try:
            bb = self._locator.bounding_box()
            if bb:
                return {"width": bb["width"], "height": bb["height"]}
        except Exception:
            pass
        return {"width": 0, "height": 0}

    @property
    def rect(self) -> dict:
        """Return element bounding rect (x, y, width, height)."""
        try:
            bb = self._locator.bounding_box()
            if bb:
                return bb
        except Exception:
            pass
        return {"x": 0, "y": 0, "width": 0, "height": 0}

    @property
    def parent(self):
        """Return parent WebDriver instance (Selenium WebElement.parent compatibility)."""
        return self._parent or self._page

    @property
    def session_id(self) -> str:
        return "scrapling"

    @property
    def shadow_root(self):
        return None

    def screenshot(self, filename: Optional[str] = None) -> bytes:
        try:
            return self._locator.screenshot(path=filename)
        except Exception:
            return b""

    @property
    def screenshot_as_png(self) -> bytes:
        try:
            return self._locator.screenshot()
        except Exception:
            return b""

    @property
    def screenshot_as_base64(self) -> str:
        import base64
        return base64.b64encode(self.screenshot_as_png).decode("ascii")

    def is_displayed(self) -> bool:
        try:
            return self._locator.is_visible()
        except Exception:
            return False

    def is_enabled(self) -> bool:
        try:
            return self._locator.is_enabled()
        except Exception:
            return False

    def is_selected(self) -> bool:
        """Return True if checkbox/radio is checked, or select option is selected."""
        try:
            return bool(self._locator.evaluate("el => Boolean(el.selected || el.checked)"))
        except Exception:
            return False

    # ── Child element finding ─────────────────────────────────────────────

    def find_element(self, by: str, value: str) -> "ScraplingElement":
        from selenium.common.exceptions import NoSuchElementException
        loc = self._locator.locator(_translate_selector(by, value))
        try:
            loc.first.wait_for(state="attached", timeout=5_000)
        except Exception:
            raise NoSuchElementException(f"No child element for ({by!r}, {value!r})")
        return _make_element(loc.first, self._page, driver=self._parent)

    def find_elements(self, by: str, value: str) -> List["ScraplingElement"]:
        loc = self._locator.locator(_translate_selector(by, value))
        try:
            count = loc.count()
        except Exception:
            return []
        return [ScraplingElement(loc.nth(i), self._page, driver=self._parent) for i in range(count)]

    # ── scrollIntoView (commonly called via execute_script) ───────────────

    def scroll_into_view(self):
        try:
            self._locator.scroll_into_view_if_needed()
        except Exception:
            pass

    # ── expose underlying locator for ScraplingDriver.execute_script ──────

    @property
    def _pw_locator(self):
        return self._locator


def _make_element(locator, page, driver=None) -> "ScraplingElement":
    return ScraplingElement(locator, page, driver=driver)


# ---------------------------------------------------------------------------
# Selector translation  (Selenium By → Playwright CSS/XPath selector strings)
# ---------------------------------------------------------------------------

def _translate_selector(by: str, value: str) -> str:
    """
    Convert a Selenium (by, value) pair into a Playwright selector string.
    Playwright accepts CSS, XPath (xpath=…), id shortcuts, text, etc.
    """
    by_lower = by.lower()
    if by_lower in ("id", "By.ID".lower()):
        return f"#{value}"
    if by_lower in ("xpath", "By.XPATH".lower()):
        if value.startswith("xpath="):
            return value
        return f"xpath={value}"
    if by_lower in ("css selector", "By.CSS_SELECTOR".lower(), "css"):
        return value
    if by_lower in ("class name", "By.CLASS_NAME".lower(), "class"):
        return f".{value}"
    if by_lower in ("tag name", "By.TAG_NAME".lower(), "tag"):
        return value
    if by_lower in ("name", "By.NAME".lower()):
        return f"[name='{value}']"
    if by_lower in ("link text", "By.LINK_TEXT".lower()):
        return f"text={value}"
    if by_lower in ("partial link text", "By.PARTIAL_LINK_TEXT".lower()):
        return f"text={value}"
    # Fallback: try it as CSS
    return value


# ---------------------------------------------------------------------------
# ScraplingDriver — the main session object
# ---------------------------------------------------------------------------

class ScraplingDriver:
    """
    A persistent, stealth browser session backed by Patchright (Playwright).

    Provides a Selenium-compatible surface so existing Florida county helpers
    can call driver.get(), driver.find_element(), driver.execute_script(), etc.
    without modification.

    Attributes
    ----------
    files_dir : str
        Download destination directory (mirrors driver.files_dir in Selenium path).
    state     : str
        Arbitrary state string used by county processors ("downloading", etc.).
    headless  : bool
        Whether the browser runs headlessly.
    """

    def __init__(
        self,
        headless: bool = False,
        real_chrome: bool = True,
        download_dir: Optional[str] = None,
        timeout: int = 30_000,
        stealth: bool = True,
        external_pdf: bool = True,
        user_data_dir: Optional[str] = None,
        files_dir: Optional[str] = None,
        proxy: Optional[str] = None,
        **kwargs,
    ):
        _ensure_patchright()

        self.headless = headless
        self.real_chrome = real_chrome
        self.timeout = timeout
        self.stealth = stealth
        self.external_pdf = external_pdf
        self.user_data_dir = user_data_dir
        self.proxy = proxy if proxy is not None else os.getenv("PROXY_URL", "").strip() or None
        target_dir = download_dir or files_dir or os.path.join(os.getcwd(), "downloads")
        self.files_dir: str = target_dir
        self.download_dir: str = target_dir
        self.state: str = "idle"
        self._last_downloaded_file: Optional[str] = None
        self._profile_dir: Optional[str] = None

        # Playwright internals — populated in start()
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._active_frame = None
        self._started: bool = False  # True once start() completes successfully

        # Stub for Selenium's driver.command_executor (guards in download_monitor
        # check type(driver).__name__ == 'ScraplingDriver' first, but keep this
        # as a last-resort safety net).
        self.command_executor = _CommandExecutorStub()

    # ── Lifecycle ─────────────────────────────────────────────────────────

    def start(self) -> "ScraplingDriver":
        """Launch the browser and create a stealth context.

        Safe to call from any thread.  Playwright's sync API refuses to start
        inside a running asyncio event loop (common with Flask-SocketIO /
        eventlet).  This method therefore temporarily clears the event-loop
        association for the current thread before launching, then restores it.
        """
        import asyncio
        import threading
        from patchright.sync_api import sync_playwright

        # Detach this thread from any inherited asyncio event loop so that
        # Patchright's "inside asyncio loop" guard does not fire.
        # NOTE: asyncio.set_event_loop(None) only clears the *default* loop for
        # the thread; it does NOT stop a genuinely running loop.  Worker threads
        # (ThreadPoolExecutor) never have a *running* loop of their own — only
        # Flask-SocketIO's main thread does.  Clearing the default loop is
        # sufficient for the patchright guard.
        try:
            asyncio.set_event_loop(None)
            if threading.current_thread() is not threading.main_thread():
                asyncio._set_running_loop(None)
        except Exception:
            pass

        self._playwright = sync_playwright().start()

        # Prepare dedicated user data dir with external PDF preferences
        profile_dir = self.user_data_dir or os.path.join(
            tempfile.gettempdir(), f"scrapling_profile_{id(self)}_{int(time.time())}"
        )
        self._profile_dir = profile_dir

        if self.external_pdf:
            default_dir = os.path.join(profile_dir, "Default")
            try:
                os.makedirs(default_dir, exist_ok=True)
                pref_file = os.path.join(default_dir, "Preferences")
                existing_prefs = {}
                if os.path.exists(pref_file):
                    try:
                        with open(pref_file, "r", encoding="utf-8") as f:
                            existing_prefs = json.load(f)
                    except Exception:
                        existing_prefs = {}

                # Configure Chrome to always download PDFs externally instead of viewing
                plugins_pref = existing_prefs.setdefault("plugins", {})
                plugins_pref["always_open_pdf_externally"] = True

                download_pref = existing_prefs.setdefault("download", {})
                download_pref["prompt_for_download"] = False
                download_pref["default_directory"] = self.files_dir
                download_pref["directory_upgrade"] = True

                with open(pref_file, "w", encoding="utf-8") as f:
                    json.dump(existing_prefs, f)
            except Exception as exc:
                print(f"[ScraplingDriver] Error writing PDF preferences: {exc}")

        executable = None
        chrome_paths = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            "/usr/bin/google-chrome",
            "/usr/bin/chromium-browser",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ]
        if self.real_chrome:
            executable = next((p for p in chrome_paths if os.path.exists(p)), None)

        # Import Scrapling's tested stealth and default flags
        try:
            from scrapling.engines.constants import DEFAULT_ARGS, STEALTH_ARGS, HARMFUL_ARGS
            base_stealth_args = list(DEFAULT_ARGS) + list(STEALTH_ARGS)
            harmful_args = list(HARMFUL_ARGS)
        except Exception:
            base_stealth_args = [
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-infobars",
                "--password-store=basic",
                "--force-color-profile=srgb",
                "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding",
                "--disable-ipc-flooding-protection",
            ]
            harmful_args = [
                "--enable-automation",
                "--disable-popup-blocking",
                "--disable-component-update",
                "--disable-default-apps",
                "--disable-extensions",
            ]

        launch_args = list(base_stealth_args) if self.stealth else [
            "--disable-blink-features=AutomationControlled",
        ]
        launch_args.extend([
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--window-size=1920,1080",
        ])

        try:
            os.makedirs(self.files_dir, exist_ok=True)
        except Exception:
            pass

        # Generate a realistic browser fingerprint via browserforge
        _fp_ua = None
        _fp_screen_w, _fp_screen_h = 1920, 1080
        _fp_hardware_concurrency = 8
        _fp_device_memory = 8
        _fp_languages = ["en-US", "en"]
        _fp_vendor = "Google Inc."
        _fp_platform = "Win32"
        _fp_ua_brands = []
        _fp_ua_full_version = ""
        _fp_ua_platform_version = ""

        try:
            from browserforge.fingerprints import FingerprintGenerator
            _fg = FingerprintGenerator(browser="chrome", os="windows")
            _fp = _fg.generate()
            _fp_ua = _fp.navigator.userAgent
            _fp_screen_w = _fp.screen.width or 1920
            _fp_screen_h = _fp.screen.height or 1080
            _fp_hardware_concurrency = _fp.navigator.hardwareConcurrency or 8
            _fp_device_memory = _fp.navigator.deviceMemory or 8
            _fp_languages = list(_fp.navigator.languages or ["en-US", "en"])
            _fp_vendor = _fp.navigator.vendor or "Google Inc."
            _fp_platform = _fp.navigator.platform or "Win32"
            _uad = _fp.navigator.userAgentData or {}
            _fp_ua_brands = _uad.get("brands", [])
            _fp_ua_full_version = _uad.get("uaFullVersion", "")
            _fp_ua_platform_version = _uad.get("platformVersion", "15.0.0")
            print(f"[ScraplingDriver] browserforge fingerprint: UA={_fp_ua}, {_fp_screen_w}x{_fp_screen_h}")
        except Exception as _fp_err:
            print(f"[ScraplingDriver] browserforge not available, using defaults: {_fp_err}")

        _ua = _fp_ua or (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )

        # Build sec-ch-ua header from fingerprint brands
        if _fp_ua_brands:
            _sec_ch_ua = ", ".join(
                f'"{b["brand"]}";v="{b["version"]}"' for b in _fp_ua_brands
            )
        else:
            _sec_ch_ua = '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"'

        proxy_cfg = None
        if self.proxy:
            from urllib.parse import urlparse
            parsed = urlparse(self.proxy)
            if parsed.scheme and parsed.hostname:
                server = f"{parsed.scheme}://{parsed.hostname}"
                if parsed.port:
                    server = f"{server}:{parsed.port}"
                proxy_cfg = {"server": server}
                if parsed.username:
                    proxy_cfg["username"] = parsed.username
                if parsed.password:
                    proxy_cfg["password"] = parsed.password

        self._context = self._playwright.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            executable_path=executable,
            headless=self.headless,
            proxy=proxy_cfg,
            args=launch_args,
            ignore_default_args=harmful_args if self.stealth else None,
            accept_downloads=True,
            downloads_path=self.files_dir,
            viewport={"width": _fp_screen_w, "height": _fp_screen_h},
            screen={"width": _fp_screen_w, "height": _fp_screen_h},
            user_agent=_ua,
            locale="en-US",
            timezone_id="America/New_York",
            permissions=["geolocation", "notifications"],
            color_scheme="light",
            device_scale_factor=1,
            extra_http_headers={
                "Accept-Language": "en-US,en;q=0.9",
                "sec-ch-ua": _sec_ch_ua,
                "sec-ch-ua-mobile": "?0",
                "sec-ch-ua-platform": '"Windows"',
                "Upgrade-Insecure-Requests": "1",
            },
        )

        # Store fingerprint values for the init script injection below
        self._fp_hardware_concurrency = _fp_hardware_concurrency
        self._fp_device_memory = _fp_device_memory
        self._fp_languages = _fp_languages
        self._fp_vendor = _fp_vendor
        self._fp_platform = _fp_platform
        self._fp_ua_brands = _fp_ua_brands
        self._fp_ua_full_version = _fp_ua_full_version
        self._fp_ua_platform_version = _fp_ua_platform_version

        # Inject context-wide stealth script using browserforge fingerprint values
        if self.stealth:
            try:
                _hw = self._fp_hardware_concurrency
                _dm = self._fp_device_memory
                _langs = json.dumps(self._fp_languages)
                _vendor = self._fp_vendor
                _platform = self._fp_platform
                _brands = json.dumps(self._fp_ua_brands)
                _full_ver = self._fp_ua_full_version
                _plat_ver = self._fp_ua_platform_version
                self._context.add_init_script(f"""
                    // 1. Conceal navigator.webdriver
                    try {{
                        Object.defineProperty(navigator, 'webdriver', {{
                            get: () => undefined,
                            configurable: true
                        }});
                    }} catch (e) {{}}

                    // 2. navigator.hardwareConcurrency
                    try {{
                        Object.defineProperty(navigator, 'hardwareConcurrency', {{
                            get: () => {_hw},
                            configurable: true
                        }});
                    }} catch (e) {{}}

                    // 3. navigator.deviceMemory
                    try {{
                        Object.defineProperty(navigator, 'deviceMemory', {{
                            get: () => {_dm},
                            configurable: true
                        }});
                    }} catch (e) {{}}

                    // 4. navigator.languages
                    try {{
                        Object.defineProperty(navigator, 'languages', {{
                            get: () => {_langs},
                            configurable: true
                        }});
                    }} catch (e) {{}}

                    // 5. navigator.vendor
                    try {{
                        Object.defineProperty(navigator, 'vendor', {{
                            get: () => '{_vendor}',
                            configurable: true
                        }});
                    }} catch (e) {{}}

                    // 6. navigator.platform
                    try {{
                        Object.defineProperty(navigator, 'platform', {{
                            get: () => '{_platform}',
                            configurable: true
                        }});
                    }} catch (e) {{}}

                    // 7. navigator.userAgentData (high-entropy client hints)
                    try {{
                        const brands = {_brands};
                        const uad = {{
                            brands: brands.map(b => ({{ brand: b.brand, version: b.version }})),
                            mobile: false,
                            platform: 'Windows',
                            getHighEntropyValues: async (hints) => {{
                                const result = {{}};
                                hints.forEach(h => {{
                                    if (h === 'platform') result.platform = 'Windows';
                                    if (h === 'platformVersion') result.platformVersion = '{_plat_ver}';
                                    if (h === 'architecture') result.architecture = 'x86';
                                    if (h === 'bitness') result.bitness = '64';
                                    if (h === 'model') result.model = '';
                                    if (h === 'uaFullVersion') result.uaFullVersion = '{_full_ver}';
                                    if (h === 'fullVersionList') result.fullVersionList = brands.map(b => ({{ brand: b.brand, version: b.version + '.0.0' }}));
                                }});
                                return result;
                            }}
                        }};
                        Object.defineProperty(navigator, 'userAgentData', {{
                            get: () => uad,
                            configurable: true
                        }});
                    }} catch (e) {{}}

                    // 8. Realistic plugins
                    try {{
                        if (!navigator.plugins || navigator.plugins.length === 0) {{
                            const fakePlugins = [
                                {{ name: "Chrome PDF Plugin", filename: "internal-pdf-viewer", description: "Portable Document Format" }},
                                {{ name: "Chrome PDF Viewer", filename: "mhjfbmdgcfjbbpaeojofohoefgiehjai", description: "" }},
                                {{ name: "Native Client", filename: "internal-nacl-plugin", description: "" }}
                            ];
                            Object.defineProperty(navigator, 'plugins', {{
                                get: () => fakePlugins,
                                configurable: true
                            }});
                        }}
                    }} catch (e) {{}}

                    // 9. WebGL vendor/renderer
                    try {{
                        const getParam = WebGLRenderingContext.prototype.getParameter;
                        WebGLRenderingContext.prototype.getParameter = function(param) {{
                            if (param === 37445) return 'Google Inc. (NVIDIA)';
                            if (param === 37446) return 'ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)';
                            return getParam.apply(this, arguments);
                        }};
                    }} catch (e) {{}}
                """)
            except Exception:
                pass
        self._browser = None
        self._page = self._context.pages[0] if self._context.pages else self._context.new_page()

        # Set default timeouts
        self._page.set_default_timeout(self.timeout)
        self._page.set_default_navigation_timeout(self.timeout)

        # Wire up download auto-saving (context-wide + page-level) and new-tab tracking
        try:
            self._context.on("download", self._on_download)
        except Exception:
            pass
        try:
            self._page.on("download", self._on_download)
        except Exception:
            pass
        try:
            self._context.on("response", self._on_response)
        except Exception:
            pass
        self._context.on("page", self._on_new_page)

        # Set download path via CDP as extra guarantee
        try:
            self.execute_cdp_cmd(
                "Page.setDownloadBehavior",
                {"behavior": "allow", "downloadPath": self.files_dir},
            )
        except Exception:
            pass
        try:
            self.execute_cdp_cmd(
                "Browser.setDownloadBehavior",
                {"behavior": "allow", "downloadPath": self.files_dir, "eventsEnabled": True},
            )
        except Exception:
            pass

        self._started = True
        return self

    def _ensure_started(self) -> None:
        """Lazily start the browser on first use if not yet started.

        This is called at the top of every driver method so that the browser
        is started from within the county-processor worker thread — which has
        no asyncio event loop — rather than from the Flask-SocketIO main thread
        where the loop IS running and would cause Patchright to raise an error.
        """
        if not self._started:
            self.start()

    def _on_download(self, download):
        """Automatically save downloaded files to self.files_dir."""
        try:
            target_dir = os.path.normpath(os.path.abspath(self.files_dir))
            os.makedirs(target_dir, exist_ok=True)
            filename = download.suggested_filename
            if not filename:
                filename = f"document_{int(time.time() * 1000)}.pdf"
            dest = os.path.join(target_dir, filename)

            # Avoid file collision if destination exists
            if os.path.exists(dest):
                try:
                    os.remove(dest)
                except Exception:
                    base, ext = os.path.splitext(filename)
                    dest = os.path.join(target_dir, f"{base}_{int(time.time() * 1000)}{ext}")

            download.save_as(dest)
            self._last_downloaded_file = dest
            print(f"[ScraplingDriver] PDF/File downloaded to: {dest}")
        except Exception as exc:
            print(f"[ScraplingDriver] download save_as error: {exc}")

    def _on_response(self, response):
        """Fallback: if an inline response serves PDF content, save it to self.files_dir."""
        try:
            content_type = (response.headers.get("content-type") or "").lower()
            if "application/pdf" in content_type:
                cd = response.headers.get("content-disposition", "")
                filename = None
                if "filename=" in cd:
                    filename = cd.split("filename=")[-1].strip('"\'; ')
                if not filename:
                    url_path = response.url.split("?")[0].rstrip("/")
                    base_name = os.path.basename(url_path)
                    if base_name and "." in base_name:
                        filename = base_name
                    else:
                        filename = f"document_{int(time.time() * 1000)}.pdf"
                if not filename.lower().endswith(".pdf"):
                    filename = f"{filename}.pdf"

                target_dir = os.path.normpath(os.path.abspath(self.files_dir))
                os.makedirs(target_dir, exist_ok=True)
                dest = os.path.join(target_dir, filename)

                body = response.body()
                if body and len(body) > 100 and body.startswith(b"%PDF"):
                    with open(dest, "wb") as f:
                        f.write(body)
                    self._last_downloaded_file = dest
                    print(f"[ScraplingDriver] Saved inline PDF from response to: {dest}")
        except Exception:
            pass

    def _on_new_page(self, page):
        """Track new tabs/popups and attach download listeners."""
        try:
            page.on("download", self._on_download)
        except Exception:
            pass

    def quit(self) -> None:
        """Close the browser and clean up Playwright resources."""
        try:
            if self._page and not self._page.is_closed():
                self._page.close()
        except Exception:
            pass
        try:
            if self._context:
                self._context.close()
        except Exception:
            pass
        try:
            if self._browser:
                self._browser.close()
        except Exception:
            pass
        try:
            if self._playwright:
                self._playwright.stop()
        except Exception:
            pass
        self._active_frame = None
        self._page = None
        self._context = None
        self._browser = None
        self._playwright = None

    def close(self) -> None:
        """Close the current page/window (Selenium driver.close equivalent)."""
        if self._page and not self._page.is_closed():
            try:
                self._page.close()
            except Exception:
                pass
        # If other open pages remain in the context, switch active page to the last open one
        if self._context:
            pages = [p for p in self._context.pages if not p.is_closed()]
            if pages:
                self._page = pages[-1]
                self._active_frame = None
                return
        self.quit()

    def close_window(self) -> None:
        """Alias for close() (SeleniumBase compatibility)."""
        self.close()

    # ── Context-manager support ───────────────────────────────────────────

    def __enter__(self) -> "ScraplingDriver":
        return self.start()

    def __exit__(self, *_) -> None:
        self.quit()

    # ── Window / tab properties & aliases ─────────────────────────────────

    @property
    def window_handles(self) -> List[str]:
        """
        Return list of string handles for all currently open pages/tabs.
        Pumps Playwright's sync event loop so newly opened tabs/popups
        are dispatched and detected immediately.
        """
        if self._context:
            try:
                active = self._page if (self._page and not self._page.is_closed()) else None
                if not active and self._context.pages:
                    active = self._context.pages[0]
                if active and not active.is_closed():
                    active.wait_for_timeout(50)
            except Exception:
                pass

            pages = [p for p in self._context.pages if not p.is_closed()]
            if pages:
                handles = []
                for p in pages:
                    guid = getattr(getattr(p, "_impl_obj", None), "_guid", None)
                    handles.append(guid or str(id(p)))
                return handles
        return ["main"]

    @property
    def current_window_handle(self) -> str:
        """Return handle for current active page."""
        if self._page and not self._page.is_closed():
            guid = getattr(getattr(self._page, "_impl_obj", None), "_guid", None)
            return guid or str(id(self._page))
        handles = self.window_handles
        return handles[0] if handles else "main"

    @current_window_handle.setter
    def current_window_handle(self, value: Any) -> None:
        self.switch_to_window(value)

    def switch_to_window(self, window_handle: Any) -> None:
        """Switch to window/tab by handle or index (SeleniumBase compatibility)."""
        self.switch_to.window(window_handle)

    def wait_for_new_window(self, windows_before: List[str], timeout: float = 10.0) -> Optional[str]:
        """
        Wait until a new window/tab handle appears, actively pumping the Playwright event loop.
        Returns the new handle, or None if timeout expires.
        """
        end_time = time.time() + timeout
        while time.time() < end_time:
            current = self.window_handles  # window_handles already pumps the loop with wait_for_timeout
            new_handles = [h for h in current if h not in windows_before]
            if new_handles:
                return new_handles[-1]
            time.sleep(0.1)
        return None

    def switch_to_frame(self, frame_reference: Any) -> None:
        """Switch to frame (SeleniumBase compatibility)."""
        self.switch_to.frame(frame_reference)

    def switch_to_default_content(self) -> None:
        """Switch back to main page context (SeleniumBase compatibility)."""
        self.switch_to.default_content()

    @property
    def _current_target(self):
        """Returns the active frame if inside an iframe, otherwise the active page."""
        return self._active_frame if self._active_frame is not None else self._page

    # ── Navigation ────────────────────────────────────────────────────────

    def get(self, url: str) -> None:
        """Navigate to a URL (Selenium driver.get equivalent)."""
        self._ensure_started()
        try:
            self._page.goto(url, wait_until="domcontentloaded", timeout=self.timeout)
        except Exception as exc:
            err_msg = str(exc).lower()
            if "download is starting" in err_msg or "err_aborted" in err_msg:
                # Navigating to a direct PDF/file URL triggers a browser download when external_pdf=True
                return
            if "net::err_connection_closed" in err_msg:
                # Retry once with wait_until="commit" if connection was closed after headers
                try:
                    time.sleep(0.5)
                    self._page.goto(url, wait_until="commit", timeout=self.timeout)
                    return
                except Exception:
                    pass
            if "timeout" in err_msg:
                from selenium.common.exceptions import TimeoutException
                raise TimeoutException(f"Navigation timed out after {self.timeout}ms: {url}") from exc
            if any(k in err_msg for k in ("net::err_", "connection_closed", "connection_reset", "connection_refused", "name_not_resolved", "internet_disconnected", "ssl_protocol_error")):
                from selenium.common.exceptions import WebDriverException
                print(f"[ScraplingDriver] get({url!r}) network error: {exc}")
                raise WebDriverException(f"Navigation failed ({exc})") from exc
            print(f"[ScraplingDriver] get({url!r}) failed: {exc}")
            raise

    def set_page_load_timeout(self, time_to_wait: float) -> None:
        """Set navigation timeout in seconds (Selenium compatibility)."""
        self.timeout = int(time_to_wait * 1000)
        if self._page:
            try:
                self._page.set_default_navigation_timeout(self.timeout)
            except Exception:
                pass

    def refresh(self) -> None:
        self._ensure_started()
        self._page.reload(wait_until="domcontentloaded", timeout=self.timeout)

    # ── URL & page source ─────────────────────────────────────────────────

    @property
    def title(self) -> str:
        """Return page title (Selenium driver.title equivalent)."""
        try:
            return self._page.title()
        except Exception:
            return ""

    @property
    def current_url(self) -> str:
        try:
            return self._page.url
        except Exception:
            return ""

    @property
    def page_source(self) -> str:
        try:
            return self._page.content()
        except Exception:
            return ""

    # ── Element finding ───────────────────────────────────────────────────

    def find_element(self, by: str, value: str) -> "ScraplingElement":
        """
        Returns a ScraplingElement.  Raises NoSuchElementException (Selenium)
        if element is absent so that existing exception-handling code works.
        """
        self._ensure_started()
        from selenium.common.exceptions import NoSuchElementException

        target = self._current_target
        selector = _translate_selector(by, value)
        locator = target.locator(selector)
        try:
            # Verify at least one element exists (non-throwing)
            locator.first.wait_for(state="attached", timeout=5_000)
        except Exception:
            raise NoSuchElementException(f"No element for ({by!r}, {value!r})")
        return ScraplingElement(locator.first, self._page, driver=self)

    def find_elements(self, by: str, value: str) -> List["ScraplingElement"]:
        """Returns a (possibly empty) list of ScraplingElements."""
        self._ensure_started()
        target = self._current_target
        selector = _translate_selector(by, value)
        locator = target.locator(selector)
        try:
            count = locator.count()
        except Exception:
            return []
        return [ScraplingElement(locator.nth(i), self._page, driver=self) for i in range(count)]

    # ── JavaScript execution ──────────────────────────────────────────────

    def execute_script(self, script: str, *args) -> Any:
        """
        Runs JavaScript in the page context.

        Selenium passes DOM elements as extra positional args (arguments[0], etc.)
        We convert ScraplingElement / locator args to their JS handles.
        """
        self._ensure_started()
        js_args = []
        for arg in args:
            if isinstance(arg, ScraplingElement):
                try:
                    js_args.append(arg._locator.element_handle())
                except Exception:
                    js_args.append(arg)
            else:
                js_args.append(arg)

        try:
            target = self._current_target
            if js_args:
                return target.evaluate(f"(args) => {{ {_wrap_arguments_script(script)} }}", js_args)
            else:
                return target.evaluate(f"() => {{ {script} }}")
        except Exception as exc:
            print(f"[ScraplingDriver] execute_script error: {exc}")
            return None

    def execute_cdp_cmd(self, cmd: str, params: dict) -> Any:
        """Execute a Chrome DevTools Protocol command via Playwright's CDPSession."""
        try:
            client = self._page.context.new_cdp_session(self._page)
            result = client.send(cmd, params)
            return result
        except Exception as exc:
            print(f"[ScraplingDriver] execute_cdp_cmd({cmd!r}) error: {exc}")
            return None

    def execute(self, driver_command: str, params: dict = None) -> Any:
        """
        Stub for Selenium's driver.execute() (used internally by Selenium for CDP
        commands like ``send_command``).  ScraplingDriver routes CDP through
        execute_cdp_cmd() instead, so this is a no-op for compatibility.
        """
        return None

    # ── Window / tab management ───────────────────────────────────────────

    def maximize_window(self) -> None:
        try:
            self._page.set_viewport_size({"width": 1920, "height": 1080})
        except Exception:
            pass

    def set_window_size(self, width: int, height: int) -> None:
        try:
            self._page.set_viewport_size({"width": width, "height": height})
        except Exception:
            pass

    @property
    def switch_to(self) -> "_SwitchTo":
        return _SwitchTo(self)

    # ── Cookies ───────────────────────────────────────────────────────────

    def get_cookies(self) -> List[dict]:
        try:
            return self._context.cookies()
        except Exception:
            return []

    def add_cookie(self, cookie_dict: dict) -> None:
        try:
            self._context.add_cookies([cookie_dict])
        except Exception:
            pass

    # ── Screenshots ───────────────────────────────────────────────────────

    def get_screenshot_as_png(self) -> bytes:
        try:
            return self._page.screenshot()
        except Exception:
            return b""

    # ── Download directory & helpers ──────────────────────────────────────

    def set_download_directory(self, path: str) -> None:
        """Update the download directory and configure CDP / downloads."""
        self.files_dir = os.path.normpath(os.path.abspath(path))
        try:
            os.makedirs(self.files_dir, exist_ok=True)
        except Exception:
            pass
        try:
            self.execute_cdp_cmd(
                "Page.setDownloadBehavior",
                {"behavior": "allow", "downloadPath": self.files_dir},
            )
        except Exception:
            pass

    def fetch_pdf(
        self,
        url: Optional[str] = None,
        destination_dir: Optional[str] = None,
        filename: Optional[str] = None,
        timeout: int = 45,
    ) -> Optional[str]:
        """
        Fetch a PDF URL directly using Scrapling's HTTP fetcher with current browser cookies and headers,
        writing the bytes directly to disk. Bypasses the browser's PDF viewer / blue 'Open' button entirely.

        Parameters
        ----------
        url : Full or relative URL to the PDF. If None, uses current_url.
        destination_dir : Target directory. Defaults to self.files_dir.
        filename : Explicit filename. If None, derived from Content-Disposition, URL, or timestamp.
        timeout : Request timeout in seconds (default 45).

        Returns
        -------
        The absolute path to the saved PDF file, or None if the request failed.
        """
        import urllib.parse
        from scrapling import Fetcher

        self._ensure_started()
        target_dir = os.path.normpath(os.path.abspath(destination_dir or self.files_dir))
        os.makedirs(target_dir, exist_ok=True)

        target_url = url or self.current_url
        if not target_url:
            print("[ScraplingDriver] fetch_pdf: No URL provided and current_url is empty.")
            return None

        # Resolve relative URLs
        if not target_url.startswith("http://") and not target_url.startswith("https://"):
            base = self.current_url or "https://courtrecords.lakecountyclerk.org/"
            target_url = urllib.parse.urljoin(base, target_url)

        # 1. Collect session cookies from the live context
        cookies = {}
        for c in self.get_cookies():
            if "name" in c and "value" in c:
                cookies[c["name"]] = c["value"]

        # 2. Collect user-agent & referer
        user_agent = None
        try:
            user_agent = self.execute_script("return navigator.userAgent;")
        except Exception:
            pass

        headers = {
            "Accept": "application/pdf,application/octet-stream,*/*",
            "Referer": self.current_url or target_url,
        }
        if user_agent:
            headers["User-Agent"] = user_agent

        print(f"[ScraplingDriver] Directly fetching PDF via Scrapling Fetcher: {target_url}")
        try:
            resp = Fetcher.get(target_url, cookies=cookies, headers=headers, timeout=timeout)
            if resp.status >= 400:
                print(f"[ScraplingDriver] Fetcher returned HTTP error {resp.status} for {target_url}")
                return None

            body = resp.body
            if not body or len(body) < 10:
                print(f"[ScraplingDriver] Fetcher returned empty body for {target_url}")
                return None

            # Determine filename
            if not filename:
                cd = resp.headers.get("content-disposition", "") or ""
                if "filename=" in cd:
                    filename = cd.split("filename=")[-1].strip('"\'; ')
                if not filename:
                    path_part = target_url.split("?")[0].rstrip("/")
                    base = os.path.basename(path_part)
                    if base and "." in base and not base.endswith(".html") and not base.endswith(".php"):
                        filename = base
                    else:
                        filename = f"document_{int(time.time() * 1000)}.pdf"

            if not filename.lower().endswith(".pdf"):
                filename = f"{filename}.pdf"

            dest = os.path.join(target_dir, filename)
            with open(dest, "wb") as f:
                f.write(body)

            self._last_downloaded_file = dest
            print(f"[ScraplingDriver] ✅ PDF saved to disk ({len(body)} bytes): {dest}")
            return dest

        except Exception as exc:
            print(f"[ScraplingDriver] fetch_pdf exception: {exc}")
            return None

    def wait_for_download(self, timeout: int = 30, save_as: Optional[str] = None) -> Optional[str]:
        """
        Wait for a download event and optionally save to an explicit path or filename.

        Parameters
        ----------
        timeout : Maximum seconds to wait (default 30).
        save_as : Full file path or custom destination. If None, saves into self.files_dir
                  using the browser's suggested filename.

        Returns
        -------
        The absolute path where the file was saved, or None on failure/timeout.
        """
        self._ensure_started()
        try:
            with self._page.expect_download(timeout=timeout * 1000) as download_info:
                pass
            download = download_info.value
            if save_as:
                dest = os.path.normpath(os.path.abspath(save_as))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                download.save_as(dest)
                return dest
            else:
                dest = os.path.join(self.files_dir, download.suggested_filename)
                os.makedirs(self.files_dir, exist_ok=True)
                download.save_as(dest)
                return dest
        except Exception as exc:
            print(f"[ScraplingDriver] wait_for_download failed: {exc}")
            return None

    # ── Waits ─────────────────────────────────────────────────────────────

    def implicitly_wait(self, seconds: float) -> None:
        """Set the implicit wait timeout (approximated via page default timeout)."""
        self._page.set_default_timeout(int(seconds * 1000))

    # ── Expose the raw Playwright page for helpers that need it ───────────

    @property
    def page(self):
        """Direct access to the Playwright Page object."""
        return self._page

    # ── str / repr ────────────────────────────────────────────────────────

    def __repr__(self) -> str:
        url = self.current_url or "not started"
        return f"<ScraplingDriver headless={self.headless} url={url!r}>"


# ---------------------------------------------------------------------------
# _CommandExecutorStub — safety net for any code that accesses
# driver.command_executor._commands before our isinstance guard fires
# ---------------------------------------------------------------------------

class _CommandExecutorStub:
    """Stub for Selenium's driver.command_executor.

    Allows ``driver.command_executor._commands[key] = value`` without raising
    AttributeError, even though ScraplingDriver never actually uses this path
    (download_monitor.py guards on ``type(driver).__name__ == 'ScraplingDriver'``
    before touching command_executor).
    """

    def __init__(self):
        self._commands: dict = {}


# ---------------------------------------------------------------------------
# _SwitchTo  — full implementation for driver.switch_to.*
# ---------------------------------------------------------------------------

class _SwitchTo:
    """Handles driver.switch_to.window(), .frame(), .default_content(), and .alert."""

    def __init__(self, driver: ScraplingDriver):
        self._driver = driver

    def window(self, handle: Any) -> None:
        """Switch active page to the window matching handle, index, title, or URL."""
        if not self._driver._context:
            return

        pages = [p for p in self._driver._context.pages if not p.is_closed()]
        if not pages:
            return

        target_page = None

        # Numeric index (e.g. 0, -1, 1)
        if isinstance(handle, int):
            if -len(pages) <= handle < len(pages):
                target_page = pages[handle]
        else:
            handle_str = str(handle)
            # Match by Playwright guid or id(p)
            for p in pages:
                guid = getattr(getattr(p, "_impl_obj", None), "_guid", None)
                if guid == handle_str or str(id(p)) == handle_str:
                    target_page = p
                    break

            # Fallback: handle is 'main' or numeric string
            if target_page is None:
                if handle_str in ("main", "0"):
                    target_page = pages[0]
                elif handle_str == "-1":
                    target_page = pages[-1]
                else:
                    # Match by URL or title substring
                    for p in pages:
                        try:
                            if handle_str in p.url or handle_str in p.title():
                                target_page = p
                                break
                        except Exception:
                            pass

        if target_page is not None:
            self._driver._page = target_page
            self._driver._active_frame = None
            try:
                target_page.bring_to_front()
            except Exception:
                pass

    def default_content(self) -> None:
        """Switch back to top-level page context (exits any iframe)."""
        self._driver._active_frame = None

    def frame(self, frame_reference: Any) -> None:
        """Switch context to an iframe by element, index, or name/id."""
        if frame_reference is None:
            self._driver._active_frame = None
            return

        try:
            # 1. ScraplingElement (WebElement wrapping locator)
            if hasattr(frame_reference, "_locator"):
                handle = frame_reference._locator.element_handle()
                if handle:
                    frame = handle.content_frame()
                    if frame:
                        self._driver._active_frame = frame
                        return

            # 2. String name or id
            if isinstance(frame_reference, str) and self._driver._page:
                frame = self._driver._page.frame(name=frame_reference)
                if frame:
                    self._driver._active_frame = frame
                    return

            # 3. Numeric index
            if isinstance(frame_reference, int) and self._driver._page:
                frames = self._driver._page.frames
                if 0 <= frame_reference < len(frames):
                    self._driver._active_frame = frames[frame_reference]
                    return
        except Exception as exc:
            print(f"[ScraplingDriver] switch_to.frame error: {exc}")

    def parent_frame(self) -> None:
        """Switch to parent frame if nested, or default content."""
        if getattr(self._driver, "_active_frame", None):
            parent = getattr(self._driver._active_frame, "parent_frame", None)
            self._driver._active_frame = parent
        else:
            self._driver._active_frame = None

    @property
    def alert(self):
        """Return a stub alert object."""
        return _AlertStub(self._driver._page)


class _AlertStub:
    def __init__(self, page):
        self._page = page

    @property
    def text(self) -> str:
        return ""

    def accept(self) -> None:
        pass

    def dismiss(self) -> None:
        pass


# ---------------------------------------------------------------------------
# Helper: wrap multi-argument JS (Selenium's arguments[0], arguments[1], …)
# ---------------------------------------------------------------------------

def _wrap_arguments_script(script: str) -> str:
    """
    Selenium uses `arguments[0]`, `arguments[1]` etc. in the script body.
    Playwright's evaluate() receives a single `args` array, so we re-bind
    `arguments` to that array.
    """
    return f"""
    const arguments = args;
    {script}
    """


# ---------------------------------------------------------------------------
# Convenience factory
# ---------------------------------------------------------------------------

def create_scrapling_driver(
    headless: bool = False,
    real_chrome: bool = False,
    download_dir: Optional[str] = None,
    timeout: int = 30_000,
    external_pdf: bool = True,
) -> ScraplingDriver:
    """
    Create and start a ScraplingDriver session.

    Parameters
    ----------
    headless     : Run the browser headlessly (default False → visible window).
    real_chrome  : Use the system-installed Chrome instead of bundled Chromium.
    download_dir : Default download directory (can be changed later via
                   driver.set_download_directory()).
    timeout      : Default Playwright operation timeout in milliseconds.
    external_pdf : Automatically download PDFs instead of opening in internal viewer (default True).

    Returns
    -------
    A started ScraplingDriver ready for use.
    """
    driver = ScraplingDriver(
        headless=headless,
        real_chrome=real_chrome,
        download_dir=download_dir,
        timeout=timeout,
        external_pdf=external_pdf,
    )
    driver.start()
    return driver

