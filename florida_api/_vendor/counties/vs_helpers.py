import os
import re
import time
import traceback
import urllib.parse
import pysnooper
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from browser.browser_helpers import *
from download.download_monitor import *


def extract_doc_url(element, base_url="https://ccms.clerk.org/viewDocument.aspx?v1="):
    """
    Extract document ID from onclick attribute and build download URL.
    Returns None if no document ID is present.
    """
    try:
        onclick = element.get_attribute('onclick')
        if not onclick:
            return None

        match = re.search(r"viewDocNoQueryString\('([^']+)'", onclick)
        match2 = re.search(r"viewDialog\('([^']+)'", onclick)

        if match:
            doc_id = match.group(1)
            full_url = f"{base_url}{doc_id}"
            print(f"[Volusia] Extracted doc ID from onclick: {doc_id} -> {full_url}")
            return full_url
        elif match2:
            doc_id = match2.group(1)
            full_url = f"{base_url}{doc_id}"
            print(f"[Volusia] Extracted doc ID from onclick: {doc_id} -> {full_url}")
            return full_url
        return None
    except Exception:
        return None


def navigate_to_url_vs(driver, case_id):
    request_url(driver, "https://ccms.clerk.org")


@pysnooper.snoop()
def navigate_to_files_table_vs(driver):
    try:
        portential_error = driver.find_element('xpath', '//*[@id="DivMain"]/div[2]/table/tbody/tr/td/div/div[1]/div')
        if "request" in portential_error.text.lower():
            return 1
        case1 = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, 'CaseNum'))
        )
        case_href = case1.get_attribute('href')
        print(f"case1.get_attribute('href') : {case_href}")
        target_case_url = urllib.parse.urljoin("https://ccms.clerk.org/", case_href)
        driver.get(target_case_url)

        wait_and_click(driver, By.ID, '__tab_docket')
    except:
        if element_exists_id(driver, 'Label2'):
            return 2


def trigger_download_vs(driver, docket_eg, row_index, download_mgr, before_files, matching_row=None):
    """
    Triggers download for Volusia County docket records (ccms.clerk.org).
    Handles:
      1. Real HTTP document URLs (e.g. Official Records https://app02.clerk.org/...)
      2. Document URLs embedded in onclick (viewDocNoQueryString / viewDialog)
      3. ASP.NET postbacks (javascript:__doPostBack('...selectVB','')) via button click / script execution
    """
    driver.switch_to.window(driver.window_handles[0])
    switch_to_window_by_url_prefix(driver, "https://ccms.clerk.org/caseCM")
    set_download_dir(driver, download_mgr.download_dir)

    raw_href = (matching_row.get("href") or "").strip() if matching_row else ""

    # 1. Locate the download button/link in the row or page
    button = None
    if docket_eg:
        # Try finding by exact matching href
        if raw_href:
            try:
                button = docket_eg.find_element(By.XPATH, f'.//a[@href="{raw_href}"]')
            except Exception:
                pass
        # Try finding by selectVB (id, name, or href)
        if not button:
            try:
                button = docket_eg.find_element(By.XPATH, ".//*[contains(@id, 'selectVB') or contains(@name, 'selectVB') or contains(@href, 'selectVB')]")
            except Exception:
                pass
        # Try finding any link with __doPostBack
        if not button:
            try:
                button = docket_eg.find_element(By.XPATH, ".//a[contains(@href, '__doPostBack')]")
            except Exception:
                pass
        # Try finding any anchor/button/input in cell 5
        if not button:
            try:
                button = docket_eg.find_element(By.XPATH, ".//td[5]//a | .//td[5]//input | .//td[5]//button")
            except Exception:
                pass

    # Fallback to driver-level table search if not found on docket_eg
    if not button:
        for xpath_candidate in [
            f'//*[@id="GridDocket"]/tbody/tr[{row_index+1}]/td[5]//*[self::a or self::input or self::button]',
            f'//*[@id="GridDocket"]/tbody/tr[{row_index}]/td[5]//*[self::a or self::input or self::button]',
            f'//a[contains(@href, "ctl{row_index:02d}$selectVB") or contains(@href, "ctl{row_index-1:02d}$selectVB")]',
            f'//a[contains(@id, "ctl{row_index:02d}_selectVB") or contains(@id, "ctl{row_index-1:02d}_selectVB")]',
        ]:
            try:
                button = driver.find_element(By.XPATH, xpath_candidate)
                if button:
                    break
            except Exception:
                pass

    # 2. Check if a direct HTTP URL is available (NEVER treat javascript:... as an HTTP URL)
    doc_url = None

    # Check onclick on button
    if button:
        try:
            doc_url = extract_doc_url(button)
        except Exception:
            pass

    # Check href on button or matching_row (only if real HTTP URL)
    if not doc_url:
        btn_href = ""
        if button:
            try:
                btn_href = (button.get_attribute("href") or "").strip()
            except Exception:
                pass
        candidate_href = raw_href if (raw_href and not raw_href.startswith("javascript:")) else btn_href
        if candidate_href and not candidate_href.startswith("javascript:"):
            doc_url = urllib.parse.urljoin(driver.current_url, candidate_href)

    # 3. If a direct HTTP URL was found, fetch it directly
    if doc_url and doc_url.startswith("http"):
        print(f"[Volusia] Direct document URL found: {doc_url}")
        try:
            saved = fetch_pdf_with_scrapling(driver, doc_url, target_dir=download_mgr.download_dir)
            if saved:
                down_flag = download_mgr.wait_for_download_start(before_files, timeout=5)
                if down_flag:
                    return None
        except Exception as e:
            print(f"[Volusia] Direct fetch failed: {e}, falling back to tab navigation...")

        # Tab navigation fallback for direct URL
        windows_before = list(driver.window_handles)
        create_new_tab(driver)
        time.sleep(0.5)
        new_handles = [w for w in driver.window_handles if w not in windows_before]
        if new_handles:
            try:
                driver.switch_to.window(new_handles[0])
                request_url(driver, doc_url)
                time.sleep(1.5)
                target_url = driver.current_url
                if target_url and not target_url.startswith("about:") and not target_url.startswith("chrome:"):
                    fetch_pdf_with_scrapling(driver, target_url, target_dir=download_mgr.download_dir)
            finally:
                _cleanup_windows(driver, windows_before[0])

            down_flag = download_mgr.wait_for_download_start(before_files, timeout=5)
            if down_flag:
                return None

    # 4. If NO direct HTTP URL (e.g. javascript:__doPostBack), trigger the postback / click on the page!
    print(f"[Volusia] Triggering ASP.NET postback / click for row {row_index}...")
    attempt = 0
    while attempt < 3:
        windows_before = list(driver.window_handles)
        switch_to_window_by_url_prefix(driver, "https://ccms.clerk.org/caseCM")

        if button:
            try:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", button)
                time.sleep(0.2)
            except Exception:
                pass
            try:
                button.click()
            except Exception:
                driver.execute_script("arguments[0].click();", button)
        elif raw_href.startswith("javascript:"):
            js_code = raw_href[len("javascript:"):].strip()
            driver.execute_script(js_code)
        else:
            print(f"[Volusia] No button or postback script found for row {row_index}")
            return 1

        # Check for immediate download start
        down_flag = download_mgr.wait_for_download_start(before_files, timeout=4)
        if down_flag:
            return None

        # Check if an alert was triggered
        try:
            alert = driver.switch_to.alert
            alert.accept()
        except Exception:
            pass

        # Check if a new tab / popup window was opened by the postback
        new_window = wait_for_new_window(driver, windows_before, timeout=5.0)
        if new_window:
            try:
                driver.switch_to.window(new_window)
                time.sleep(1.0)
                popup_url = driver.current_url
                print(f"[Volusia] Popup window opened: {popup_url}")
                if popup_url and not popup_url.startswith("about:") and not popup_url.startswith("chrome:"):
                    fetch_pdf_with_scrapling(driver, popup_url, target_dir=download_mgr.download_dir)
                try:
                    embed = driver.find_element(By.XPATH, "//embed[@src] | //iframe[@src]")
                    embed_src = embed.get_attribute("src")
                    if embed_src and not embed_src.startswith("about:"):
                        fetch_pdf_with_scrapling(driver, embed_src, target_dir=download_mgr.download_dir)
                except Exception:
                    pass
            finally:
                _cleanup_windows(driver, windows_before[0])

            down_flag = download_mgr.wait_for_download_start(before_files, timeout=4)
            if down_flag:
                return None

        # Check if an iframe was inserted into the current page
        try:
            iframes = driver.find_elements(By.XPATH, "//iframe[contains(@src, 'viewDocument') or contains(@src, '.pdf') or contains(@src, 'Default.aspx')]")
            for ifr in iframes:
                src = ifr.get_attribute("src")
                if src and not src.startswith("about:"):
                    fetch_pdf_with_scrapling(driver, src, target_dir=download_mgr.download_dir)
                    down_flag = download_mgr.wait_for_download_start(before_files, timeout=3)
                    if down_flag:
                        return None
        except Exception:
            pass

        # Final check for download
        down_flag = download_mgr.wait_for_download_start(before_files, timeout=3)
        if down_flag:
            return None

        attempt += 1

    return 1


def navigate_to_search_vs(driver):
    if element_exists_xpath(driver, '//*[@id="DivMain"]/div[2]/table/tbody/tr/td/div'):
        if "critical error" in driver.find_element('xpath', '//*[@id="DivMain"]/div[2]/table/tbody/tr/td/div').text.lower():
            return 1
    wait_and_click(driver, By.ID, 'Content1_button_accept')
    WebDriverWait(driver, 15).until(
        EC.element_to_be_clickable((By.ID, 'Content1_CaseNum'))
    )


def search_case_number_vs(driver, case_number):
    input_case = WebDriverWait(driver, 15).until(
        EC.element_to_be_clickable((By.ID, 'Content1_CaseNum'))
    )
    input_case.send_keys(case_number)
    wait_and_click(driver, By.ID, 'Content1_lb_submit')


def show_parties_vs(driver):
    wait_and_click(driver, By.ID, '__tab_parties')


def show_dockets_vs(driver):
    wait_and_click(driver, By.ID, '__tab_docket')

