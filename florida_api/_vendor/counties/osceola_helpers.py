import sys
import time
import traceback


import pysnooper
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.common.exceptions import TimeoutException

from browser.browser_helpers import (
    element_exists_xpath,
    fetch_pdf_with_scrapling,
    request_url,
    wait_and_click,
)
from download.download_monitor import set_download_dir



def trigger_download_osceola(driver,row,row_index,download_mgr,before_files,matching_row=None):
    down_flag = None
    attempt = 0
    while attempt < 3 and not down_flag:
        windows_before = list(driver.window_handles)
        try:
            driver.switch_to_window(windows_before[0])
            file_button = row.find_element(By.XPATH, f'/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table[2]/tbody/tr[1]/td[2]/div[2]/div[2]/div/div[7]/div/div/div[2]/div/div/div/table/tbody/tr[{row_index}]/td[3]/a')
            
            # Check if href is directly on button
            pdf_url = file_button.get_attribute("href") or (matching_row.get("href") if matching_row else None)
            if pdf_url and not pdf_url.startswith("javascript:"):
                fetch_pdf_with_scrapling(driver, pdf_url, target_dir=download_mgr.download_dir)
                down_flag = download_mgr.wait_for_download_start(before_files, timeout=6)
                if down_flag:
                    return None

            file_button.click()
            time.sleep(1)

            # Check if a new tab opened
            windows_after = [w for w in driver.window_handles if w not in windows_before]
            if windows_after:
                driver.switch_to_window(windows_after[-1])
                time.sleep(1)
                opened_url = driver.current_url

                try:
                    embeds = driver.find_elements(By.XPATH, "//embed[@src] | //iframe[@src] | //object[@data]")
                    for emb in embeds:
                        src = emb.get_attribute("src") or emb.get_attribute("data") or ""
                        if src and (".pdf" in src.lower() or "doc" in src.lower()):
                            opened_url = src
                            break
                except Exception:
                    pass

                # Fetch directly using Scrapling HTTP fetcher, avoiding the blue Open button entirely
                if opened_url:
                    fetch_pdf_with_scrapling(driver, opened_url, target_dir=download_mgr.download_dir)

                # Close the viewer tab
                driver.close()
                driver.switch_to_window(windows_before[0])

            down_flag = download_mgr.wait_for_download_start(before_files, timeout=6)
            if down_flag:
                return None
            attempt += 1
        except Exception as e:
            if len(driver.window_handles) > len(windows_before):
                driver.switch_to_window(driver.window_handles[-1])
                driver.close()
            driver.switch_to_window(windows_before[0])
            traceback.print_exc()
            attempt += 1



def navigate_to_url_osceola(driver,case_id):
    request_url(driver,'https://courts.osceolaclerk.com/BenchmarkWeb/Home.aspx/Search')

def navigate_to_search_osceola(driver):
    #
    wait_and_click(driver, By.XPATH, '/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table[2]/tbody/tr[1]/td[2]/div[2]/div[2]/div/div[7]/div/div/div[2]/div/div/div/table/tbody')


@pysnooper.snoop()
def search_case_number_osceola(driver,case_num):
    case_num_field = WebDriverWait(driver, 5).until(
        EC.element_to_be_clickable(
            (By.ID, 'caseNumber'))
    )
    case_num_field.send_keys(case_num)
    wait_and_click(driver, By.ID, 'searchButton')


    WebDriverWait(driver, 8).until(
        EC.presence_of_element_located(
            (By.XPATH, '/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table[2]/tbody/tr[1]/td[2]/div[2]/div[2]/div/div[7]/div/div/div[2]/div/div/div/table/tbody'))
    )

    if element_exists_xpath(driver,'/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table[2]/tbody/tr[1]/td[2]/div[2]/div[2]/div/div[7]/div/div/div[2]/div/div/div/table/tbody/tr/td/div/div[1]/div[1]/div[3]') and "0" in driver.find_element("xpath", '//*[@id="mainTableContent"]/tbody/tr/td/table/tbody/tr[2]/td[2]/table/tbody/tr/td/div/div[1]/div[1]/div[3]').text:
        return 1


def navigate_to_files_table_osceola(driver):
    time.sleep(1)
    try:
        WebDriverWait(driver, 10).until(lambda d: (
                d.execute_script("return document.readyState") == "complete"
                and "loading" not in (
                            d.execute_script("return document.body ? document.body.innerText : ''") or "").lower()
        ))
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")

    except Exception:
        pass
    pass

