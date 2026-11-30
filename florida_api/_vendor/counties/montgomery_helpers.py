"""
counties/montgomery_helpers.py
==============================
Helper functions for Montgomery County, Ohio.

Portal: https://pro.mcohio.org/

Navigation flow (up to file navigation):
  1. navigate_to_url_montgomery    – open the Montgomery County PRO portal
  2. navigate_to_search_montgomery – accept the disclaimer modal if it exists
  3. search_case_number_montgomery – enter docket number and submit search
  4. navigate_to_files_montgomery  – click the case / files tab
"""

import pysnooper
import sys
import os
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

# ── XPaths / Selectors ────────────────────────────────────────────────────────
_URL_MONTGOMERY         = "https://pro.mcohio.org/"
_XPATH_DISCLAIMER_BTN   = "/html/body/div[2]/div/div/div[3]/button[1]"
_XPATH_CASE_INPUT       = "/html/body/div[1]/div[2]/div/div[1]/div[2]/div[1]/div/div[1]/form/input[1]"
_XPATH_SUBMIT_BTN       = "/html/body/div[1]/div[2]/div/div[1]/div[2]/div[1]/div/div[1]/form/div/button[2]"
_XPATH_FILES_TAB        = "/html/body/div[1]/div[2]/div/div[2]/div[1]/table/tbody/tr[1]"

_DEFAULT_WAIT = 3


# ── Navigation functions ──────────────────────────────────────────────────────

def navigate_to_url_montgomery(driver, case_id=None) -> None:
    """Step 1 – Navigate to Montgomery County PROv3 portal landing page."""
    driver.delete_all_cookies()
    request_url(driver, _URL_MONTGOMERY)


def navigate_to_search_montgomery(driver) -> None:
    """Step 2 – Navigate to search by dismissing disclaimer modal if it exists.

    Clicks '/html/body/div[2]/div/div/div[3]/button[1]' if present;
    if it does not exist (e.g. already accepted), gracefully continues.
    """
    try:
        # Check if the disclaimer button exists and is clickable (short wait)
        disclaimer_btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_DISCLAIMER_BTN))
        )
        try:
            disclaimer_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", disclaimer_btn)
        time.sleep(1)
    except (TimeoutException, NoSuchElementException):
        # Disclaimer did not appear or was already accepted; proceed to search
        pass
    except Exception:
        pass


@pysnooper.snoop()
def search_case_number_montgomery(driver, case_num: str) -> int | None:
    """Step 3 – Enter the docket number into search form and click submit.

    Inputs docket into '/html/body/div[1]/div[2]/div/div[1]/div[2]/div[1]/div/div[1]/form/input[1]'
    and clicks submit button at '/html/body/div[1]/div[2]/div/div[1]/div[2]/div[1]/div/div[1]/form/div/button[2]'.

    Returns
    -------
    None : Success (search submitted)
    1    : Error / Timeout entering docket
    """
    docket_num = str(case_num).strip()

    try:
        input_field = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_CASE_INPUT))
        )
        input_field.clear()
        input_field.send_keys(docket_num)
    except TimeoutException:
        return 1
    except Exception:
        return 1

    try:
        submit_btn = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_SUBMIT_BTN))
        )
        try:
            submit_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", submit_btn)
    except TimeoutException:
        return 1
    except Exception:
        return 1

    time.sleep(2)
    return None



def navigate_to_files_montgomery(driver) -> None:
    """Step 4 – Navigate to files by clicking '/html/body/div[1]/div[1]/div/ul/li[3]/a'."""
    try:
        files_tab = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_FILES_TAB))
        )

        try:
            files_tab.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", files_tab)
        time.sleep(2)
    except Exception as exc:
        raise exc



def show_parties_table_montgomery(driver):
    driver.click('/html/body/div[1]/div[2]/div/div[3]/ul/li[4]/span')


def show_dockets_table_montgomery(driver):
    print(f"show_docket_table_montgomery called")
    driver.click('/html/body/div[1]/div[2]/div/div[3]/ul/li[2]/span')

    

#

def trigger_download_montgomery(driver, row, index, download_mgr, before_files, matching_row=None, max_retries=3):
    import urllib.parse
    set_download_dir(driver, download_mgr.download_dir)
    down_flag = None
    driver.switch_to.window(driver.window_handles[0])

    try:
        download_button = driver.find_element(
            By.XPATH,
            f'/html/body/div[1]/div[2]/div/div[3]/div/div[1]/div[2]/table/tbody/tr[{index}]/td/button[2]'
        )
    except NoSuchElementException:
        return 2

    pdf_url = matching_row.get("href") if matching_row else None
    if not pdf_url and download_button:
        try:
            href = download_button.get_attribute("href") or download_button.get_attribute("data-url")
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
            print(f"[Montgomery] Direct PDF fetch failed: {e}, falling back to click...")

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
            print(f"[Montgomery] Download attempt {attempt + 1} failed: {e}")
        attempt += 1

    return None if down_flag else 1
