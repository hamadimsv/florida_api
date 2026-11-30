"""
counties/summit_helpers.py
==========================
Helper functions for Summit County, Ohio.

Portal: https://clerk.summitoh.net/RecordsSearch/Disclaimer.asp?toPage=SelectDivision.asp

Navigation flow (up to file navigation):
  1. navigate_to_url_summit    – Open the Summit County disclaimer / records search page
  2. navigate_to_search_summit – Accept disclaimer, select Civil division, and click Search by Civil Case No.
  3. search_case_number_summit – Parse case format (TYPE-YEAR-MONTH-DOCKET), fill 4 input fields, and submit OK
  4. navigate_to_files_summit  – Click Dockets/Motions tab to navigate to case files

Expected case-number format:
  Elements separated by '-': e.g. "CV-2025-04-1824"
    - Case Type (prefix): "CV"
    - Year: "2025"
    - Month: "04"
    - Docket: "1824"
"""

import os
import re
import sys
import time

from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from browser.browser_helpers import fetch_pdf_with_scrapling, request_url, set_download_dir

# ── URLs and XPaths (as specified by user) ───────────────────────────────────
_URL_SUMMIT_DISCLAIMER = "https://clerk.summitoh.net/RecordsSearch/Disclaimer.asp?toPage=SelectDivision.asp"

# Step 2: Navigate to search selectors
_XPATH_DISCLAIMER_AGREE = "//a[contains(@href, 'SelectDivision.asp') or contains(translate(text(), 'AGREE', 'agree'), 'agree')]"
_XPATH_CIVIL_DIVISION   = "/html/body/font/table[1]/tbody/tr[2]/td/a"
_XPATH_SEARCH_CIVIL_BTN = "/html/body/table[2]/tbody/tr[1]/td/form/center/div/div/center/table/tbody/tr/td/table/tbody/tr[1]/td/a"

# Step 3: Search inputs and submit button
_XPATH_CASE_TYPE_INPUT  = "/html/body/table[2]/tbody/tr[1]/td/form/table[2]/tbody/tr/td/table/tbody/tr[1]/td[2]/input[1]"
_XPATH_YEAR_INPUT       = "/html/body/table[2]/tbody/tr[1]/td/form/table[2]/tbody/tr/td/table/tbody/tr[1]/td[2]/input[2]"
_XPATH_MONTH_INPUT      = "/html/body/table[2]/tbody/tr[1]/td/form/table[2]/tbody/tr/td/table/tbody/tr[1]/td[2]/input[3]"
_XPATH_DOCKET_INPUT     = "/html/body/table[2]/tbody/tr[1]/td/form/table[2]/tbody/tr/td/table/tbody/tr[1]/td[2]/input[4]"
_XPATH_SUBMIT_BTN       = "/html/body/table[2]/tbody/tr[1]/td/form/table[3]/tbody/tr[3]/td/input[1]"

# Step 4: Files / Dockets tab
_XPATH_FILES_TAB        = "/html/body/table[2]/tbody/tr[1]/td/form/table/tbody/tr/td/table/tbody/tr[2]/td/table/tbody/tr[3]/td/div/table/tbody/tr[1]/td/table/tbody/tr/td[2]"

_DEFAULT_WAIT = 15


# ── Parser helper ─────────────────────────────────────────────────────────────

def parse_case_number_summit(case_num: str) -> tuple[str, str, str, str]:
    """
    Parse Summit County case number into (case_type, year, month, docket).

    Example inputs:
      "CV-2025-04-1824" -> ('CV', '2025', '04', '1824')
      "CV - 2025 - 04 - 1824" -> ('CV', '2025', '04', '1824')
      "CV-2025-4-1824"  -> ('CV', '2025', '04', '1824')
    """
    raw = str(case_num).strip()
    parts = [p.strip() for p in raw.split("-") if p.strip()]

    case_type = "CV"
    year = ""
    month = ""
    docket = ""

    if len(parts) >= 4:
        case_type = parts[0].upper()
        year = parts[1]
        month = parts[2].zfill(2) if len(parts[2]) == 1 else parts[2]
        docket = parts[3]
    elif len(parts) == 3:
        # e.g., 2025-04-1824 or CV-2025-1824
        if parts[0].isalpha():
            case_type = parts[0].upper()
            year = parts[1]
            docket = parts[2]
        else:
            year = parts[0]
            month = parts[1].zfill(2)
            docket = parts[2]
    else:
        # Regex heuristic
        match = re.search(r"([A-Za-z]+)[-\s]*(\d{4})[-\s]*(\d{1,2})[-\s]*(\d+)", raw)
        if match:
            case_type = match.group(1).upper()
            year = match.group(2)
            month = match.group(3).zfill(2)
            docket = match.group(4)
        else:
            docket = raw

    return case_type, year, month, docket


# ── Navigation functions ──────────────────────────────────────────────────────

def navigate_to_url_summit(driver, case_id: str = None) -> None:
    """
    Step 1 – Go to the Summit County records search disclaimer URL:
    https://clerk.summitoh.net/RecordsSearch/Disclaimer.asp?toPage=SelectDivision.asp
    """
    request_url(driver, _URL_SUMMIT_DISCLAIMER)


def navigate_to_search_summit(driver) -> None:
    """
    Step 2 – Navigate to search by:
      1. Clicking Agree on disclaimer page (https://clerk.summitoh.net/RecordsSearch/Disclaimer.asp?toPage=SelectDivision.asp)
      2. Clicking Civil division link (/html/body/font/table[1]/tbody/tr[2]/td/a)
      3. Clicking Search By Civil Case No link (/html/body/table[2]/tbody/tr[1]/td/form/center/div/div/center/table/tbody/tr/td/table/tbody/tr[1]/td/a)
    """
    curr_url = getattr(driver, "current_url", "")

    # 1. Check if on or redirected to Disclaimer page, and click Agree link
    if "Disclaimer.asp" in curr_url or "toPage=SelectDivision.asp" in curr_url or not curr_url:
        try:
            agree_btn = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.XPATH, _XPATH_DISCLAIMER_AGREE))
            )
            try:
                agree_btn.click()
            except ElementClickInterceptedException:
                driver.execute_script("arguments[0].click();", agree_btn)
            time.sleep(1)
        except (TimeoutException, NoSuchElementException):
            pass

    # 2. Click Civil division link if on SelectDivision page
    curr_url = getattr(driver, "current_url", "")
    if "SelectDivision.asp" in curr_url or "SelectDivision" in curr_url:
        try:
            civil_link = WebDriverWait(driver, _DEFAULT_WAIT).until(
                EC.element_to_be_clickable((By.XPATH, _XPATH_CIVIL_DIVISION))
            )
            try:
                civil_link.click()
            except ElementClickInterceptedException:
                driver.execute_script("arguments[0].click();", civil_link)
            time.sleep(1)
        except (TimeoutException, NoSuchElementException):
            pass

    # 3. Click "Search By Civil Case No." link to arrive at the input form
    curr_url = getattr(driver, "current_url", "")
    if "SearchByCaseNbrCivil.aspx" not in curr_url:
        try:
            search_case_btn = WebDriverWait(driver, _DEFAULT_WAIT).until(
                EC.element_to_be_clickable((By.XPATH, _XPATH_SEARCH_CIVIL_BTN))
            )
            try:
                search_case_btn.click()
            except ElementClickInterceptedException:
                driver.execute_script("arguments[0].click();", search_case_btn)
            time.sleep(1)
        except (TimeoutException, NoSuchElementException) as exc:
            # Fallback direct navigation if click did not transition
            request_url(driver, "https://clerk.summitoh.net/PublicSite/SearchByCaseNbrCivil.aspx")


def search_case_number_summit(driver, case_num: str) -> int | None:
    """
    Step 3 – Entering the case number and submitting search.
      - Case type -> /html/body/table[2]/tbody/tr[1]/td/form/table[2]/tbody/tr/td/table/tbody/tr[1]/td[2]/input[1]
      - Year      -> /html/body/table[2]/tbody/tr[1]/td/form/table[2]/tbody/tr/td/table/tbody/tr[1]/td[2]/input[2]
      - Month     -> /html/body/table[2]/tbody/tr[1]/td/form/table[2]/tbody/tr/td/table/tbody/tr[1]/td[2]/input[3]
      - Docket    -> /html/body/table[2]/tbody/tr[1]/td/form/table[2]/tbody/tr/td/table/tbody/tr[1]/td[2]/input[4]
      - Submit OK -> /html/body/table[2]/tbody/tr[1]/td/form/table[3]/tbody/tr[3]/td/input[1]

    Returns
    -------
    None : Success (Case detail page loaded)
    1    : Form / network failure (retry)
    2    : Case not found
    """
    case_type, year, month, docket = parse_case_number_summit(case_num)

    # ── Fill Case Type ────────────────────────────────────────────────────────
    try:
        type_field = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_CASE_TYPE_INPUT))
        )
        type_field.clear()
        type_field.send_keys(case_type)
    except TimeoutException:
        # Fallback to ID
        try:
            type_field = driver.find_element(By.ID, "ContentPlaceHolder1_tbCase1Prefix")
            type_field.clear()
            type_field.send_keys(case_type)
        except Exception:
            return 1
    except Exception:
        return 1

    # ── Fill Year ─────────────────────────────────────────────────────────────
    try:
        year_field = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_YEAR_INPUT))
        )
        year_field.clear()
        year_field.send_keys(year)
    except TimeoutException:
        try:
            year_field = driver.find_element(By.ID, "ContentPlaceHolder1_tbCase1Part1")
            year_field.clear()
            year_field.send_keys(year)
        except Exception:
            return 1
    except Exception:
        return 1

    # ── Fill Month ────────────────────────────────────────────────────────────
    try:
        month_field = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_MONTH_INPUT))
        )
        month_field.clear()
        month_field.send_keys(month)
    except TimeoutException:
        try:
            month_field = driver.find_element(By.ID, "ContentPlaceHolder1_tbCase1Part2")
            month_field.clear()
            month_field.send_keys(month)
        except Exception:
            return 1
    except Exception:
        return 1

    # ── Fill Docket ───────────────────────────────────────────────────────────
    try:
        docket_field = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_DOCKET_INPUT))
        )
        docket_field.clear()
        docket_field.send_keys(docket)
    except TimeoutException:
        try:
            docket_field = driver.find_element(By.ID, "ContentPlaceHolder1_tbCase1Part3")
            docket_field.clear()
            docket_field.send_keys(docket)
        except Exception:
            return 1
    except Exception:
        return 1

    # ── Click OK / Submit ─────────────────────────────────────────────────────
    try:
        submit_btn = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_SUBMIT_BTN))
        )
        try:
            submit_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", submit_btn)
    except TimeoutException:
        try:
            submit_btn = driver.find_element(By.ID, "ContentPlaceHolder1_btnOk")
            driver.execute_script("arguments[0].click();", submit_btn)
        except Exception:
            return 1
    except Exception:
        return 1

    time.sleep(2)

    # ── Verify Outcome ────────────────────────────────────────────────────────
    # Check if redirected to CaseDetail.aspx
    curr_url = getattr(driver, "current_url", "")
    if "CaseDetail.aspx" in curr_url:
        return None

    # Check for error / not found message
    try:
        msg_elem = driver.find_element(By.ID, "ContentPlaceHolder1_lblMessage")
        msg_text = (msg_elem.text or "").strip().lower()
        if msg_text and ("not found" in msg_text or "invalid" in msg_text or "no record" in msg_text):
            return 2
    except (NoSuchElementException, Exception):
        pass

    # Wait shortly for CaseDetail to appear
    try:
        WebDriverWait(driver, 5).until(lambda d: "CaseDetail.aspx" in d.current_url)
        return None
    except TimeoutException:
        # Check page text for case not found
        page_src = driver.page_source.lower()
        if "not found" in page_src or "no records" in page_src:
            return 2
        return 1


def navigate_to_files_summit(driver) -> None:
    """
    Step 4 – Navigate to files by clicking on:
    /html/body/table[2]/tbody/tr[1]/td/form/table/tbody/tr/td/table/tbody/tr[2]/td/table/tbody/tr[3]/td/div/table/tbody/tr[1]/td/table/tbody/tr/td[2]
    (The Dockets/Motions tab)
    """
    try:
        files_elem = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_FILES_TAB))
        )
        try:
            files_elem.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", files_elem)
        time.sleep(2)
    except Exception as exc:
        raise exc

def trigger_download_summit(driver, row, index, download_mgr, before_files, matching_row=None, max_retries=3):
    import urllib.parse
    set_download_dir(driver, download_mgr.download_dir)
    down_flag = None
    driver.switch_to.window(driver.window_handles[0])

    try:
        download_button = driver.find_element(
            By.XPATH,
            f'/html/body/table[2]/tbody/tr[1]/td/form/table/tbody/tr/td/table/tbody/tr[2]/td/table/tbody/tr[3]/td/div/table/tbody/tr[2]/td/div[2]/div/table/tbody/tr[{index}]/td[4]/a'
        )
    except NoSuchElementException:
        return 2

    pdf_url = matching_row.get("href") if matching_row else None
    if not pdf_url and download_button:
        try:
            href = download_button.get_attribute("href")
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
            print(f"[Summit] Direct PDF fetch failed: {e}, falling back to click...")

    windows_before = list(driver.window_handles)
    attempt = 0
    while not down_flag and attempt < max_retries:
        try:
            driver.switch_to.window(windows_before[0])
            download_button.click()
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
            print(f"[Summit] Download attempt {attempt + 1} failed: {e}")
        attempt += 1

    return None if down_flag else 1

