"""
counties/flagler_helpers.py
===========================
Helper functions for Flagler County, Florida (BenchmarkWeb portal).

Portal URL: https://cases.flaglerclerk.gov/Home.aspx/Search

Navigation flow:
  1. navigate_to_url_flagler    - Navigate to the search URL:
     https://cases.flaglerclerk.gov/Home.aspx/Search
  2. navigate_to_search_flagler - Click search navigation element:
     /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[1]/div/div[2]
  3. search_case_number_flagler - Enter docket number into:
     /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[1]/div/div[2]/input[2]
     Then complete hCaptcha challenge and click search button:
     /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[4]/form/button
  4. navigate_to_files_table_flagler - Files navigation not required (returns 0).
"""

from browser.captcha import turnstile_solver
from browser.browser_helpers import element_exists_xpath

def _solve_seminole_turnstile(driver) -> bool:
    """
    Detect and solve a Cloudflare Turnstile interstitial on the Seminole clerk page.
    Returns True if solved (or no captcha/interstitial present), False on failure.
    """
    import re as _re

    # 1. Quick check: is there a challenge or interstitial?
    is_challenge_title = any(kw in (driver.title or "").lower() for kw in ["just a moment", "attention required", "security check", "cloudflare"])
    challenge_elem = None
    try:
        challenge_elem = WebDriverWait(driver, 5).until(
            EC.presence_of_element_located((By.XPATH,
                '//*[contains(@class,"cf-turnstile") or contains(@id,"cf-turnstile") or contains(@id,"challenge-")]'
                ' | //iframe[contains(@src,"challenges.cloudflare.com") or contains(@src,"turnstile")]'
                ' | //form[@id="challenge-form"]'
            ))
        )
    except Exception:
        pass

    if not is_challenge_title and not challenge_elem:
        # No Turnstile or Cloudflare interstitial present — clean page
        return True

    print("[Seminole] 🔒 Cloudflare / Turnstile interstitial detected on page load.")

    # 2. Extract sitekey using multiple strategies
    sitekey = "0x4AAAAAAADnPIDROrmt1Wwj"

    
    # 3. Request solve from 2Captcha
    token = turnstile_solver(driver, sitekey, driver.current_url, timeout=120)
    if not token:
        print("[Seminole] ❌ 2Captcha Turnstile solver failed to return a token.")
        return False

    print(f"[Seminole] ✅ Turnstile token received: {str(token)[:35]}...")

    # 4. Inject token and submit challenge
    driver.execute_script("""
        var token = arguments[0];
        // Inject into cf-turnstile-response inputs and textareas
        var fields = document.querySelectorAll('[name="cf-turnstile-response"], textarea[name="cf-turnstile-response"]');
        for (var i = 0; i < fields.length; i++) {
            fields[i].value = token;
            fields[i].dispatchEvent(new Event('input', { bubbles: true }));
            fields[i].dispatchEvent(new Event('change', { bubbles: true }));
        }
        // Also inject into g-recaptcha-response if present as fallback
        var gFields = document.querySelectorAll('[name="g-recaptcha-response"]');
        for (var j = 0; j < gFields.length; j++) {
            gFields[j].value = token;
        }

        // Try calling Turnstile callback directly if available
        try {
            if (typeof window.turnstileCallback === 'function') {
                window.turnstileCallback(token);
            }
            if (typeof window.onTurnstileSuccess === 'function') {
                window.onTurnstileSuccess(token);
            }
        } catch(e) {}

        // Auto-submit the challenge form if present
        var cfForm = document.getElementById('challenge-form') || document.querySelector('form[action*="challenge"]');
        if (cfForm) {
            cfForm.submit();
        }
    """, token)

    # Click any explicit submit or verify button if available
    for btn_xpath in [
        '//form[@id="challenge-form"]//button',
        '//button[contains(@type,"submit")]',
        '//input[@type="submit"]',
        '//*[contains(@class,"submit") or contains(@id,"submit")]',
    ]:
        try:
            btn = driver.find_element(By.XPATH, btn_xpath)
            driver.execute_script("arguments[0].click();", btn)
            break
        except Exception:
            pass

    # 5. Wait for the challenge to clear and the destination page to load
    for _ in range(15):
        time.sleep(1)
        cur_title = (driver.title or "").lower()
        if not any(kw in cur_title for kw in ["just a moment", "attention required", "cloudflare"]):
            if not element_exists_xpath(driver, '//iframe[contains(@src,"challenges.cloudflare.com")]'):
                print("[Seminole] ✅ Interstitial cleared successfully.")
                return True

    print("[Seminole] ⚠️ Interstitial did not clear within 15 seconds after token injection.")
    return False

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

from browser.browser_helpers import request_url

try:
    from app import log_message
except Exception:
    def log_message(msg):
        print(msg)


FLAGLER_SEARCH_URL = "https://cases.flaglerclerk.gov/Home.aspx/Search"
FLAGLER_NAVIGATE_SEARCH_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[1]/div/div[2]"
FLAGLER_DOCKET_INPUT_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[1]/div/div[2]/input[2]"
FLAGLER_HCAPTCHA_CONTAINER_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[4]/form/div/div/iframe"
FLAGLER_SEARCH_BUTTON_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[4]/form/button"
HCAPTCHA_SITEKEY = "160a72e3-dbc2-4cc3-8bfa-1039f9e9de7d"


def navigate_to_url_flagler(driver, case_id=None):
    """
    Step 1: Navigate to the Flagler County portal search page.
    """
    log_message(f"🌐 [Flagler] Navigating to {FLAGLER_SEARCH_URL}...")
    request_url(driver, FLAGLER_SEARCH_URL)
    _solve_seminole_turnstile(driver)
    time.sleep(2)
    log_message("✅ [Flagler] navigate_to_url_flagler complete")
    return 0


@pysnooper.snoop()
def navigate_to_search_flagler(driver, username=None, password=None):
    """
    Step 2: Navigate to search in Flagler County portal by clicking:
    /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div/div[1]/div/div[2]
    """
    log_message("🔍 [Flagler] Clicking search tab...")
    try:
        search_tab = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, FLAGLER_NAVIGATE_SEARCH_XPATH))
        )
        try:
            search_tab.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", search_tab)
    except (ElementClickInterceptedException, TimeoutException):
        try:
            search_tab = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.XPATH, FLAGLER_NAVIGATE_SEARCH_XPATH))
            )
            driver.execute_script("arguments[0].click();", search_tab)
        except Exception as e:
            log_message(f"❌ [Flagler] Failed to click search navigation element: {e}")
            return 1

    time.sleep(1.5)
    log_message("✅ [Flagler] navigate_to_search_flagler complete")
    return 0


def _solve_flagler_hcaptcha(driver):
    """
    Placeholder hook for handling the hCaptcha challenge.
    Note: Automated bypasses/solving of CAPTCHAs are restricted per guidelines.
    User can provide their manual or external verification callback here.
    """
    log_message("ℹ️ [Flagler] hCaptcha checkpoint: ensure captcha challenge is verified.")
    return True


def search_case_number_flagler(driver, case_id):
    """
    Step 3: Enter docket number, handle hCaptcha challenge, and click search button.
    """
    docket_number = str(case_id or "").strip()
    log_message(f"🔍 [Flagler] Entering docket number: '{docket_number}'...")

    try:
        docket_input = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.XPATH, FLAGLER_DOCKET_INPUT_XPATH))
        )
        try:
            docket_input.click()
        except Exception:
            driver.execute_script("arguments[0].focus();", docket_input)
        docket_input.clear()
        docket_input.send_keys(docket_number)
        time.sleep(0.5)
    except Exception as e:
        log_message(f"❌ [Flagler] Failed to locate/fill docket input field: {e}")
        return 1

    # Solve / verify hCaptcha challenge before submitting
    _solve_flagler_hcaptcha(driver)

    log_message("🔍 [Flagler] Submitting search...")
    try:
        submit_btn = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, FLAGLER_SEARCH_BUTTON_XPATH))
        )
        try:
            submit_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", submit_btn)
    except Exception as e:
        log_message(f"❌ [Flagler] Failed to click search button: {e}")
        return 1

    time.sleep(2)
    log_message("✅ [Flagler] search_case_number_flagler complete")
    return 0


def navigate_to_files_table_flagler(driver, case_id=None):
    """
    Step 4: Files navigation not required for Flagler County (results displayed directly).
    """
    log_message("ℹ️ [Flagler] navigate_to_files_table not required; skipping.")
    return 0

