
import os
import sys

from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    NoSuchWindowException,
    TimeoutException,
    WebDriverException,
)
import requests
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

import time
import traceback

import pysnooper

from app import log_message
from browser.browser_helpers import (
    _cleanup_windows,
    element_exists_id,
    fetch_pdf_with_scrapling,
    refresh_url,
    request_url,
    request_url_with_timeout,
    wait_and_click,
    wait_for_new_window,
)
from browser.captcha import turnstile_solver
from download.download_monitor import open_downloads_tab, set_download_dir
from download.DownloadManager import DownloadManager
from download.scanners import KEYWORDS_TO_PRUNE, prune_older_keyword_duplicates
from utils.formatting import parse_date_safe, sanitize_filename


def navigate_to_search_bw(driver):
    log_message("🔍 [Broward] navigate_to_search_bw: Starting...")
    try:
        # Make sure we're on a valid window before doing anything
        current_handle = driver.current_window_handle  # will raise if window is gone
    except NoSuchWindowException:
        log_message("⚠️ [Broward] Window was lost before navigation, switching to available handle...")
        available = driver.window_handles
        if not available:
            log_message("❌ [Broward] No windows left, browser likely crashed")
            return 1
        driver.switch_to.window(available[-1])

    try:
        case_number = WebDriverWait(driver, 20).until(
            EC.presence_of_element_located(
                ("xpath", '//*[@id="myTabStandard"]/div/div/ul/li[3]/a'))
        )
        case_number.click()
        log_message("🔍 [Broward] Clicked search tab, solving captcha...")
        captcha_flag = solve_captcha_bw(driver)
        if captcha_flag:
            log_message("⚠️ [Broward] Captcha solve returned flag 1 (failed/timeout)")
            return 1
        log_message("✅ [Broward] navigate_to_search_bw complete")

    except NoSuchWindowException:
        log_message("⚠️ [Broward] Window closed during navigation, attempting recovery...")
        available = driver.window_handles
        if available:
            driver.switch_to.window(available[-1])
            return 1  # Signal caller to retry
        return 1


@pysnooper.snoop()
def trigger_download_bw(driver, row, index, download_mgr, before_files, matching_row=None):
    import urllib.parse
    down_flag = None
    attempt = 0
    main_window = driver.window_handles[0]

    while attempt < 3 and not down_flag:
        set_download_dir(driver, download_mgr.download_dir)
        driver.switch_to.window(main_window)

        # 1. Locate file button
        try:
            file_button = row.find_element(By.TAG_NAME, 'button')
        except NoSuchElementException:
            return 2

        # 2. Record open windows before click
        windows_before = list(driver.window_handles)

        # 3. Click download button (opens viewer window)
        driver.execute_script("arguments[0].click();", file_button)

        # 4. Switch to new viewer window
        viewer_window = wait_for_new_window(driver, windows_before, timeout=8.0)
        if not viewer_window:
            attempt += 1
            continue
        driver.switch_to.window(viewer_window)

        try:
            # 5. Click corner "view all" button to prepare full PDF
            _click_broward_corner_button(driver)

            # 6. Extract direct download URL & fetch with Scrapling (avoids Chromium PDF viewer)
            download_url = _get_broward_download_link(driver)
            if download_url:
                target_url = urllib.parse.urljoin(driver.current_url, download_url)
                saved = fetch_pdf_with_scrapling(
                    driver, target_url, target_dir=download_mgr.download_dir
                )
                if saved:
                    down_flag = True
        except Exception as e:
            print(f"[Broward] Error in download attempt {attempt + 1}: {e}")
        finally:
            _cleanup_windows(driver, main_window)

        if down_flag:
            return None
        attempt += 1

    return None if down_flag else 1










def search_case_number_bw(driver,case_id):

    case_number_input=WebDriverWait(driver, 30).until(
        EC.element_to_be_clickable(
            (By.ID, 'CaseNumber'))
    )
    case_number_input.clear()
    #
    case_number_input.send_keys(case_id)
    while element_exists_id(driver,'CaseNumberSearchResults'):
        print("clicking on search")
        driver.set_window_size(1000, 1000)
        wait_and_click(driver,By.XPATH,'//*[@id="CaseNumberSearchResults"]')


def solve_captcha_bw(driver):
    log_message("🤖 [Broward] solve_captcha_bw: Waiting for captcha iframe...")
    API_KEY = os.getenv("TWOCAPTCHA_API_KEY", "")  # Your 2Captcha API Key
    SITE_URL = "https://www.browardclerk.org/Web2"  # Target page URL
    SITEKEY = "0x4AAAAAAD3XKK8DxzWwYii7"  # Target page's Turnstile sitekey
    data = {
    "key": API_KEY,
    "method": "turnstile",
    "sitekey": SITEKEY,
    "pageurl": SITE_URL,
    "json": 1
    }
    response = requests.post("https://2captcha.com/in.php", data=data)
    task_id = response.json()["request"]
    res=None
    while True:
        time.sleep(0.5)  # Check every 10 seconds
        result = requests.get(
            f"https://2captcha.com/res.php?key={API_KEY}&action=get&json=1&id={task_id}"
        ).json()
        
        if result["request"] == "CAPCHA_NOT_READY":
            continue
        elif "ERROR" in result["request"]:
            return 1
        else:
            token = result["request"]
            break

    print(f"Token obtained: {token[:50]}...")

    # 5. Inject token into page
    # Turnstile's response is typically stored in an input with name cf-turnstile-response
    driver.execute_script(
        "document.getElementsByName('cf-turnstile-response')[2].value = arguments[0];",
        token
    )
    log_message("✅ [Broward] solve_captcha_bw complete")


def navigate_to_url_bw(driver,case_id):
    log_message(f"🌐 [Broward] [{case_id}] navigate_to_url_bw: Navigating to Broward portal...")
    while True:
        try:
            request_url_with_timeout(driver, "https://www.browardclerk.org/Web2")
            log_message(f"✅ [Broward] [{case_id}] navigate_to_url_bw complete")
            break
        except WebDriverException:
            time.sleep(2)
            log_message(f"🔄 [Broward] [{case_id}] WebDriverException on URL load, refreshing...")

def navigate_to_files_table_bw(driver):
    case = WebDriverWait(driver, 20).until(
        EC.presence_of_element_located(
            (By.XPATH, '//*[@id="SearchResultsGrid"]/div[3]/span'))
    )

    if "No items" in case.text:
        return 2
    wait_and_click(driver, By.CLASS_NAME, 'bc-casedetail-viewer')



def _download_single_broward_file(driver, driver_pool, file_info, files_dir, case_id,
                                  main_window, update_case_status=None):
    """Download one file from Broward with direct Scrapling HTTP fetch"""
    import urllib.parse
    filename = file_info['filename']

    download_mgr = DownloadManager(driver, driver_pool, files_dir, case_id, "Broward", status_callback=update_case_status)
    download_mgr.update_status("Downloading", details="Checking for files")

    try:
        before_files = download_mgr.get_existing_files()
        windows_before = list(driver.window_handles)

        # Click download button (opens viewer window)
        driver.execute_script("arguments[0].click();", file_info['button'])

        viewer_window = wait_for_new_window(driver, windows_before, timeout=8.0)
        if not viewer_window:
            return False

        driver.switch_to.window(viewer_window)

        # Click corner button to prepare PDF
        _click_broward_corner_button(driver)

        # Get download link from iframe/viewer
        download_url = _get_broward_download_link(driver)
        if not download_url:
            _cleanup_windows(driver, main_window)
            return False

        target_url = urllib.parse.urljoin(driver.current_url, download_url)
        # Fetch PDF directly using Scrapling HTTP fetcher — avoids Chromium PDF viewer / blue Open button
        saved = fetch_pdf_with_scrapling(driver, target_url, target_dir=files_dir)
        _cleanup_windows(driver, main_window)

        if saved:
            new_file = download_mgr.wait_for_file_detection(before_files)
            if new_file:
                download_flag = download_mgr.rename_file(filename, case_id, report_cases, new_file=new_file)
                return not download_flag
        return False

    except Exception as e:
        print(f"[Broward] Exception in _download_single_broward_file: {e}")
        _cleanup_windows(driver, main_window)
        return False


def _click_broward_corner_button(driver, max_attempts=2):
    """Click the 'View All' corner button in Broward PDF viewer if present to load full document"""
    button_xpath = '//*[@id="rdToolBar"]/div/div/div/ul/li[1]/a/span/span/span | //a[contains(@class, "view-all") or contains(text(), "View All")]'
    try:
        button = WebDriverWait(driver, 4).until(
            EC.presence_of_element_located(("xpath", button_xpath))
        )
        button_text = (button.text or "").lower()
        if "view all" in button_text or not button_text:
            driver.execute_script("arguments[0].click();", button)
            time.sleep(1.5)
            return True
    except Exception:
        pass
    return False


def _get_broward_download_link(driver):
    """
    Extract download link from Broward PDF viewer.
    Checks iframe attributes, embedded PDF streams, and viewer location,
    avoiding the blue 'Open' button inside Chromium's internal viewer.
    """
    import urllib.parse
    base_url = driver.current_url

    # 1. Check if the viewer window itself is directly viewing a PDF
    if base_url and (".pdf" in base_url.lower() or "viewpdf" in base_url.lower() or "getpdf" in base_url.lower()):
        return base_url

    # 2. Check for pane or iframe elements in the viewer window
    candidate_selectors = [
        (By.ID, 'RAD_SPLITTER_PANE_EXT_CONTENT_pdfview'),
        (By.XPATH, "//div[@id='RAD_SPLITTER_PANE_EXT_CONTENT_pdfview']//iframe"),
        (By.XPATH, "//div[@id='RAD_SPLITTER_PANE_EXT_CONTENT_pdfview']//embed"),
        (By.XPATH, "//iframe[contains(@id, 'pdf') or contains(@name, 'pdf') or contains(@src, 'pdf')]"),
        (By.XPATH, "//iframe[@src]"),
        (By.XPATH, "//embed[@src]"),
        (By.XPATH, "//object[@data]"),
    ]

    for by, selector in candidate_selectors:
        try:
            elements = driver.find_elements(by, selector)
            for el in elements:
                src = el.get_attribute("src") or el.get_attribute("data") or el.get_attribute("href") or ""
                if src and not src.startswith("about:") and not src.startswith("javascript:"):
                    return urllib.parse.urljoin(base_url, src)
        except Exception:
            pass

    # 3. Try inspecting and switching into any iframes (e.g. RadSplitter pane or PDF viewer)
    try:
        all_iframes = driver.find_elements(By.TAG_NAME, "iframe")
        for iframe_el in all_iframes:
            try:
                iframe_src = iframe_el.get_attribute("src") or ""
                if iframe_src and (".pdf" in iframe_src.lower() or "pdf" in iframe_src.lower() or "doc" in iframe_src.lower()):
                    return urllib.parse.urljoin(base_url, iframe_src)

                # Switch into the frame to check its location or if the blue open-button is inside it
                driver.switch_to.frame(iframe_el)
                try:
                    frame_url = driver.execute_script("return window.location.href;") or driver.current_url
                    if frame_url and not frame_url.startswith("about:") and not frame_url.startswith("chrome:"):
                        if ".pdf" in frame_url.lower() or "pdf" in frame_url.lower() or "get" in frame_url.lower():
                            driver.switch_to.default_content()
                            return urllib.parse.urljoin(base_url, frame_url)

                    # Inside frame, check if open-button is present — if so, this frame's URL IS the PDF URL
                    open_btns = driver.find_elements(By.XPATH, "//*[@id='open-button'] | //button[contains(text(), 'Open')]")
                    if open_btns and frame_url and not frame_url.startswith("about:"):
                        driver.switch_to.default_content()
                        return urllib.parse.urljoin(base_url, frame_url)

                    # Check for embed/object inside the frame
                    sub_embeds = driver.find_elements(By.XPATH, "//embed[@src] | //iframe[@src] | //object[@data]")
                    for se in sub_embeds:
                        s_src = se.get_attribute("src") or se.get_attribute("data") or ""
                        if s_src and not s_src.startswith("about:"):
                            driver.switch_to.default_content()
                            return urllib.parse.urljoin(base_url, s_src)
                finally:
                    driver.switch_to.default_content()
            except Exception:
                driver.switch_to.default_content()

    except Exception as exc:
        print(f"[Broward] Exception in _get_broward_download_link: {exc}")
    finally:
        try:
            driver.switch_to.default_content()
        except Exception:
            pass

    # 4. Fallback: check current viewer window URL if not main window
    if base_url and not base_url.startswith("about:") and not base_url.endswith("/Web2"):
        return base_url

    return None





def download_files_bw(driver, case_id, files_dir):
    """Download files from Broward County with optimized performance"""
    try:
        driver.state = "downloading"
        driver.implicitly_wait(2)  # Faster element checks

        set_download_dir(driver, files_dir)

        # Get table with fallback
        files_table = _get_broward_table(driver)
        files_rows = files_table.find_elements(By.TAG_NAME, "tr")[1:]  # Skip header
        # STEP 1: Quick scan - find matching files WITHOUT opening windows

        files_to_download = _scan_broward_files(files_rows)

        #
        files_table_dispos = _get_broward_table_dispos(driver)
        files_rows_dispos = files_table_dispos.find_elements(By.TAG_NAME, "tr")  # Skip header
        files_to_download_dispos=_scan_broward_files_dispos(files_rows_dispos)

        files_to_download = files_to_download + files_to_download_dispos
        files_to_download.sort(key=lambda r: parse_date_safe(r["date"]), reverse=True)
        files_to_download = prune_older_keyword_duplicates(
            files_to_download,
            KEYWORDS_TO_PRUNE
        )

        log_message(f"📥 [Broward] [{case_id}] Files to download: {[f['filename'] for f in files_to_download]}")

        if not files_to_download:
            return


        # STEP 2: Download each matching file
        main_window = driver.current_window_handle
        successful_downloads = 0

        for idx, file_info in enumerate(files_to_download, 1):
            success = _download_single_broward_file(
                driver, file_info, files_dir, case_id,
                main_window, idx, len(files_to_download)
            )
            if success:
                successful_downloads += 1

    except TimeoutException:
        refresh_url(driver)
    except Exception as e:
        traceback.print_exc()


def _get_broward_table(driver):
    """Get files table with automatic fallback"""
    try:
        return WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.ID, 'tblEvents'))
        )
    except TimeoutException:
        # Click viewer and retry
        wait_and_click(driver, By.CLASS_NAME, 'bc-casedetail-viewer')
        time.sleep(2)
        return WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.ID, 'tblEvents'))
        )

def _get_broward_table_dispos(driver):
    """Get files table with automatic fallback"""
    try:
        return WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.ID, 'tblDispositionsCV'))
        )
    except TimeoutException:
        # Click viewer and retry
        wait_and_click(driver, By.CLASS_NAME, 'bc-casedetail-viewer')
        time.sleep(2)
        return WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.ID, 'tblDispositionsCV'))
        )



def _scan_broward_files(files_rows):
    """Scan table and return list of files to download (optimized)"""
    files_to_download = []
    #//*[@id="tblEvents"]/tbody/tr[1]/td[2]/b
    #//*[@id="tblEvents"]/tbody/tr[1]/td[3]
    #//*[@id="tblEvents"]/tbody/tr[1]/td[1]
    for i, row in enumerate(files_rows, start=1):
        try:
            # Get all cells at once (single query instead of 4)
            cells = row.find_elements(By.TAG_NAME, "td")

            if len(cells) < 3:
                continue

            # Extract data from cells (no additional XPath queries)
            date = cells[0].text.strip()
            desc_cell = cells[1]
            file_cell = row.find_element(By.ID,'docViewer')


            # Get description
            try:
                raw_desc = desc_cell.find_element(By.TAG_NAME, "b").text.strip()
            except NoSuchElementException:
                raw_desc = desc_cell.text.strip()

            # Filter by keywords
            if not _should_download_file(raw_desc):
                continue
            # Get button
            try:

                file_button = file_cell.find_element(By.TAG_NAME, 'button')
            except NoSuchElementException:
                print("NoSuchElementException")
                continue

            # Generate filename
            filename = sanitize_filename(f"{raw_desc}_{date}")

            files_to_download.append({
                'index': i,
                'filename': filename,
                'description': raw_desc,
                'date': date,
                'button': file_button
            })

        except Exception as e:
            continue

    return files_to_download


def _scan_broward_files_dispos(files_rows):
    """Scan table and return list of files to download (optimized)"""
    files_to_download = []
    #//*[@id="tblEvents"]/tbody/tr[1]/td[2]/b
    #//*[@id="tblEvents"]/tbody/tr[1]/td[3]
    #//*[@id="tblEvents"]/tbody/tr[1]/td[1]
    for i, row in enumerate(files_rows, start=1):
        try:
            # Get all cells at once (single query instead of 4)
            cells = row.find_elements(By.TAG_NAME, "td")

            if len(cells) < 3:
                continue

            # Extract data from cells (no additional XPath queries)
            date = cells[0].text.strip()
            desc_cell = cells[1]
            file_cell = row.find_element(By.ID,'docViewer')


            # Get description
            try:
                raw_desc = desc_cell.find_element(By.TAG_NAME, "b").text.strip()
            except NoSuchElementException:
                raw_desc = desc_cell.text.strip()
            print(f"desc_cell : {desc_cell}")

            # Filter by keywords
            if not _should_download_file(raw_desc):
                continue
            # Get button
            try:

                file_button = file_cell.find_element(By.TAG_NAME, 'button')
            except NoSuchElementException:
                print("NoSuchElementException")
                continue

            # Generate filename
            filename = sanitize_filename(f"{raw_desc}_{date}")

            files_to_download.append({
                'index': i,
                'filename': filename,
                'description': raw_desc,
                'date': date,
                'button': file_button
            })

        except Exception as e:
            continue

    return files_to_download

def _should_download_file(description):
    """Check if file matches download criteria"""
    desc_lower = description.lower()

    # Must have at least one keyword
    has_keyword = any(keyword.lower() in desc_lower for keyword in keyword_list)

    # Must not have unwanted keywords
    has_unwanted = any(unwanted.lower() in desc_lower for unwanted in unwanted_list)

    return has_keyword and not has_unwanted




