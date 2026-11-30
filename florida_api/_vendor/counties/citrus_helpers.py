"""
counties/citrus_helpers.py
==========================
Helper functions for Citrus County, Florida (SCORSS portal).

Portal URL: https://scorss.citrusclerk.org/

Navigation flow:
  1. navigate_to_url_citrus    - Navigate to the base URL:
     https://scorss.citrusclerk.org/
  2. navigate_to_search_citrus - Click search navigation link:
     /html/body/div[7]/div[2]/div[1]/ul/li[3]/a
  3. search_case_number_citrus - Enter docket number into:
     /html/body/div[7]/div[2]/div[1]/div[3]/form/input[1]
     and submit the search form:
     /html/body/div[7]/div[2]/div[1]/div[1]/form/input[4]
  4. navigate_to_files_table_citrus - Files navigation not required (returns 0).
"""

import os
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
from browser.captcha import turnstile_solver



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


CITRUS_URL = "https://scorss.citrusclerk.org/"
CITRUS_NAVIGATE_SEARCH_XPATH = "/html/body/div[7]/div[2]/div[1]/ul/li[3]/a"
CITRUS_DOCKET_INPUT_XPATH = "/html/body/div[7]/div[2]/div[1]/div[3]/form/input[1]"
CITRUS_SUBMIT_BUTTON_XPATH = "/html/body/div[7]/div[2]/div[1]/div[1]/form/input[4]"


def navigate_to_url_citrus(driver, case_id=None):
    """
    Step 1: Navigate to the Citrus County SCORSS portal entry page.
    """
    log_message(f"🌐 [Citrus] Navigating to {CITRUS_URL}...")
    request_url(driver, CITRUS_URL)
    time.sleep(2)
    log_message("✅ [Citrus] navigate_to_url_citrus complete")
    return 0


@pysnooper.snoop()
def navigate_to_search_citrus(driver, username=None, password=None):
    """
    Step 2: Navigate to search in Citrus County portal by clicking:
    /html/body/div[7]/div[2]/div[1]/ul/li[3]/a
    """
    log_message("🔍 [Citrus] Clicking search tab...")
    try:
        search_link = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, CITRUS_NAVIGATE_SEARCH_XPATH))
        )
        try:
            search_link.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", search_link)
    except (ElementClickInterceptedException, TimeoutException):
        try:
            search_link = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.XPATH, CITRUS_NAVIGATE_SEARCH_XPATH))
            )
            driver.execute_script("arguments[0].click();", search_link)
        except Exception as e:
            log_message(f"❌ [Citrus] Failed to click search navigation link: {e}")
            return 1

    time.sleep(1.5)
    _solve_citrus_turnstile(driver)
    log_message("✅ [Citrus] navigate_to_search_citrus complete")
    return 0


def search_case_number_citrus(driver, case_id):
    """
    Step 3: Enter docket number and submit search:
      1. Send docket number to /html/body/div[7]/div[2]/div[1]/div[3]/form/input[1]
      2. Ensure submit element /html/body/div[7]/div[2]/div[1]/div[1]/form/input[4] is enabled and click it.
    """
    docket_number = str(case_id or "").strip()
    log_message(f"🔍 [Citrus] Entering docket number: '{docket_number}'...")

    try:
        docket_input = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.XPATH, CITRUS_DOCKET_INPUT_XPATH))
        )
        try:
            docket_input.click()
        except Exception:
            driver.execute_script("arguments[0].focus();", docket_input)
        docket_input.clear()
        docket_input.send_keys(docket_number)
        time.sleep(0.5)
    except Exception as e:
        log_message(f"❌ [Citrus] Failed to locate/fill docket input field: {e}")
        return 1

    log_message("🔍 [Citrus] Submitting search...")
    try:
        submit_btn = WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.XPATH, CITRUS_SUBMIT_BUTTON_XPATH))
        )
        # Set disabled attribute to null
        driver.execute_script("arguments[0].disabled = null;", submit_btn)
        try:
            submit_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", submit_btn)
    except Exception as e:
        log_message(f"❌ [Citrus] Failed to submit search: {e}")
        return 1

    time.sleep(2)
    log_message("✅ [Citrus] search_case_number_citrus complete")
    return 0


def navigate_to_files_table_citrus(driver, case_id=None):
    """
    Step 4: Files navigation not required for Citrus County.
    """
    log_message("ℹ️ [Citrus] navigate_to_files_table not required; skipping.")
    return 0


@pysnooper.snoop()
def _solve_citrus_turnstile(driver):
    sitekey = "0x4AAAAAADys4gIbe3PDksb3"
    if not sitekey:
        log_message("⚠️ [Citrus] No Turnstile sitekey found")
        return False

    log_message(f"🤖 [Citrus] Solving Turnstile ({sitekey})...")
    token = turnstile_solver(driver, sitekey, driver.current_url, timeout=120)
    if not token:
        log_message("❌ [Citrus] Turnstile solve failed")
        return False

    driver.execute_script("""
        var fields = document.querySelectorAll('[name="cf-turnstile-response"]');
        for (var i = 0; i < fields.length; i++) {
            fields[i].value = arguments[0];
            fields[i].dispatchEvent(new Event('input', { bubbles: true }));
            fields[i].dispatchEvent(new Event('change', { bubbles: true }));
        }
    """, token)

    log_message("✅ [Citrus] Turnstile token injected")
    return True
