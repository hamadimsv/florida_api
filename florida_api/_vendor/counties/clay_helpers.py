import os
import sys
import time
from pathlib import Path
import requests

import pysnooper
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

sys.path.append(str(Path(__file__).parent.parent))
from browser.browser_helpers import fetch_pdf_with_scrapling, request_url, set_download_dir
from browser.captcha import captcha_solver
from config import settings

try:
    from app import log_message
except Exception:
    def log_message(msg):
        print(msg)


CLAY_SEARCH_URL = "https://inquiry.clayclerk.com/Home.aspx/Search"
CLAY_EMAIL_XPATH = "/html/body/div[3]/table/tbody/tr/td[1]/div/table/tbody/tr/td[1]/div/table/tbody/tr[2]/td/div[1]/div[4]/div/div[1]/input"
CLAY_PASSWORD_XPATH = "/html/body/div[3]/table/tbody/tr/td[1]/div/table/tbody/tr/td[1]/div/table/tbody/tr[2]/td/div[1]/div[4]/div/div[3]/input"
CLAY_SEARCH_LABEL_XPATH = "/html/body/div[3]/table/tbody/tr/td[1]/div/table/tbody/tr/td[1]/div/table/tbody/tr[2]/td/div[1]/div[4]/a"
CLAY_DOCKET_INPUT_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[1]/div/div[3]/label"
CLAY_SEARCH_BUTTON_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[4]/form/button"
CLAY_DOCKET_INPUT_XPATH_2 = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[1]/div/div[3]/input[2]"

CLAY_RECAPTCHA_SITEKEY = "6LeROccUAAAAADySqYAbfe2ERpoJIRCyaytlgpon"
TWOCAPTCHA_FALLBACK_KEY = os.getenv("TWOCAPTCHA_API_KEY", "")


def _check_recaptcha_token_element(driver):
    """
    Check if an element with 'g-recaptcha-response' exists and doesn't have a value.
    Returns the empty WebElement if found, else None.
    """
    try:
        elements = driver.find_elements(
            By.XPATH,
            "//*[@id='g-recaptcha-response' or @name='g-recaptcha-response' or contains(@id, 'g-recaptcha-response') or contains(@name, 'g-recaptcha-response') or contains(@class, 'g-recaptcha-response')]"
        )
        for el in elements:
            val = el.get_attribute("value") or ""
            if not val.strip():
                return el
    except Exception as e:
        print(f"[Clay] _check_recaptcha_token_element error: {e}")
    return None


@pysnooper.snoop()
def _solve_clay_recaptcha(driver, page_url):
    """Solve Google reCAPTCHA via 2Captcha (SDK or HTTP fallback)."""
    sitekey = CLAY_RECAPTCHA_SITEKEY
    api_key = getattr(settings, "apikey_2captcha", None) or os.getenv("TWOCAPTCHA_API_KEY") or TWOCAPTCHA_FALLBACK_KEY
    log_message(f"🤖 [Clay] Solving Google reCAPTCHA (sitekey: {sitekey})...")

    token = None
    try:
        token = captcha_solver(driver, sitekey, page_url, timeout=120)
    except Exception as e:
        log_message(f"⚠️ [Clay] captcha_solver wrapper error: {e}")

    if not token:
        try:
            payload = {
                "key": api_key,
                "method": "userrecaptcha",
                "googlekey": sitekey,
                "pageurl": page_url,
                "json": 1,
            }
            resp = requests.post("https://2captcha.com/in.php", data=payload, timeout=20).json()
            task_id = resp.get("request")
            if task_id:
                log_message(f"🤖 [Clay] Direct 2Captcha task submitted: {task_id}")
                for _ in range(60):
                    time.sleep(2)
                    res = requests.get(
                        f"https://2captcha.com/res.php?key={api_key}&action=get&json=1&id={task_id}",
                        timeout=10,
                    ).json()
                    status = res.get("request")
                    if status == "CAPCHA_NOT_READY":
                        continue
                    elif "ERROR" in str(status):
                        log_message(f"❌ [Clay] 2Captcha error: {status}")
                        break
                    else:
                        token = status
                        break
        except Exception as http_err:
            log_message(f"❌ [Clay] Direct 2Captcha HTTP error: {http_err}")

    return token


@pysnooper.snoop()
def _handle_clay_recaptcha_if_present(driver):
    """
    Check if 'g-recaptcha-response' element exists without a value.
    If found, solves Google reCAPTCHA and sends token to that element.
    """
    empty_el = _check_recaptcha_token_element(driver)
    if not empty_el:
        log_message("ℹ️ [Clay] No empty 'g-recaptcha-response' element found, skipping captcha solve.")
        return False

    log_message("🤖 [Clay] Empty 'g-recaptcha-response' element detected! Solving Google reCAPTCHA...")
    token = _solve_clay_recaptcha(driver, driver.current_url or CLAY_SEARCH_URL)
    if not token:
        log_message("❌ [Clay] Failed to solve Google reCAPTCHA (received empty token)")
        return False

    # Send token directly to the empty 'g-recaptcha-response' element
    try:
        driver.execute_script("""
            var el = arguments[0];
            var tok = arguments[1];
            el.value = tok;
            el.innerHTML = tok;
            el.setAttribute('value', tok);
            try {
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            } catch(e) {}
        """, empty_el, token)
        log_message("✅ [Clay] reCAPTCHA token successfully sent to 'g-recaptcha-response' element")
    except Exception as e:
        log_message(f"❌ [Clay] Failed to send token to element: {e}")
        return False

    # Also update g-recaptcha-response if present
    try:
        driver.execute_script("""
            var g = document.getElementsByName('g-recaptcha-response');
            for (var i = 0; i < g.length; i++) {
                g[i].value = arguments[0];
                g[i].innerHTML = arguments[0];
            }
        """, token)
    except Exception:
        pass

    time.sleep(1)
    return True


def navigate_to_url_clay(driver, case_id=None):
    """
    Step 1: Navigate to the Clay county Benchmark search portal.
    """
    log_message(f"🌐 [Clay] Navigating to {CLAY_SEARCH_URL}...")
    request_url(driver, CLAY_SEARCH_URL)
    log_message("✅ [Clay] navigate_to_url_clay complete")
    return 0


@pysnooper.snoop()
def navigate_to_search_clay(driver, username=None, password=None):
    """
    Step 2: Login to Clay county portal and select the search mode.
    After navigating to search, checks for reCAPTCHA element 'g-recaptcha-response'
    and solves it if present.
    """
    email = username or os.getenv("CLAY_CLERK_USER", "")
    pwd = password or os.getenv("CLAY_CLERK_PASS", "")

    log_message("🔑 [Clay] Entering login credentials...")

    # Wait for email input and enter email
    email_elem = WebDriverWait(driver, 30).until(
        EC.presence_of_element_located((By.XPATH, CLAY_EMAIL_XPATH))
    )
    email_elem.clear()
    email_elem.send_keys(email)

    # Wait for password input and enter password
    pwd_elem = WebDriverWait(driver, 30).until(
        EC.presence_of_element_located((By.XPATH, CLAY_PASSWORD_XPATH))
    )
    pwd_elem.clear()
    pwd_elem.send_keys(pwd)

    # Click on the search label
    log_message("🔍 [Clay] Clicking search label...")
    try:
        label_elem = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, CLAY_SEARCH_LABEL_XPATH))
        )
        label_elem.click()
    except (ElementClickInterceptedException, TimeoutException):
        label_elem = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.XPATH, CLAY_SEARCH_LABEL_XPATH))
        )
        driver.execute_script("arguments[0].click();", label_elem)

    time.sleep(5)

    # Check and solve reCAPTCHA if 'g-recaptcha-response' element exists
    time.sleep(30)
    _handle_clay_recaptcha_if_present(driver)

    log_message("✅ [Clay] navigate_to_search_clay complete")
    return 0


@pysnooper.snoop()
def search_case_number_clay(driver, case_id):
    """
    Step 3: Enter docket number and submit case search.
    """
    docket_number = str(case_id).strip()
    log_message(f"🔍 [Clay] Searching docket number: '{docket_number}'...")

    # Safety check: solve reCAPTCHA if it appeared or is still pending
    _handle_clay_recaptcha_if_present(driver)

    # Enter docket number into the input field
    docket_input = WebDriverWait(driver, 30).until(
        EC.presence_of_element_located((By.XPATH, CLAY_DOCKET_INPUT_XPATH))
    )
    docket_input.click()
    docket_input2 = driver.find_element(By.XPATH, CLAY_DOCKET_INPUT_XPATH_2)
    docket_input2.clear()
    docket_input2.send_keys(docket_number)

    time.sleep(0.5)

    # Click on search button
    try:
        search_btn = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, CLAY_SEARCH_BUTTON_XPATH))
        )
        search_btn.click()
    except (ElementClickInterceptedException, TimeoutException):
        search_btn = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.XPATH, CLAY_SEARCH_BUTTON_XPATH))
        )
        driver.execute_script("arguments[0].click();", search_btn)

    time.sleep(1)
    log_message(f"✅ [Clay] Search submitted for {docket_number}")
    return 0


def navigate_to_files_table_clay(driver):
    """
    Step 4: No navigation needed for files in Clay county.
    """
    return 0


@pysnooper.snoop()
def trigger_download_clay(driver, row, row_index, download_mgr, before_files, matching_row=None):
    import urllib.parse
    down_flag = None
    attempt = 0
    set_download_dir(driver, download_mgr.download_dir)
    driver.switch_to.window(driver.window_handles[0])

    try:
        file_button = row.find_element(
            By.XPATH,
            f'/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table[2]/tbody/tr[1]/td[2]/div[2]/div[2]/div/div[5]/div/div/div[2]/div/div/div/table/tbody/tr[{row_index}]/td[2]/a'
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
            print(f"[Clay] Direct PDF fetch failed: {e}, falling back to click...")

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
            print(f"[Clay] Download attempt {attempt + 1} failed: {e}")
        attempt += 1

    return None if down_flag else 1
