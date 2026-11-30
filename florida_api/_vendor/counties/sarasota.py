
import sys

from selenium.common.exceptions import NoSuchElementException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


import re
import threading
import time

#from court_repo2.court_repo.test import final_update
from browser.browser_helpers import element_exists_xpath, fetch_pdf_with_scrapling, request_url, set_download_dir


def get_thread_number():
    """Get clean thread number from thread name"""
    thread_name = threading.current_thread().name
    match = re.search(r'ThreadPoolExecutor-\d+_(\d+)', thread_name)
    return int(match.group(1)) + 1 if match else 0


    #driver, row, index, download_mgr, before_files

def trigger_download_sarasota(driver, row, row_index, download_mgr, before_files, matching_row=None):
    import urllib.parse
    attempt = 0
    down_flag = None
    set_download_dir(driver, download_mgr.download_dir)
    driver.switch_to.window(driver.window_handles[0])

    if not element_exists_xpath(row, "./td[6]/a"):
        return 2

    try:
        files_rows = row.find_element(By.XPATH, "./td[6]/a")
    except NoSuchElementException:
        print(f"no element in row {row_index}")
        return 1

    pdf_url = matching_row.get("href") if matching_row else None
    if not pdf_url:
        try:
            href = files_rows.get_attribute("href")
            if href and not href.startswith("javascript:"):
                pdf_url = urllib.parse.urljoin(driver.current_url, href)
        except Exception:
            pass

    # Direct fetch if URL found
    if pdf_url:
        try:
            saved = fetch_pdf_with_scrapling(driver, pdf_url, target_dir=download_mgr.download_dir)
            if saved:
                down_flag = download_mgr.wait_for_download_start(before_files, timeout=5)
                if down_flag:
                    return None
        except Exception as e:
            print(f"[Sarasota] Direct PDF fetch failed: {e}, falling back to click...")

    windows_before = list(driver.window_handles)
    while attempt < 3 and not down_flag:
        try:
            driver.switch_to.window(windows_before[0])
            files_rows.click()
            time.sleep(1.5)

            # Dismiss any alert that appeared after the click
            try:
                alert = driver.switch_to.alert
                alert.accept()
            except Exception:
                pass  # No alert present, continue normally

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
        except NoSuchElementException:
            print(f"no element in row {row_index}")
            return 1
        except Exception as e:
            print(f"[Sarasota] Download attempt {attempt + 1} failed: {e}")
        attempt += 1

    return None if down_flag else 1

def search_case_number_sarasota(driver,case_id):
    try:
        case_number_input = WebDriverWait(driver, 51).until(
            EC.presence_of_element_located((By.ID, 'ctl00_cphBody_tbCaseNumber'))
        )
        case_number_input.send_keys(case_id)
        #ctl00_cphBody_bSearch
        WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.ID, 'ctl00_cphBody_bSearch'))
        ).click()
        #No records to display.

    except Exception:
        return 1


def navigate_to_search_sarasota(driver):
    #
    WebDriverWait(driver, 5).until(
        EC.element_to_be_clickable((By.ID, 'cphBody_bAgree'))
    ).click()

    driver.get("https://secure.sarasotaclerk.com/Search.aspx")




def navigate_to_url_sarasota(driver,case_id):
    request_url(driver, "https://secure.sarasotaclerk.com/AnonLanding.aspx")


def navigate_to_files_table_sarasota(driver):
    WebDriverWait(driver, 5).until(
        EC.element_to_be_clickable((By.XPATH, '//*[@id="ctl00_cphBody_rgCaseList_ctl00__0"]/td[1]/a'))
    ).click()


