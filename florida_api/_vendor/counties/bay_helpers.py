"""
counties/bay_helpers.py
=======================
Helper functions for Bay County, Florida (BenchmarkWeb2 portal).

Portal URL: https://court.baycoclerk.com/BenchmarkWeb2/Home.aspx/Search

Navigation flow:
  1. navigate_to_url_bay    - Navigate to the search URL.
  2. navigate_to_search_bay - Click the search navigation tab element:
     /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[3]/td[2]/div/div/div[1]/div/div[2]
  3. search_case_number_bay - Enter docket number into:
     /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[3]/td[2]/div/div/div[1]/div/div[2]/input
     and click search button:
     /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[3]/td[2]/div/div/div[4]/form/button
  4. navigate_to_files_table_bay - Files navigation not required.
"""

import os
import sys
import time
from browser.captcha import captcha_solver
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


BAY_SEARCH_URL = "https://court.baycoclerk.com/BenchmarkWeb2/Home.aspx/Search"
BAY_NAVIGATE_SEARCH_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[3]/td[2]/div/div/div[1]/div/div[2]"
BAY_DOCKET_INPUT_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[3]/td[2]/div/div/div[1]/div/div[2]/input"
BAY_SEARCH_BUTTON_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[3]/td[2]/div/div/div[4]/form/button"


BAY_RECAPTCHA_SITEKEY = "6LcYD4YeAAAAAAjooR44ItHYYJUJivq8JWVcM0f1"
BAY_RECAPTCHA_TOKEN_ID = "recaptcha-token"

_INJECT_TOKEN_JS = """
arguments[0].value = arguments[1];
arguments[0].dispatchEvent(new Event('input', { bubbles: true }));
arguments[0].dispatchEvent(new Event('change', { bubbles: true }));
"""



@pysnooper.snoop()
def _solve_and_inject_recaptcha(driver):
    token = captcha_solver(
        driver, BAY_RECAPTCHA_SITEKEY, driver.current_url
    )
    element = WebDriverWait(driver, 10).until(
        EC.presence_of_element_located((By.ID, BAY_RECAPTCHA_TOKEN_ID))
    )
    driver.execute_script("arguments[0].value = arguments[1];", element, token)
    log_message("✅ [Bay] reCAPTCHA token injected")


def navigate_to_url_bay(driver, case_id=None):
    """
    Step 1: Navigate to the Bay County BenchmarkWeb2 search portal.
    """
    log_message(f"🌐 [Bay] Navigating to {BAY_SEARCH_URL}...")
    request_url(driver, BAY_SEARCH_URL)
    time.sleep(2)
    log_message("✅ [Bay] navigate_to_url_bay complete")
    return 0


@pysnooper.snoop()
def navigate_to_search_bay(driver, username=None, password=None):
    """
    Step 2: Navigate to search in Bay County portal by clicking the search tab element:
    /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[3]/td[2]/div/div/div[1]/div/div[2]
    """
    log_message("🔍 [Bay] Clicking search navigation tab...")
    try:
        search_tab = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, BAY_NAVIGATE_SEARCH_XPATH))
        )
        try:
            search_tab.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", search_tab)
    except (ElementClickInterceptedException, TimeoutException):
        try:
            search_tab = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.XPATH, BAY_NAVIGATE_SEARCH_XPATH))
            )
            driver.execute_script("arguments[0].click();", search_tab)
        except Exception as e:
            log_message(f"❌ [Bay] Failed to click search navigation tab: {e}")
            return 1

    time.sleep(1.5)
    _solve_and_inject_recaptcha(driver)

    log_message("✅ [Bay] navigate_to_search_bay complete")
    return 0


def search_case_number_bay(driver, case_id):
    """
    Step 3: Enter docket number and submit search:
      1. Send docket number to /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[3]/td[2]/div/div/div[1]/div/div[2]/input
      2. Click search button: /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[3]/td[2]/div/div/div[4]/form/button
    """
    docket_number = str(case_id or "").strip()
    log_message(f"🔍 [Bay] Entering docket number: '{docket_number}'...")

    try:
        docket_input = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.XPATH, BAY_DOCKET_INPUT_XPATH))
        )
        try:
            docket_input.click()
        except Exception:
            driver.execute_script("arguments[0].focus();", docket_input)
        docket_input.clear()
        docket_input.send_keys(docket_number)
        time.sleep(0.5)
    except Exception as e:
        log_message(f"❌ [Bay] Failed to locate/fill docket input field: {e}")
        return 1

    log_message("🔍 [Bay] Submitting search...")
    try:
        search_btn = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, BAY_SEARCH_BUTTON_XPATH))
        )
        try:
            search_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", search_btn)
    except (ElementClickInterceptedException, TimeoutException):
        try:
            search_btn = driver.find_element(By.XPATH, BAY_SEARCH_BUTTON_XPATH)
            driver.execute_script("arguments[0].click();", search_btn)
        except Exception as e:
            log_message(f"❌ [Bay] Failed to click search button: {e}")
            return 1

    time.sleep(2)
    log_message(f"✅ [Bay] Search submitted for '{docket_number}'")
    return 0


def navigate_to_files_table_bay(driver, case_id=None):
    """
    Step 4: Navigate to files table - not required for Bay County.
    """
    log_message("ℹ️ [Bay] No navigation to files needed.")
    return 0

