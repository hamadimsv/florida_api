import os
import re
import time

import pysnooper
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from browser.browser_helpers import (
    element_exists_id,
    fetch_pdf_with_scrapling,
    maximize_driver,
    request_url,
    wait_and_click,
    wait_for_page_to_load,
)
from download.download_monitor import open_downloads_tab, set_download_dir


@pysnooper.snoop()
def trigger_download_miami(driver, row, row_index, download_mgr, before_files, matching_row=None):
    if row and "NonClickableTitleSearchTab noFocusOutline p-3 mt-2 bg-light" in (row.get_attribute("class") or ""):
        return 1
    print(f"matching_row :{matching_row}")
    down_flag = None
    attempt = 0
    while attempt < 5 and not down_flag:
        set_download_dir(driver, download_mgr.download_dir)
        driver.switch_to.window(driver.window_handles[0])
        try:
            button = WebDriverWait(driver, 2).until(
                EC.presence_of_element_located((By.XPATH, f'//*[@id="content"]/div/div[5]/div/div[2]/div[5]/div/div[2]/div[3]/div[{row_index}]/div[1]/div'))
            )
        except TimeoutException:
            return 2
        driver.execute_script("arguments[0].scrollIntoView();", button)
        down_flag = download_single_file_md(driver, button, download_mgr.download_dir,before_files,download_mgr)
        while len(driver.window_handles) > 1:
            driver.switch_to.window(driver.window_handles[-1])
            driver.close()
        driver.switch_to.window(driver.window_handles[0])
        if element_exists_id(driver, 'c_doc_view2_webcaptcha_CaptchaImageDiv'):
            return 2
        open_downloads_tab(driver)

def navigate_to_url_md(driver,case_id):
    request_url(driver, "https://www2.miamidadeclerk.gov/UserManagementServices")



def navigate_to_files_table_md(driver):
    driver.state = "downloading"
    docket_files = WebDriverWait(driver, 25).until(
        EC.presence_of_element_located((By.XPATH, '//*[@id="content"]/div/div[5]/div/div[2]/div[5]/div/div[1]/div'))
    )
    driver.execute_script("arguments[0].click();", docket_files)
    time.sleep(0.5)



def navigate_to_search_md(driver, username, password):
    userName_field = WebDriverWait(driver, 30).until(
        EC.presence_of_element_located((By.XPATH, '/html/body/div/div/main/form/div[2]/div[1]/div[2]/div[1]/div/input'))
    )
    password_field = WebDriverWait(driver, 30).until(
        EC.presence_of_element_located((By.XPATH, '/html/body/div/div/main/form/div[2]/div[1]/div[2]/div[2]/div/input'))
    )


    userName_field.send_keys(username)
    password_field.send_keys(password)
    wait_and_click(driver, By.XPATH, '/html/body/div/div/main/form/div[2]/div[1]/div[2]/div[4]/button')

    time.sleep(1)
    driver.get("https://www2.miamidadeclerk.gov/ocs")


def parse_miami_case_id(case_str):
    """
    Extract (year, court_type, seq) from Miami case formats:
      - '2022-CA-007845' -> ('2022', 'CA', '007845')
      - '22-CA-7845'     -> ('2022', 'CA', '7845')
      - '2022-007845'    -> ('2022', 'CA', '007845')
    """
    case_str = str(case_str).strip()
    if '-' in case_str:
        parts = [p.strip() for p in case_str.split('-') if p.strip()]
        year, court_type, seq = None, None, None
        for p in parts:
            if re.fullmatch(r'(?:19\d{2}|20\d{2}|\d{2})', p) and not year:
                year = p if len(p) == 4 else f"20{p}"
            elif re.fullmatch(r'[A-Za-z]{2,3}', p) and not court_type:
                court_type = p.upper()
            elif re.fullmatch(r'\d+', p) and not seq:
                seq = p
        if year and seq:
            return year, court_type or "CA", seq

    year_match = re.search(r'\b(19\d{2}|20\d{2})\b', case_str)
    if not year_match:
        year_match = re.search(r'\b(\d{2})\b', case_str)
        year = f"20{year_match.group(1)}" if year_match else ""
    else:
        year = year_match.group(1)

    type_match = re.search(r'([A-Za-z]{2,3})', case_str)
    court_type = type_match.group(1).upper() if type_match else "CA"

    digits = re.findall(r'\d+', case_str)
    seq = next((d for d in digits if d != year and d != year[-2:]), digits[-1] if digits else "")
    return year, court_type, seq

@pysnooper.snoop()
def search_case_number_md(driver, case_id=None, court_type=None, seq=None):
    """
    Search case in Miami-Dade portal.
    Supports both pipeline call `search_case_number_md(driver, case_id)`
    and legacy `search_case_number_md(driver, year, court_type, seq)`.
    """
    if court_type is None and seq is None:
        year, court_type, seq = parse_miami_case_id(case_id)
    else:
        year = str(case_id).strip()
        court_type = str(court_type).strip().upper()
        seq = str(seq).strip()

    print(f"🔍 [Miami-Dade] Searching -> Year: '{year}', Type: '{court_type}', Seq: '{seq}'")

    while True:
        try:
            maximize_driver(driver)
            loca_case = WebDriverWait(driver, 15).until(
                EC.element_to_be_clickable((By.XPATH, '/html/body/div/div/main/div/div[3]/div[1]/div/div[2]/div[3]/div[1]/span'))
            )
            break
        except TimeoutException:
            driver.get("https://www2.miamidadeclerk.gov/ocs")

    driver.execute_script("arguments[0].click();", loca_case)
    time.sleep(1)

    select = Select(WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, 'caseCode'))))
    caseYear = Select(WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, 'caseYear'))))

    # Select Court Type
    if court_type == "CA":
        try:
            select.select_by_visible_text('CA - Circuit Civil')
        except Exception:
            select.select_by_value('CA')
    elif court_type == "CC":
        try:
            select.select_by_visible_text('CC - County Civil')
        except Exception:
            select.select_by_value('CC')
    else:
        for opt in select.options:
            if court_type in opt.text.upper() or opt.get_attribute('value') == court_type:
                select.select_by_visible_text(opt.text)
                break

    # Select Year (handles both 4-digit and 2-digit options)
    year_str = str(year)
    alt_year = year_str[-2:] if len(year_str) == 4 else f"20{year_str}"
    year_selected = False
    for y_val in (year_str, alt_year):
        try:
            caseYear.select_by_visible_text(y_val)
            year_selected = True
            break
        except Exception:
            pass

    if not year_selected:
        for opt in caseYear.options:
            if opt.text.strip() in (year_str, alt_year):
                caseYear.select_by_visible_text(opt.text)
                break

    # Enter Sequence / Case Number
    seq_input = driver.find_element(By.ID, 'caseSeq')
    seq_input.clear()
    seq_input.send_keys(seq)

    # Click Search Submit
    wait_and_click(driver, By.XPATH, '/html/body/div[1]/div/main/div/div[3]/div[2]/form/div[4]/button[1]')
    time.sleep(1)
    return 0

@pysnooper.snoop()
def download_single_file_md(driver, file_button, files_dir, before_files, download_mgr):
    windows_before = list(driver.window_handles)
    driver.execute_script("arguments[0].click();", file_button)
    time.sleep(1)

    windows_after = [w for w in driver.window_handles if w not in windows_before]
    if windows_after:
        try:
            driver.switch_to.window(windows_after[-1])
            wait_for_page_to_load(driver)
            time.sleep(0.5)

            opened_url = driver.current_url

            # Check if there is an embed or iframe with PDF src
            try:
                embeds = driver.find_elements(By.XPATH, "//embed[@src] | //iframe[@src] | //object[@data]")
                for emb in embeds:
                    src = emb.get_attribute("src") or emb.get_attribute("data") or ""
                    if src and (".pdf" in src.lower() or "doc" in src.lower()):
                        opened_url = src
                        break
            except Exception:
                pass

            # Also check if modal has a download button linking to a PDF URL
            try:
                modal_btn = driver.find_elements(
                    By.XPATH,
                    "/html/body/div/div/main/div/div/div[2]/div/div[3]/div/div/div/div/div/div[1]/div/div[2]/div[1]/div/div[3]/div[4]/div/div/button | //button[contains(text(), 'Download')]"
                )
                if modal_btn:
                    btn_onclick = modal_btn[0].get_attribute("onclick") or ""
                    url_m = re.search(r"['\"]([^'\"]+\.pdf[^'\"]*)['\"]", btn_onclick, re.I)
                    if url_m:
                        opened_url = url_m.group(1)
            except Exception:
                pass

            # Directly fetch the PDF using Scrapling's HTTP fetcher, avoiding the blue Open button
            if opened_url:
                fetch_pdf_with_scrapling(driver, opened_url, target_dir=files_dir)

            driver.close()
        except Exception as exc:
            print(f"[Miami-Dade] Exception in direct PDF fetch: {exc}")
        finally:
            driver.switch_to.window(windows_before[0])

    return download_mgr.wait_for_download_start(before_files, timeout=6)
    






