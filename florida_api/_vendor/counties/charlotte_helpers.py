import os
import sys
import time
import urllib.parse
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

from browser.browser_helpers import fetch_pdf_with_scrapling, request_url, set_download_dir

try:
    from app import log_message
except Exception:
    def log_message(msg):
        print(msg)


CHARLOTTE_URL = "https://recording.charlotteclerk.com/Search/CaseNumber/"
CHARLOTTE_CASE_INPUT_XPATH = "/html/body/div[3]/div[4]/div[2]/div/form/div[1]/div[1]/div[1]/div/input"
CHARLOTTE_SEARCH_BUTTON_XPATH = "/html/body/div[3]/div[4]/div[2]/div/form/div[2]/div[1]/button"


def navigate_to_url_charlotte(driver, case_id=None):
    """
    Step 1: Navigate to the Charlotte County Case Number Search page.
    """
    log_message(f"🌐 [Charlotte] Navigating to {CHARLOTTE_URL}...")
    request_url(driver, CHARLOTTE_URL)
    time.sleep(2)
    log_message("✅ [Charlotte] navigate_to_url_charlotte complete")
    return 0


@pysnooper.snoop()
def navigate_to_search_charlotte(driver, username=None, password=None):
    """
    Step 2: Navigate to search - already on the search page, so don't execute anything.
    """
    log_message("🔍 [Charlotte] Already on search page, no navigation needed.")
    return 0


@pysnooper.snoop()
def search_case_number_charlotte(driver, case_id):
    """
    Step 3: Enter the case number and submit search:
      1. Send case number to /html/body/div[3]/div[4]/div[2]/div/form/div[1]/div[1]/div[1]/div/input
      2. Click on /html/body/div[3]/div[4]/div[2]/div/form/div[2]/div[1]/button
    """
    case_num = str(case_id or "").strip()
    log_message(f"🔍 [Charlotte] Entering case number: '{case_num}'...")

    try:
        case_input = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.XPATH, CHARLOTTE_CASE_INPUT_XPATH))
        )
        try:
            case_input.click()
        except Exception:
            driver.execute_script("arguments[0].focus();", case_input)
        case_input.clear()
        case_input.send_keys(case_num)
        time.sleep(0.5)
    except Exception as e:
        log_message(f"❌ [Charlotte] Failed to locate case input field: {e}")
        return 1

    log_message("🔍 [Charlotte] Submitting search...")
    try:
        search_btn = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, CHARLOTTE_SEARCH_BUTTON_XPATH))
        )
        try:
            search_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", search_btn)
    except (ElementClickInterceptedException, TimeoutException):
        try:
            search_btn = driver.find_element(By.XPATH, CHARLOTTE_SEARCH_BUTTON_XPATH)
            driver.execute_script("arguments[0].click();", search_btn)
        except Exception as e:
            log_message(f"❌ [Charlotte] Failed to click search button: {e}")
            return 1

    time.sleep(2)
    log_message(f"✅ [Charlotte] Search submitted for {case_num}")
    return 0


@pysnooper.snoop()
def navigate_to_files_table_charlotte(driver):
    """
    Step 4: Navigate to files table - wait for results to load.
    """
    log_message("📂 [Charlotte] Waiting for document table to appear...")
    time.sleep(2)
    return 0


@pysnooper.snoop()
def trigger_download_charlotte(driver, row, row_index, download_mgr, before_files, matching_row=None):
    """
    Download document for Charlotte County with Scrapling direct fetch + click fallback.
    """
    down_flag = None
    attempt = 0
    set_download_dir(driver, download_mgr.download_dir)
    driver.switch_to.window(driver.window_handles[0])

    pdf_url = matching_row.get("href") if matching_row else None
    if not pdf_url:
        try:
            link_elem = row.find_element(By.XPATH, ".//a[@href]")
            href = link_elem.get_attribute("href")
            if href and not href.startswith("javascript:"):
                pdf_url = urllib.parse.urljoin(driver.current_url, href)
        except Exception:
            pass

    if pdf_url:
        try:
            saved = fetch_pdf_with_scrapling(driver, pdf_url, target_dir=download_mgr.download_dir)
            if saved:
                down_flag = download_mgr.wait_for_download_start(before_files, timeout=5)
                if down_flag:
                    return None
        except Exception as e:
            print(f"[Charlotte] Direct PDF fetch failed: {e}, falling back to click...")

    file_button = None
    try:
        file_button = row.find_element(By.XPATH, ".//a[@href] | .//button | .//input[@type='button' or @type='submit']")
    except NoSuchElementException:
        return 2

    windows_before = list(driver.window_handles)
    while attempt < 3 and not down_flag:
        try:
            driver.switch_to.window(windows_before[0])
            try:
                file_button.click()
            except ElementClickInterceptedException:
                driver.execute_script("arguments[0].click();", file_button)
            time.sleep(2)

            windows_after = [w for w in driver.window_handles if w not in windows_before]
            if windows_after:
                try:
                    driver.switch_to.window(windows_after[0])
                    popup_url = driver.current_url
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
            print(f"[Charlotte] Download attempt {attempt + 1} failed: {e}")
        attempt += 1

    return None if down_flag else 1

