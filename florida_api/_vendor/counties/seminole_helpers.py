import os
import sys
import time

import pysnooper
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from urllib3.exceptions import ReadTimeoutError

from browser.browser_helpers import (
    element_exists_id,
    element_exists_xpath,
    fetch_pdf_with_scrapling,
    human_type,
    request_url,
    wait_and_click,
)
from browser.captcha import turnstile_solver
from core.SearchResult import SearchResult
from download.download_monitor import open_downloads_tab, set_download_dir
from utils.formatting import format_seminole_case


def _cleanup_prefixed_files(files_dir, prefix):
    """Delete any file in files_dir whose name starts with prefix."""
    if not prefix or not os.path.isdir(files_dir):
        return
    for fname in os.listdir(files_dir):
        if fname.startswith(prefix):
            fpath = os.path.join(files_dir, fname)
            try:
                os.remove(fpath)
                print(f"🗑️ Deleted prefixed leftover: {fname}")
            except Exception as e:
                log_message(f"⚠️ Could not delete {fname}: {e}")



@pysnooper.snoop()
def trigger_download_seminole(driver,docket_eg,row_index,download_mgr,before_files,matching_row=None):
    href = matching_row.get('href') if matching_row else None
    down_flag = None
    attempt = 0
    while attempt < 5 and not down_flag:
        _cleanup_prefixed_files(download_mgr.download_dir, "20")
        set_download_dir(driver, download_mgr.download_dir)

        if href:
            try:
                fetch_pdf_with_scrapling(driver, href, target_dir=download_mgr.download_dir)
                down_flag = download_mgr.wait_for_download_start(before_files, timeout=6)
                if down_flag:
                    return None
            except Exception as dl_err:
                print(f"[Seminole] Direct href fetch failed: {dl_err}")

        driver.switch_to.window(driver.window_handles[0])
        windows_before = list(driver.window_handles)
        try:
            btn = driver.find_element(By.XPATH, f"/html/body/form/div[3]/div[2]/div/div/div/div/div/div/div[1]/div[4]/div[2]/div/div/div/div[2]/div[3]/table/tbody/tr[{row_index}]/td[6]/span[1]")
            driver.execute_script("arguments[0].click();", btn)
        except Exception:
            pass
        time.sleep(1.5)

        windows_after = [w for w in driver.window_handles if w not in windows_before]
        if windows_after:
            try:
                driver.switch_to.window(windows_after[-1])
                time.sleep(1)
                opened_url = driver.current_url
                if opened_url:
                    fetch_pdf_with_scrapling(driver, opened_url, target_dir=download_mgr.download_dir)
                driver.close()
            except Exception as e:
                print(f"[Seminole] Popup PDF fetch error: {e}")
            finally:
                driver.switch_to.window(windows_before[0])

        down_flag = download_mgr.wait_for_download_start(before_files, timeout=6)
        attempt += 1
    if attempt == 5 and not down_flag:
        return 3


SEMINOLE_URL = "https://courtrecords.seminoleclerk.org/civil/"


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
    sitekey = None

    # Strategy A: Check data-sitekey attribute directly on elements
    try:
        sitekey = driver.execute_script("""
            var el = document.querySelector('[data-sitekey]');
            return el ? el.getAttribute('data-sitekey') : null;
        """)
    except Exception:
        pass

    # Strategy B: Search for Cloudflare Turnstile sitekey pattern (starts with 0x4) in page source
    if not sitekey:
        try:
            m = _re.search(r'0x4[A-Za-z0-9_-]{19,25}', driver.page_source)
            if m:
                sitekey = m.group(0)
        except Exception:
            pass

    # Strategy C: Check challenge iframe src URL
    if not sitekey:
        try:
            iframes = driver.find_elements(By.XPATH, '//iframe[contains(@src,"challenges.cloudflare.com") or contains(@src,"turnstile")]')
            for ifr in iframes:
                src = ifr.get_attribute("src") or ""
                m = _re.search(r'[?&]sitekey=([^&]+)', src) or _re.search(r'0x4[A-Za-z0-9_-]{19,25}', src)
                if m:
                    sitekey = m.group(1) if len(m.groups()) > 0 else m.group(0)
                    break
        except Exception:
            pass

    # Strategy D: Check window._cf_chl_opt
    if not sitekey:
        try:
            sitekey = driver.execute_script("""
                try {
                    return window._cf_chl_opt ? (window._cf_chl_opt.cType || window._cf_chl_opt.sitekey || null) : null;
                } catch(e) { return null; }
            """)
        except Exception:
            pass

    if not sitekey:
        print("[Seminole] ⚠️ Turnstile interstitial detected but sitekey could not be found.")
        return False

    print(f"[Seminole] 🔑 Found Turnstile sitekey: {sitekey}")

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


def navigate_to_url_seminole(driver, case_id):
    request_url(driver, SEMINOLE_URL)
    # Solve Cloudflare Turnstile interstitial immediately after page load
    for attempt in range(3):
        solved = _solve_seminole_turnstile(driver)
        if solved:
            break
        print(f"[Seminole] Turnstile solve attempt {attempt + 1}/3 failed, retrying...")
        time.sleep(2)
        try:
            driver.refresh()
        except Exception:
            request_url(driver, SEMINOLE_URL)
        time.sleep(2)

def navigate_to_files_table_seminole(driver):
    # Optional wait
    if "unexpected error" in driver.page_source.lower():
        return 3
    if element_exists_xpath(driver, '//*[contains(@id, "CaptchaImage")]'):
        return 3
    href = WebDriverWait(driver, 5).until(EC.presence_of_element_located((By.ID, 'CaseNum'))).get_attribute('href')
    driver.get(f"https://courtrecords.seminoleclerk.org/civil/{href}")
    btn = driver.find_element(By.ID, 'dock_pan')
    driver.execute_script("arguments[0].click();", btn)

def navigate_to_search_seminole(driver, case_id):
    pass

@pysnooper.snoop()
def search_case_number_seminole(driver,docket):
    try:
        # Type the case number
        formatted_docket = format_seminole_case(docket)

        case_input = WebDriverWait(driver, 3).until(EC.presence_of_element_located((By.ID, 'caseNumberTxt')))
        human_type(case_input, formatted_docket)
        # Click submit
        time.sleep(1)
        btn = driver.find_element(By.ID, 'search')      
        driver.execute_script("arguments[0].click();", btn)
        if element_exists_id(driver,"CaseGrid"):
            not_found = driver.find_element(By.XPATH, '//*[@id="CaseGrid"]/tbody/tr/td').text
            empty_request = driver.find_element(By.ID, 'MainContent_valSummary').text
            if "no records found" in not_found.lower() or "Empty Request" in empty_request:
                return 2
        return SearchResult.SUCCESS
    except TimeoutException:
        if element_exists_id(driver, 'MainContent_botME'):
            return 3

        return 1


def show_parties_seminole(driver):
    wait_and_click(driver, By.ID, 'party_pan')


