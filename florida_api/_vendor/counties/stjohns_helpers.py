import os
import sys
import time

import pysnooper

# Ensure project root is in sys.path for standalone script execution
_current_dir = os.path.dirname(os.path.abspath(__file__))
_project_root = os.path.abspath(os.path.join(_current_dir, ".."))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from browser.browser_helpers import fetch_pdf_with_scrapling, request_url, set_download_dir
from browser.captcha import hcaptcha_solver

try:
    from app import log_message
except Exception:
    def log_message(msg):
        print(msg)


STJOHNS_SEARCH_URL = "https://apps.stjohnsclerk.com/Benchmark/Home.aspx/Search"
STJOHNS_SEARCH_TAB_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[1]/div/div[2]"
STJOHNS_SUB_TAB_XPATH = "/html/body/div[1]/div[1]/form[2]/div[1]/ul/li[2]"
STJOHNS_DOCKET_INPUT_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[1]/div/div[2]/input[2]"
STJOHNS_SEARCH_BUTTON_XPATH = "/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[4]/form/button"
STJOHNS_HCAPTCHA_SITEKEY = "53a34568-fd9e-4e09-b1ae-39f2df80c319"


def navigate_to_url_stjohns(driver, case_id=None):
    """
    Step 1: Navigate to the St. Johns County Benchmark search portal.
    """
    log_message(f"🌐 [St. Johns] Navigating to {STJOHNS_SEARCH_URL}...")
    request_url(driver, STJOHNS_SEARCH_URL)
    log_message("✅ [St. Johns] navigate_to_url_stjohns complete")
    return 0


@pysnooper.snoop()
def navigate_to_search_stjohns(driver, username=None, password=None):
    """
    Step 2: Navigate to search in St. Johns county portal:
      1. Click on /html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[1]/div/div[2]
      2. Click on /html/body/div[1]/div[1]/form[2]/div[1]/ul/li[2]
    """
    log_message("🔍 [St. Johns] Clicking search navigation element...")
    try:
        tab_elem = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.XPATH, STJOHNS_SEARCH_TAB_XPATH))
        )
        try:
            tab_elem.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", tab_elem)
    except (ElementClickInterceptedException, TimeoutException):
        tab_elem = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.XPATH, STJOHNS_SEARCH_TAB_XPATH))
        )
        driver.execute_script("arguments[0].click();", tab_elem)

    time.sleep(1.5)

    log_message("🔍 [St. Johns] Clicking second search tab...")
    try:
        sub_tab = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, STJOHNS_SUB_TAB_XPATH))
        )
        try:
            sub_tab.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", sub_tab)
    except TimeoutException:
        try:
            sub_tab = driver.find_element(By.XPATH, STJOHNS_SUB_TAB_XPATH)
            driver.execute_script("arguments[0].click();", sub_tab)
        except Exception:
            log_message("ℹ️ [St. Johns] Second tab not required / not found, proceeding...")

    time.sleep(2)
    log_message("✅ [St. Johns] navigate_to_search_stjohns complete")
    return 0


def _inject_hcaptcha_response(driver, token):
    """
    Injects the solved hCaptcha token into elements with attribute 'data-hcaptcha-widget-id'
    as attribute 'data-hcaptcha-response' (as requested), as well as standard hidden inputs.
    """
    script = """
    var token = arguments[0];
    
    // 1. Send the token as attribute 'data-hcaptcha-response' to elements that have attribute 'data-hcaptcha-widget-id'
    var widgetElems = document.querySelectorAll('[data-hcaptcha-widget-id]');
    for (var i = 0; i < widgetElems.length; i++) {
        widgetElems[i].setAttribute('data-hcaptcha-response', token);
    }
    
    // 2. Set value and innerHTML on g-recaptcha-response element(s)
    var gElems = document.getElementsByName('g-recaptcha-response');
    for (var i = 0; i < gElems.length; i++) {
        gElems[i].innerHTML = token;
        gElems[i].value = token;
    }
    
    // 3. Set value on h-captcha-response element(s)
    var hElems = document.getElementsByName('h-captcha-response');
    for (var j = 0; j < hElems.length; j++) {
        hElems[j].innerHTML = token;
        hElems[j].value = token;
    }
    
    // 4. Set data-hcaptcha-response attribute on relevant elements and body
    var targets = document.querySelectorAll('[data-hcaptcha-response], iframe[src*="hcaptcha"], div[class*="h-captcha"], [data-sitekey]');
    for (var k = 0; k < targets.length; k++) {
        targets[k].setAttribute('data-hcaptcha-response', token);
    }
    document.body.setAttribute('data-hcaptcha-response', token);
    """
    driver.execute_script(script, token)


@pysnooper.snoop()
def search_case_number_stjohns(driver, case_id):
    """
    Step 3: Enter docket number, solve hCaptcha via 2captcha, send token as attribute
    'data-hcaptcha-response' to element that has attribute 'data-hcaptcha-widget-id',
    and submit search.
    """
    docket_number = str(case_id).strip()
    log_message(f"🔍 [St. Johns] Searching docket number: '{docket_number}'...")

    # Enter docket number into the input field
    docket_input = WebDriverWait(driver, 30).until(
        EC.presence_of_element_located((By.XPATH, STJOHNS_DOCKET_INPUT_XPATH))
    )
    try:
        docket_input.click()
    except Exception:
        driver.execute_script("arguments[0].focus();", docket_input)
    docket_input.clear()
    docket_input.send_keys(docket_number)
    time.sleep(0.5)

    # Solve hCaptcha using 2captcha
    current_url = driver.current_url or STJOHNS_SEARCH_URL
    log_message(f"🤖 [St. Johns] Solving hCaptcha with sitekey: {STJOHNS_HCAPTCHA_SITEKEY}...")
    token = hcaptcha_solver(driver, STJOHNS_HCAPTCHA_SITEKEY, current_url)

    if not token:
        log_message("⚠️ [St. Johns] Failed to solve hCaptcha (returned empty token) — triggering retry")
        return 1

    log_message("✅ [St. Johns] hCaptcha solved. Injecting response token...")
    _inject_hcaptcha_response(driver, token)
    time.sleep(0.5)

    # Click on search button
    log_message("🔍 [St. Johns] Submitting search...")
    try:
        search_btn = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, STJOHNS_SEARCH_BUTTON_XPATH))
        )
        search_btn.click()
    except (ElementClickInterceptedException, TimeoutException):
        search_btn = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.XPATH, STJOHNS_SEARCH_BUTTON_XPATH))
        )
        driver.execute_script("arguments[0].click();", search_btn)

    time.sleep(1)
    log_message(f"✅ [St. Johns] Search submitted for {docket_number}")
    return 0


def navigate_to_files_table_stjohns(driver):
    """
    Step 4: No navigation needed for files in St. Johns county.
    """
    return 0


@pysnooper.snoop()
def trigger_download_stjohns(driver, row, row_index, download_mgr, before_files, matching_row=None):
    """
    Download a single document from St. Johns County Benchmark docket table.
    """
    import urllib.parse
    down_flag = None
    attempt = 0
    set_download_dir(driver, download_mgr.download_dir)
    driver.switch_to.window(driver.window_handles[0])

    file_button = None
    try:
        file_button = row.find_element(
            By.XPATH,
            f'/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table[2]/tbody/tr[1]/td[2]/div[2]/div[2]/div/div[5]/div/div/div[2]/div/div/div/table/tbody/tr[{row_index}]/td[2]/a'
        )
    except NoSuchElementException:
        if row and hasattr(row, "find_element"):
            try:
                file_button = row.find_element(By.XPATH, ".//td[2]//a | .//a[@href] | .//button")
            except Exception:
                pass
        if not file_button:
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
            print(f"[St. Johns] Direct PDF fetch failed: {e}, falling back to click...")

    windows_before = list(driver.window_handles)
    while attempt < 3 and not down_flag:
        try:
            driver.switch_to.window(windows_before[0])
            try:
                file_button.click()
            except ElementClickInterceptedException:
                driver.execute_script("arguments[0].click();", file_button)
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
            print(f"[St. Johns] Download attempt {attempt + 1} failed: {e}")
        attempt += 1

    return None if down_flag else 1


if __name__ == "__main__":
    print(sys.path)
    from seleniumbase import Driver

    driver = Driver(uc=True)

    navigate_to_url_stjohns(driver)
    navigate_to_search_stjohns(driver)
    search_case_number_stjohns(driver, "CA25-0351")
    time.sleep(100)
