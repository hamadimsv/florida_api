"""
counties/ohio_helpers.py
========================
Helper functions for Supreme Court of Ohio Case Management System portal.

Portal URL: https://www.supremecourt.ohio.gov/clerk/ecms/#/search

Navigation flow:
  1. navigate_to_url_ohio          - Navigate to the search URL:
     https://www.supremecourt.ohio.gov/clerk/ecms/#/search
  2. navigate_to_search_ohio       - No action needed (landing page is already search).
  3. search_case_number_ohio       - Enter 4-digit year into:
     /html/body/div/section/div/form/div[1]/div[1]/div/input[1]
     and docket number into:
     /html/body/div/section/div/form/div[1]/div[1]/div/input[2]
     then click search button:
     /html/body/div/section/div/form/div[4]/div[1]/button
  4. navigate_to_files_table_ohio  - Files navigation not required (returns 0).
"""

import os
import re
import sys
import time
import pysnooper
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

# Ensure project root is in sys.path
_current_dir = os.path.dirname(os.path.abspath(__file__))
_project_root = os.path.abspath(os.path.join(_current_dir, ".."))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from browser.browser_helpers import request_url

try:
    from app import log_message
except Exception:
    def log_message(msg):
        print(msg)


OHIO_SEARCH_URL = "https://www.supremecourt.ohio.gov/clerk/ecms/#/search"
OHIO_YEAR_INPUT_XPATH = "/html/body/div/section/div/form/div[1]/div[1]/div/input[1]"
OHIO_DOCKET_INPUT_XPATH = "/html/body/div/section/div/form/div[1]/div[1]/div/input[2]"
OHIO_SEARCH_BUTTON_XPATH = "/html/body/div/section/div/form/div[4]/div[1]/button"


def _parse_year_and_docket(case_id: str) -> tuple[str, str]:
    """
    Extract 4-digit year and case docket number from input string.
    Supports formats like:
      - "2024-0123" / "2024-123"
      - "2024 0123" / "2024_0123"
      - "2024-CA-0123"
      - "24-0123" (expands 2-digit year to 2024)
    """
    raw = str(case_id or "").strip()

    # 1. Matches "YYYY-DOCKET" or "YYYY-TYPE-DOCKET"
    match_4digit = re.match(r"^(\d{4})[-/\s_]+(?:[a-zA-Z]+[-/\s_]+)?(\d+.*)$", raw)
    if match_4digit:
        return match_4digit.group(1), match_4digit.group(2).strip()

    # 2. Matches "YY-DOCKET" or "YY-TYPE-DOCKET"
    match_2digit = re.match(r"^(\d{2})[-/\s_]+(?:[a-zA-Z]+[-/\s_]+)?(\d+.*)$", raw)
    if match_2digit:
        y2 = int(match_2digit.group(1))
        full_year = str(2000 + y2 if y2 < 70 else 1900 + y2)
        return full_year, match_2digit.group(2).strip()

    # 3. Fallback: split on hyphen or whitespace
    parts = re.split(r"[-/\s_]+", raw)
    if len(parts) >= 2 and len(parts[0]) == 4 and parts[0].isdigit():
        return parts[0], parts[-1]

    return "", raw


def navigate_to_url_ohio(driver, case_id=None):
    """
    Step 1: Navigate to Ohio Supreme Court portal search page.
    """
    log_message(f"🌐 [Ohio] Navigating to {OHIO_SEARCH_URL}...")
    request_url(driver, OHIO_SEARCH_URL)
    time.sleep(2)
    log_message("✅ [Ohio] navigate_to_url_ohio complete")
    return 0


def navigate_to_search_ohio(driver, username=None, password=None):
    """
    Step 2: No navigation needed (landing page is already the search form).
    """
    log_message("ℹ️ [Ohio] navigate_to_search not required; landing page is already search.")
    return 0



def search_case_number_ohio(driver, case_id):
    """
    Step 3: Enter 4-digit year and case docket number, then click search:
      1. Send year to /html/body/div/section/div/form/div[1]/div[1]/div/input[1]
      2. Send docket to /html/body/div/section/div/form/div[1]/div[1]/div/input[2]
      3. Click search button: /html/body/div/section/div/form/div[4]/div[1]/button
    """
    year, docket = _parse_year_and_docket(case_id)
    log_message(f"🔍 [Ohio] Searching Case - Year: '{year}', Docket: '{docket}' (Raw: '{case_id}')...")

    # 1. Fill Year Input
    try:
        year_input = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.XPATH, OHIO_YEAR_INPUT_XPATH))
        )
        try:
            year_input.click()
        except Exception:
            driver.execute_script("arguments[0].focus();", year_input)
        year_input.clear()
        if year:
            year_input.send_keys(year)
        time.sleep(0.3)
    except Exception as e:
        log_message(f"❌ [Ohio] Failed to locate/fill year input field: {e}")
        return 1

    # 2. Fill Docket Input
    try:
        docket_input = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.XPATH, OHIO_DOCKET_INPUT_XPATH))
        )
        try:
            docket_input.click()
        except Exception:
            driver.execute_script("arguments[0].focus();", docket_input)
        docket_input.clear()
        docket_input.send_keys(docket)
        time.sleep(0.3)
    except Exception as e:
        log_message(f"❌ [Ohio] Failed to locate/fill docket input field: {e}")
        return 1

    # 3. Click Search Button
    log_message("🔍 [Ohio] Submitting search...")
    try:
        search_btn = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, OHIO_SEARCH_BUTTON_XPATH))
        )
        try:
            search_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", search_btn)
    except Exception as e:
        log_message(f"❌ [Ohio] Failed to click search button: {e}")
        return 1

    time.sleep(2)
    log_message("✅ [Ohio] search_case_number_ohio complete")
    return 0


def navigate_to_files_table_ohio(driver, case_id=None):
    """
    Step 4: Files navigation not required for Ohio Supreme Court portal.
    """
    log_message("ℹ️ [Ohio] navigate_to_files_table not required; skipping.")
    return 0

