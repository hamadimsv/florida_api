"""
counties/franklin_helpers.py
============================
Helper functions for Franklin County, Ohio.

Portal: https://fcdcfcjs.co.franklin.oh.us/CaseInformationOnline

Navigation flow:
  1. navigate_to_url_franklin   – open the landing page
  2. navigate_to_search_franklin – click the search-entry button
  3. search_case_number_franklin  – fill year, docket number, and case-type
                                    dropdown, then submit

Case-number format expected by callers:
  The `case_num` argument may arrive in several forms; what we care about is:
    • a 2-digit year  (extracted from `year` parameter by the pipeline)
    • the docket sequence number  (the `docket` token)
    • an abbreviation such as cc, ca, co, cv, cr, …
      which must match one of the <option> values in the SELECT.

  The abbreviation is identified by scanning case_num for a token that appears
  inside parentheses, or by falling back to the raw `court_type` value supplied
  by the queue item.
"""

import re
import time

from selenium.common.exceptions import TimeoutException, NoSuchElementException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait


import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from browser.browser_helpers import fetch_pdf_with_scrapling, request_url, wait_and_click, set_download_dir


# ── XPaths / selectors (as provided by the user) ─────────────────────────────
_URL_LANDING      = "https://fcdcfcjs.co.franklin.oh.us/CaseInformationOnline"
_XPATH_SEARCH_BTN = "/html/body/main/form/div/input"
_XPATH_YEAR_INPUT = "/html/body/form/section/div/div[1]/span/span/input[1]"
_XPATH_DOCKET_INPUT = "/html/body/form/section/div/div[1]/span/span/input[4]"
_XPATH_TYPE_SELECT  = "/html/body/form/section/div/div[1]/span/span/select"
_XPATH_SUBMIT_BTN   = "/html/body/form/section/div/div[1]/span/span/span[2]/span/input"

_DEFAULT_WAIT = 20


# ── Helper: extract case-type abbreviation ────────────────────────────────────

def _extract_case_type(case_num: str, court_type: str = "") -> str:
    """
    Return the lower-case case-type abbreviation to select in the dropdown.

    Resolution order:
    1. Parenthesised token anywhere in *case_num* – e.g. ``23(CC)001234``
       → ``cc``
    2. The raw *court_type* token (stripped, lower-cased).
    3. Empty string (caller will skip dropdown selection).
    """
    # Look for a token inside parentheses in the case number
    match = re.search(r"\(([A-Za-z]+)\)", case_num)
    if match:
        return match.group(1).lower()

    if court_type:
        return court_type.strip().lower()

    return ""


# ── Public navigation helpers ─────────────────────────────────────────────────

def navigate_to_url_franklin(driver, case_id: str) -> None:
    """Step 1 – Open the Franklin County Case Information Online landing page."""
    request_url(driver, _URL_LANDING)


def navigate_to_search_franklin(driver) -> None:
    """Step 2 – Click the button that navigates to the case search form."""
    wait_and_click(driver, By.XPATH, _XPATH_SEARCH_BTN)


def search_case_number_franklin(driver, case_num: str) -> int | None:
    """
    Step 3 – Fill in the search form and submit.

    The pipeline calls this as ``search_case_number_franklin(driver, case_id)``
    where *case_id* was constructed by the processor lambda as ``"{year}-{ct}-{docket}"``.

    Supported formats
    -----------------
    * ``"23-CC-001234"``   → year=23, type=CC, docket=001234
    * ``"2023CC001234"``   → year=23, type=CC (inside parens not needed here),
      docket=001234  (fallback via regex heuristic)
    * ``"23(CC)001234"``   → year=23, type=CC, docket=001234

    Returns
    -------
    1  – Case not found / form error detected.
    None – Search submitted successfully (pipeline continues).
    """
    # ── Parse year, case-type, docket from formatted case_id ─────────────────
    year = ""
    docket_num = case_num.strip()
    case_type_abbr = ""

    # Primary: "YY-TYPE-DOCKET" format (produced by the processor lambda)
    dash_match = re.match(r"^(\d{2,4})-([A-Za-z]+)-(.+)$", case_num.strip())
    if dash_match:
        raw_year   = dash_match.group(1)
        year       = raw_year[-2:]  # take only last 2 digits
        case_type_abbr = dash_match.group(2).lower()
        docket_num = dash_match.group(3)
    else:
        # Fallback: parenthesised type e.g. "23(CC)001234"
        paren_match = re.match(r"^(\d{2})\(([A-Za-z]+)\)(.+)$", case_num.strip())
        if paren_match:
            year = paren_match.group(1)
            case_type_abbr = paren_match.group(2).lower()
            docket_num = paren_match.group(3)
        else:
            # Last resort: leading 2-digit year, rest is docket
            m = re.match(r"^(\d{2})(.*)$", case_num.strip())
            if m:
                year = m.group(1)
                docket_num = m.group(2)
            case_type_abbr = _extract_case_type(case_num)

    # ── Fill YEAR field ───────────────────────────────────────────────────────
    try:
        year_field = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_YEAR_INPUT))
        )
        year_field.clear()
        year_field.send_keys(year)
    except TimeoutException:
        return 1

    # ── Fill DOCKET NUMBER field ──────────────────────────────────────────────
    try:
        docket_field = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_DOCKET_INPUT))
        )
        docket_field.clear()
        docket_field.send_keys(docket_num)
    except TimeoutException:
        return 1

    # ── Select CASE TYPE in dropdown ─────────────────────────────────────────
    if case_type_abbr:
        try:
            select_el = WebDriverWait(driver, _DEFAULT_WAIT).until(
                EC.presence_of_element_located((By.XPATH, _XPATH_TYPE_SELECT))
            )
            sel = Select(select_el)
            # The abbreviation appears inside parentheses in the option text,
            # e.g. "Civil – Common Pleas (CC)".  Try value first, then text.
            matched = False
            for option in sel.options:
                opt_text = option.text or ""
                opt_val  = (option.get_attribute("value") or "").strip().lower()
                # Match abbreviation in parentheses within option text
                paren_match = re.search(r"\(([A-Za-z]+)\)", opt_text)
                if paren_match and paren_match.group(1).lower() == case_type_abbr:
                    sel.select_by_visible_text(opt_text)
                    matched = True
                    break
                # Fallback: match by option value
                if opt_val == case_type_abbr:
                    sel.select_by_value(option.get_attribute("value"))
                    matched = True
                    break

            if not matched:
                # Last resort: partial value/text match
                try:
                    sel.select_by_value(case_type_abbr)
                except Exception:
                    pass

        except (TimeoutException, NoSuchElementException):
            pass  # Proceed without selecting; site may default correctly

    # ── Click SUBMIT ──────────────────────────────────────────────────────────
    try:
        submit_btn = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_SUBMIT_BTN))
        )
        submit_btn.click()
    except TimeoutException:
        return 1

    # Brief pause to allow the results page to begin loading
    time.sleep(1)
    return None


def navigate_to_files_table_franklin(driver) -> None:
    """
    Step 4 – Navigate to / reveal the files/docket table.

    Franklin County's portal displays the docket inline after the search
    result loads; no additional navigation is needed at this stage.
    """
    try:
        WebDriverWait(driver, 15).until(
            lambda d: d.execute_script("return document.readyState") == "complete"
        )
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
    except Exception:
        pass

import pysnooper
@pysnooper.snoop()
def trigger_download_franklin(driver, row, row_index, download_mgr, before_files, matching_row=None):
    import urllib.parse
    down_flag = None
    attempt = 0
    set_download_dir(driver, download_mgr.download_dir)
    driver.switch_to.window(driver.window_handles[0])

    try:
        file_button = row.find_element(
            By.XPATH,
            f'/html/body/section/form/section[7]/table/tbody/tr[{row_index}]/td[4]/a'
        )
    except NoSuchElementException:
        return 2

    pdf_url = matching_row.get("href") if matching_row else None
    if not pdf_url and file_button:
        try:
            href = file_button.get_attribute("href")
            if href and not href.startswith("javascript:"):
                pdf_url = urllib.parse.urljoin(driver.current_url, href)
        except Exception:
            pass

    # Direct fetch via Scrapling HTTP fetcher
    if pdf_url:
        try:
            saved = fetch_pdf_with_scrapling(driver, pdf_url, target_dir=download_mgr.download_dir)
            if saved:
                down_flag = download_mgr.wait_for_download_start(before_files, timeout=5)
                if down_flag:
                    return None
        except Exception as e:
            print(f"[Franklin] Direct PDF fetch failed: {e}, falling back to click...")

    windows_before = list(driver.window_handles)
    while attempt < 3 and not down_flag:
        try:
            driver.switch_to.window(windows_before[0])
            file_button.click()
            time.sleep(1.5)

            windows_after = [w for w in driver.window_handles if w not in windows_before]
            if windows_after:
                try:
                    driver.switch_to.window(windows_after[0])
                    popup_url = driver.current_url
                    if not popup_url or popup_url.startswith("about:") or popup_url.startswith("chrome:"):
                        try:
                            embed = driver.find_element(By.XPATH, "//embed[@src] | //iframe[@src]")
                            popup_url = embed.get_attribute("src")
                        except Exception:
                            pass
                    if popup_url and not popup_url.startswith("about:"):
                        fetch_pdf_with_scrapling(driver, popup_url, target_dir=download_mgr.download_dir)
                finally:
                    try:
                        driver.close()
                    except Exception:
                        pass
                    driver.switch_to.window(windows_before[0])

            down_flag = download_mgr.wait_for_download_start(before_files, timeout=5)
            if down_flag:
                return None
        except Exception as e:
            print(f"[Franklin] Download attempt {attempt + 1} failed: {e}")
        attempt += 1

    return None if down_flag else 1
