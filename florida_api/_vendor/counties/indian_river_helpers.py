"""
counties/indian_river_helpers.py
================================
Helper functions for Indian River County, Florida (BenchmarkWeb portal).

Portal URL: https://court.indian-river.org/BenchmarkWeb/Home.aspx/Search

Navigation flow:
  1. navigate_to_url_indian_river    - Navigate to the search URL:
     https://court.indian-river.org/BenchmarkWeb/Home.aspx/Search
  2. navigate_to_search_indian_river - Click search navigation element:
     /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[1]/div/div[3]
  3. search_case_number_indian_river - Enter docket number into:
     /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[1]/div/div[3]/input
     and click search button:
     /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[4]/form/button
  4. navigate_to_files_table_indian_river - Not required (returns 0).
"""
import requests
import re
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

# Ensure project root is in sys.path
_current_dir = os.path.dirname(os.path.abspath(__file__))
_project_root = os.path.abspath(os.path.join(_current_dir, ".."))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from browser.browser_helpers import request_url,element_exists_xpath
from browser.captcha import turnstile_solver

try:
    from app import log_message
except Exception:
    def log_message(msg):
        print(msg)

TWOCAPTCHA_API_KEY = os.getenv("TWOCAPTCHA_API_KEY", "")
INDIAN_RIVER_SEARCH_URL = "https://court.indian-river.org/BenchmarkWeb/Home.aspx/Search"
INDIAN_RIVER_NAVIGATE_SEARCH_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[1]/div/div[3]"
INDIAN_RIVER_DOCKET_INPUT_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[1]/div/div[3]/input"
INDIAN_RIVER_SEARCH_BUTTON_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[4]/form/button"



@pysnooper.snoop()
def _solve_indian_river_interstitial(driver):
    # Only run on an actual interstitial
    if not driver.execute_script("return !!window._cf_chl_opt || !!document.querySelector('#challenge-form')"):
        return True

    log_message("🔒 [Indian River] Full-screen Cloudflare interstitial detected")

    m = re.search(r"0x4[A-Za-z0-9_-]{19,25}", driver.page_source)
    sitekey = m.group(0) if m else None
    if not sitekey:
        log_message("⚠️ [Indian River] No sitekey in challenge markup")
        return False

    log_message(f"🔑 [Indian River] Sitekey: {sitekey}")
    token = turnstile_solver(driver, sitekey, driver.current_url, timeout=120)
    if not token:
        log_message("❌ [Indian River] Solve failed")
        return False

    driver.execute_script("""
        var fields = document.querySelectorAll('input[name="cf-turnstile-response"], textarea[name="cf-turnstile-response"]');
        for (var i = 0; i < fields.length; i++) {
            fields[i].value = arguments[0];
            fields[i].dispatchEvent(new Event('input', { bubbles: true }));
        }
        var f = document.getElementById('challenge-form');
        if (f) f.submit();
    """, token)

    for _ in range(20):
        time.sleep(1)
        t = (driver.title or "").lower()
        if not any(k in t for k in ["just a moment", "attention required", "verifying", "cloudflare"]):
            log_message("✅ [Indian River] Interstitial cleared")
            return True

    log_message("⚠️ [Indian River] Interstitial did not clear")
    return False



def navigate_to_url_indian_river(driver, case_id=None):
    """
    Step 1: Navigate to the Indian River County BenchmarkWeb search portal.
    """
    log_message(f"🌐 [Indian River] Navigating to {INDIAN_RIVER_SEARCH_URL}...")
    request_url(driver, INDIAN_RIVER_SEARCH_URL)
    for attempt in range(3):
        if _solve_indian_river_interstitial(driver):
            break
        log_message(f"⚠️ [Indian River] Interstitial attempt {attempt + 1}/3 failed, retrying...")
        time.sleep(2)
        request_url(driver, INDIAN_RIVER_SEARCH_URL)
        time.sleep(2)
    log_message("✅ [Indian River] navigate_to_url_indian_river complete")
    return 0


@pysnooper.snoop()
def navigate_to_search_indian_river(driver, username=None, password=None):
    """
    Step 2: Navigate to search in Indian River County portal by clicking:
    /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[1]/div/div[3]
    """
    log_message("🔍 [Indian River] Clicking search navigation tab...")
    try:
        search_tab = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, INDIAN_RIVER_NAVIGATE_SEARCH_XPATH))
        )
        try:
            search_tab.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", search_tab)
    except (ElementClickInterceptedException, TimeoutException):
        try:
            search_tab = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.XPATH, INDIAN_RIVER_NAVIGATE_SEARCH_XPATH))
            )
            driver.execute_script("arguments[0].click();", search_tab)
        except Exception as e:
            log_message(f"❌ [Indian River] Failed to click search navigation tab: {e}")
            return 1

    time.sleep(1.5)
    log_message("✅ [Indian River] navigate_to_search_indian_river complete")
    return 0




def search_case_number_indian_river(driver, case_id):
    """
    Step 3: Enter docket number and submit search:
      1. Send docket number to:
         /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[1]/div/div[3]/input
      2. Click search button:
         /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[4]/form/button
    """
    docket_number = str(case_id or "").strip()
    log_message(f"🔍 [Indian River] Entering docket number: '{docket_number}'...")

    try:
        docket_input = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.XPATH, INDIAN_RIVER_DOCKET_INPUT_XPATH))
        )
        try:
            docket_input.click()
        except Exception:
            driver.execute_script("arguments[0].focus();", docket_input)
        docket_input.clear()
        docket_input.send_keys(docket_number)
        time.sleep(0.5)
    except Exception as e:
        log_message(f"❌ [Indian River] Failed to locate/fill docket input field: {e}")
        return 1

    log_message("🔍 [Indian River] Submitting search...")
    try:
        search_btn = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, INDIAN_RIVER_SEARCH_BUTTON_XPATH))
        )
        try:
            search_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", search_btn)
    except (ElementClickInterceptedException, TimeoutException):
        try:
            search_btn = driver.find_element(By.XPATH, INDIAN_RIVER_SEARCH_BUTTON_XPATH)
            driver.execute_script("arguments[0].click();", search_btn)
        except Exception as e:
            log_message(f"❌ [Indian River] Failed to click search button: {e}")
            return 1

    time.sleep(2)
    log_message("✅ [Indian River] search_case_number_indian_river complete")
    return 0


def navigate_to_files_table_indian_river(driver, case_id=None):
    """
    Step 4: Files navigation not required for Indian River County.
    """
    log_message("ℹ️ [Indian River] navigate_to_files_table not required; skipping.")
    return 0

