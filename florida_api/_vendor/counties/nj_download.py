"""
counties/nj_download.py
-----------------------
New Jersey download helpers extracted from main.py.
All public names are re-imported in main.py for backward compatibility.
"""

import glob
import json
import os
import random
import shutil
import threading
import time
import traceback

import pysnooper
from humancursor import WebCursor
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    ElementNotInteractableException,
    InvalidSessionIdException,
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from ai.llm_helper import (
    extract_complaint,
    extract_final_judgment,
    get_bankruptcy_case_status,
)
from app import log_message, update_case_status
from browser.browser_helpers import (
    check_error_message,
    check_for_files_page,
    element_exists_id,
    element_exists_xpath,
    get_thread_number,
    human_type,
    is_logged_in,
    make_sure_tab1_is_selected,
    maximize_driver,
    navigate_to_url_nj,
    refresh_url,
    request_url,
    set_download_dir,
    simulate_human_browsing2,
    wait_and_click,
    wait_for_page_to_load,
)
from config_ import NJ_LOGIN_PAGE, accounts
from database.supabase_service import (
    final_judgment_flag,
    mark_case_as_rip,
    sync_complaint_extracted_case_data,
    sync_final_judgment_extracted_case_data,
)
from download.scanners import scan_table_multithreaded
from download.files_management import cleanup_unwanted_files
from state import state
from utils.formatting import sanitize_filename


# ── wait_for_new_download_and_rename_nj ──────────────────────────────────────

def wait_for_new_download_and_rename_nj(driver, download_dir, before_files,
                                        new_filename, case_id, county="", timeout=20):
    end_time = time.time() + timeout
    time.sleep(3)
    while time.time() < end_time:
        if state.force_stop:
            return None
        try:
            from main import check_skip
            check_skip()
        except Exception as se:
            if type(se).__name__ in ('SkipCase', 'StopRequested'):
                raise
        current_files = (
            set(glob.glob(os.path.join(download_dir, "*.pdf"))) |
            set(glob.glob(os.path.join(download_dir, "*.crdownload")))
        )
        new_files = current_files - before_files
        if new_files:
            new_file = sorted(new_files, key=os.path.getctime)[0]
            final_file = (
                new_file[: -len(".crdownload")]
                if new_file.endswith(".crdownload")
                else new_file
            )
            while os.path.exists(final_file + ".crdownload"):
                time.sleep(0.5)

            filename = sanitize_filename(new_filename)
            new_path = os.path.join(download_dir, filename)
            if not new_path.lower().endswith(".pdf"):
                new_path += ".pdf"

            time.sleep(0.5)
            while True:
                try:
                    shutil.move(final_file, new_path)
                    break
                except FileNotFoundError:
                    return None
            state.report_cases[case_id]["files"].append(os.path.basename(new_path))
            return new_path

    driver.switch_to_window(driver.window_handles[0])
    return None


# ── login_nj ─────────────────────────────────────────────────────────────────

def login_nj(driver, account, driver_pool, cookie_file="login_cookies1.pkl"):
    try:
        files_dir = driver.files_dir
    except Exception:
        files_dir = "."
    with pysnooper.snoop(os.path.join(files_dir, "login_nj.log")):
        driver.state = "logging in"
        cursor = WebCursor(driver)
        cursor.show_cursor()
        if is_logged_in(driver):
            return
        user_id = account["user_id"]
        password = account["password"]
        for attempt in range(1, 4):
            try:
                from counties.nj_helpers import check_main_frame
                captcha = check_main_frame(driver, state.driver_pool)
                if captcha:
                    return 1
                print(f"{threading.current_thread().name}: Attempt {attempt} to login...")
                navigate_to_url_nj(driver)
                wait = WebDriverWait(driver, 10)
                username_field = wait.until(EC.presence_of_element_located((By.ID, "userid")))
                cursor.click_on(username_field, speed=random.uniform(0.4, 1.3))
                human_type(username_field, user_id)
                password_field = wait.until(EC.presence_of_element_located((By.ID, "passwd")))
                cursor.click_on(password_field, speed=random.uniform(0.4, 1.3))
                human_type(password_field, password)
                login_button = wait.until(EC.presence_of_element_located((By.ID, "a")))
                cursor.click_on(login_button, speed=random.uniform(0.4, 1.3))
                wait.until(EC.presence_of_element_located(
                    (By.ID, "searchByDocForm:idCivilDocketNum")
                ))
                return
            except (
                TimeoutException, NoSuchElementException, StaleElementReferenceException,
                InvalidSessionIdException,
            ):
                print(f"{threading.current_thread().name}: Login attempt {attempt} failed. Retrying...")
                navigate_to_url_nj(driver)
        return 1


# ── enter_docket_number_nj ───────────────────────────────────────────────────

def enter_docket_number_nj(driver, docket, year, wait):
    cursor = WebCursor(driver)
    cursor.show_cursor()
    docket_num_field = wait.until(
        EC.presence_of_element_located((By.ID, "searchByDocForm:idCivilDocketNum"))
    )
    cursor.click_on(docket_num_field)
    human_type(docket_num_field, docket)
    docket_year_field = wait.until(
        EC.presence_of_element_located((By.ID, "searchByDocForm:idCivilDocketYear"))
    )
    time.sleep(random.uniform(0.05, 1))
    cursor.click_on(docket_year_field)
    human_type(docket_year_field, year)
    search_button = wait.until(
        EC.presence_of_element_located((By.ID, "searchByDocForm:searchBtnDummy"))
    )
    cursor.click_on(search_button)
    wait_for_page_to_load(driver)
    time.sleep(random.uniform(0.5, 1))
    try:
        error_msg = ""
        while not error_msg:
            cursor.click_on(search_button)
            error_msg = wait.until(
                EC.presence_of_element_located((By.ID, "errInfoMsg"))
            ).text
    except Exception:
        pass
    time.sleep(random.randint(1, 2))


# ── search_case_number_nj ────────────────────────────────────────────────────

def search_case_number_nj(driver, year, docket, driver_pool, account):
    from core.SearchResult import SearchResult

    case_id = f"f-{docket}-{year}"
    driver.state = "entering docket"
    max_resets = random.randint(1, 2)
    max_attempts = random.randint(1, 2)
    wait = WebDriverWait(driver, 6)

    for reset_attempt in range(1, max_resets + 1):
        for attempt in range(1, max_attempts + 1):
            maximize_driver(driver)
            print(
                f"\n{threading.current_thread().name}: Attempt {attempt}/{max_attempts} "
                f"to enter f-{docket}-{year}"
            )
            try:
                if check_for_files_page(driver, timeout=10):
                    return SearchResult.SUCCESS
                enter_docket_number_nj(driver, docket, year, wait)
                time.sleep(random.randint(1, 2))
                wait_for_page_to_load(driver)
                cek = check_error_message(driver, 5)
                ct = check_for_files_page(driver)
                if not cek and ct:
                    print(f"{threading.current_thread().name}: Search completed!")
                    return SearchResult.SUCCESS
                else:
                    wait.until(EC.presence_of_element_located((By.ID, "errInfoMsg")))
                    error_msg = wait.until(
                        EC.presence_of_element_located((By.ID, "errInfoMsg"))
                    ).text
                    print(f"error_msg: {error_msg}")
                    if "not found" in error_msg.lower():
                        driver.save_screenshot(
                            f"{driver.files_dir}/nj_screenshots/docket_not_found_{year}-{docket}.png"
                        )
                        return SearchResult.NOT_FOUND
                    if element_exists_xpath(
                        driver, "/html/body/div[1]/div/div/div[1]/div[2]/div[2]/h2[1]"
                    ):
                        if random.random() < 0.5:
                            request_url(driver, "https://portal-cloud.njcourts.gov/prweb/PRAuth/app/ESSOPortal")
                            time.sleep(random.uniform(3, 7))
                        request_url(driver, NJ_LOGIN_PAGE)
                        try:
                            error = driver.find_element(
                                "xpath", "/html/body/div[1]/div/div/div[1]/div[1]/div"
                            )
                            if error:
                                print("CAPTCHA:", error.text)
                        except Exception:
                            pass
                if element_exists_id(driver, "searchByDocForm:idCivilDocketNum"):
                    continue
            except (StaleElementReferenceException, ElementNotInteractableException):
                if not check_error_message(driver, 1) and check_for_files_page(driver, timeout=1):
                    return SearchResult.SUCCESS
                make_sure_tab1_is_selected(driver)
            except TimeoutException:
                request_url(driver, NJ_LOGIN_PAGE)
            except Exception as e:
                print(f"Unexpected error: {e}")
                traceback.print_exc()
                navigate_to_url_nj(driver)
                refresh_url(driver)

        simulate_human_browsing2(driver)
        time.sleep(random.uniform(3, 8))
        request_url(driver, NJ_LOGIN_PAGE)

    if state.driver_pool.is_any_downloading():
        return search_case_number_nj(driver, year, docket, state.driver_pool, account)

    final_output_folder = state.current_batch_folder
    file_dir = f"{final_output_folder}/f-{docket}-{year}-new jersey"
    log_message(
        f"Max resets exceeded for account {account['user_id']}, switching to backup..."
    )
    set_download_dir(driver, file_dir)
    index = account["index"]
    cookie_file = f"cookies{index}.pkl"
    if os.path.exists(cookie_file):
        os.remove(cookie_file)
    backup_accounts = [acc for acc in accounts if acc["type"] == "backup"]
    if backup_accounts:
        backup_account = random.choice(backup_accounts)
        log_message(f"Switching to backup account: {backup_account['user_id']}")
        return SearchResult.RETRY_NEEDED

    log_message("No backup accounts available!")
    return SearchResult.RETRY_NEEDED


# ── download_filing_link_nj ───────────────────────────────────────────────────

def download_filing_link_nj(driver, year, docket, account, file_element,
                             select="all", files_dir=None, _index=0):
    if not hasattr(download_filing_link_nj, "counter"):
        download_filing_link_nj.counter = 0
    download_filing_link_nj.counter += 1
    _snoop_log = (
        os.path.join(files_dir, f"snoop_download_filing_link_{download_filing_link_nj.counter}.log")
        if files_dir else None
    )
    with pysnooper.snoop(_snoop_log):
        something_is_selected = False
        while not element_exists_id(driver, "documentDetails:j_id_1m9"):
            file_element.click()
            time.sleep(1)
        checkbox_rows = driver.find_elements(
            "xpath", "/html/body/div[3]/div[2]/form/table[1]/tbody//tr"
        )
        if select == "all":
            while not driver.find_element(By.ID, "documentDetails:j_id_1m9").get_attribute("checked"):
                try:
                    wait_and_click(driver, By.ID, "documentDetails:j_id_1m9")
                except TimeoutException:
                    return
                time.sleep(0.5)
                something_is_selected = True
        else:
            for i, row in enumerate(checkbox_rows):
                try:
                    if select.lower().strip() in row.text.lower().strip():
                        checkbox = row.find_element(By.XPATH, './/input[@type="checkbox"]')
                        while not checkbox.get_attribute("checked"):
                            try:
                                checkbox.click()
                                checkbox = row.find_element(By.XPATH, './/input[@type="checkbox"]')
                                time.sleep(random.uniform(0.1, 0.5))
                                something_is_selected = True
                                break
                            except Exception:
                                print(f"i: {i}")
                                traceback.print_exc()
                except StaleElementReferenceException:
                    pass

        timeout = 30
        start_time = time.time()
        while not something_is_selected and element_exists_id(driver, "documentDetails:j_id_1m9"):
            if time.time() - start_time > timeout:
                print(f"Timeout after {timeout}s - could not select document")
                return 1
            try:
                wait_and_click(driver, By.ID, "documentDetails:j_id_1m9", timeout=5)
                time.sleep(0.5)
                something_is_selected = True
            except Exception:
                file_element.click()
                print("StaleElementReferenceException - retrying...")
                time.sleep(0.5)

        from browser.browser_helpers import click_on_save
        click_on_save(driver)
        while True:
            try:
                wait_and_click(driver, By.XPATH, "/html/body/div[3]/div[1]/button")
            except TimeoutException:
                break
        return 0


# ── download_file_nj ──────────────────────────────────────────────────────────

def download_file_nj(driver, file, files_dir, case_id, year, docket, account, rip):
    if not hasattr(download_file_nj, "counter"):
        download_file_nj.counter = 0
    download_file_nj.counter += 1
    _cleanup_prefixed_files(files_dir, "CivilCaseJacket")
    before_files = set(glob.glob(os.path.join(files_dir, "*.pdf")))
    _snoop_log = (
        os.path.join(files_dir, f"download_file_nj_{download_file_nj.counter}.log")
        if files_dir else None
    )
    with pysnooper.snoop(_snoop_log):
        filename = file["filename"]
        row_index = file["row_index"]
        name = file["name"]

        MAX_RETRIES = 3
        retry_count = 0
        success = False
        while retry_count < MAX_RETRIES and not success:
            if state.force_stop:
                return None
            try:
                driver.switch_to_window(driver.window_handles[-1])
                try:
                    cell = driver.find_element(
                        By.XPATH,
                        f'//*[@id="caseActionTbId2:tbody_element"]/tr[{row_index + 1}]/td[2]',
                    )
                except NoSuchElementException:
                    cell = driver.find_element(
                        By.XPATH,
                        f'//*[@id="caseActionTbId2:tbody_element"]/tr[{row_index + 1}]/td[3]',
                    )
                try:
                    file_element = WebDriverWait(cell, 5).until(
                        EC.element_to_be_clickable(
                            (By.XPATH, './/*[starts-with(@id, "caseActionTbId2:")]')
                        )
                    )
                except TimeoutException:
                    update_case_status(driver, case_id, "New Jersey", "Error",
                                       details="All files downloaded")
                    return 0

                cleanup_unwanted_files(files_dir)
                set_download_dir(driver, files_dir)
                new_path = os.path.join(files_dir, filename)
                if os.path.exists(new_path):
                    return True

                if name:
                    time.sleep(1)
                    driver.execute_script("arguments[0].click();", file_element)
                    while not element_exists_id(driver, "documentsDialog"):
                        try:
                            driver.execute_script("arguments[0].click();", file_element)
                        except ElementClickInterceptedException:
                            driver.execute_script(
                                "arguments[0].scrollIntoView();", file_element
                            )

                    if "complaint" in filename.lower():
                        dfl = download_filing_link_nj(
                            driver, year, docket, account, file_element,
                            files_dir=files_dir, select="Complaint",
                        )
                    elif "final_judgment" in filename.lower() and "uncontested" not in filename.lower():
                        dfl = download_filing_link_nj(
                            driver, year, docket, account, file_element,
                            files_dir=files_dir, select="Proposed Judgment",
                        )
                    elif "dismissal" in filename.lower():
                        dfl = download_filing_link_nj(
                            driver, year, docket, account, file_element,
                            files_dir=files_dir, select="partial dismissal",
                        )
                    else:
                        dfl = download_filing_link_nj(
                            driver, year, docket, account, file_element,
                            files_dir=files_dir, select="all",
                        )
                    if dfl:
                        return row_index
                else:
                    try:
                        file_button = WebDriverWait(driver, 5).until(
                            EC.element_to_be_clickable((
                                By.XPATH,
                                f"/html/body/div[1]/div[2]/div/div[2]/div[2]/div[3]/form/div/div[2]"
                                f"/table/tbody/tr[{row_index + 1}]/td[2]/a[1]",
                            ))
                        )
                    except TimeoutException:
                        update_case_status(driver, case_id, "New Jersey", "Error", details="Error")
                        state.report_cases[case_id]["status"] = "Error"
                        return 0
                    driver.execute_script("arguments[0].click();", file_button)

                path = wait_for_new_download_and_rename_nj(
                    driver, files_dir, before_files, filename, case_id, county="New Jersey"
                )
                if path:
                    success = True
                    state.report_cases[case_id]["files"].append(filename)

                    if "complaint" in filename.lower():
                        complaint_info = extract_complaint(path)
                        if isinstance(complaint_info, str):
                            complaint_info = json.loads(complaint_info)
                        if complaint_info:
                            state.report_cases[case_id]["mortgage_execution_date"] = complaint_info.get(
                                "mortgage_execution_date"
                            )
                            state.report_cases[case_id]["original_mortgage_amount"] = complaint_info.get(
                                "original_mortgage_amount"
                            )
                            state.report_cases[case_id]["interest_rate"] = complaint_info.get("interest_rate")
                            state.report_cases[case_id]["deceased_persons"] = complaint_info.get("deceased_persons")
                            with open(os.path.join(files_dir, f"complaint_{case_id}.json"), "w") as fh:
                                json.dump(complaint_info, fh, indent=2, default=str)
                            sync_complaint_extracted_case_data(case_id, complaint_info)

                    elif "final_judgment" in filename.lower() or "uncontested" in filename.lower():
                        final_judgment_info = extract_final_judgment(path)
                        if isinstance(final_judgment_info, str):
                            final_judgment_info = final_judgment_info.strip()
                            if final_judgment_info.startswith("```"):
                                final_judgment_info = (
                                    final_judgment_info.removeprefix("```json")
                                    .removeprefix("```")
                                    .removesuffix("```")
                                    .strip()
                                )
                            if final_judgment_info:
                                try:
                                    final_judgment_info = json.loads(final_judgment_info)
                                except json.JSONDecodeError as e:
                                    print(f"Warning: Invalid JSON from extract_final_judgment: {e}")
                                    final_judgment_info = None
                            else:
                                final_judgment_info = None
                        if final_judgment_info:
                            sync_final_judgment_extracted_case_data(case_id, final_judgment_info)
                            state.report_cases[case_id]["judgment_date"] = final_judgment_info.get("judgment_date")
                            state.report_cases[case_id]["total_final_judgment_amount"] = final_judgment_info.get(
                                "total_final_judgment_amount"
                            )
                            if (
                                final_judgment_info.get("total_final_judgment_amount")
                                and state.report_cases[case_id]["zestimate"]
                                and not state.report_cases[case_id]["Equity"]
                            ):
                                zestimate = round(float(state.report_cases[case_id]["zestimate"]), 2)
                                final_judg = round(
                                    float(
                                        final_judgment_info["total_final_judgment_amount"]
                                        .replace("$", "")
                                        .replace(",", "")
                                        .strip()
                                    ),
                                    2,
                                )
                                state.report_cases[case_id]["Equity"] = zestimate - final_judg
                else:
                    retry_count += 1

                if rip:
                    update_case_status(driver, case_id, "New Jersey", "Error", details="Error")
                    state.report_cases[case_id]["status"] = "Error"
                    return None

            except Exception:
                retry_count += 1
                traceback.print_exc()

        return success


# ── download_files_pin ───────────────────────────────────────────────────────

def download_files_pin(driver, case_id, files_dir="."):
    matching_rows_lock = threading.Lock()
    table_length = 0
    while table_length == 0:
        files_table = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.XPATH, '//*[@id="eventList"]/tbody'))
        )
        files_rows = files_table.find_elements(By.TAG_NAME, "tr")
        table_length = len(files_rows)

    wait = WebDriverWait(driver, 10)
    original_window = driver.current_window_handle
    time.sleep(5)
    if table_length <= 0:
        return

    from config_ import DEFAULT_KEYWORDS, DEFAULT_UNWANTED
    matching_rows = scan_table_multithreaded(
        driver=driver,
        case_id=case_id,
        files_dir=files_dir,
        report_cases=state.report_cases,
        total_rows=table_length,
        matching_rows=[],
        matching_rows_lock=matching_rows_lock,
        keyword_list=state.keyword_list,
        unwanted_list=state.unwanted_list,
        county="pin",
        start_index=1,
    )
    for row in list(matching_rows):
        try:
            i = row["row_index"]
            link_xpath = f'//*[@id="eventList"]/tbody/tr[{i}]/td[12]/a'
            filename = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.XPATH, f'//*[@id="eventList"]/tbody/tr[{i}]/td[2]/a'))
            ).text
            update_case_status(driver, case_id, "New Jersey", "Downloading",
                               details=f"Downloaded file {i + 1}/{table_length}: {filename} ({case_id})")
            if not any(w.lower() in filename.lower() for w in DEFAULT_KEYWORDS) or any(
                b.lower() in filename.lower() for b in DEFAULT_UNWANTED
            ):
                continue
            wait_and_click(driver, By.XPATH, link_xpath)
            wait.until(lambda d: len(d.window_handles) > 1)
            new_tab = [h for h in driver.window_handles if h != original_window][0]
            driver.switch_to.window(new_tab)
            try:
                before_files = set(glob.glob(os.path.join(files_dir, "*.pdf")))
                wait_for_page_to_load(driver)
                while not element_exists_id(driver, "thumbnail"):
                    time.sleep(0.5)
                time.sleep(1)
                set_download_dir(driver, files_dir)
                download_button = WebDriverWait(driver, 10).until(
                    EC.element_to_be_clickable((
                        By.XPATH,
                        '//*[@id="doc-viewer-id"]/div/div[12]/div[1]/div/div/span[1]/div[6]/div[1]',
                    ))
                )
                driver.execute_script("arguments[0].click();", download_button)
                wait_and_click(driver, By.XPATH, link_xpath)
                time.sleep(1)
                wait_for_new_download_and_rename_nj(
                    driver, files_dir, before_files, filename, case_id, county="New Jersey"
                )
            except Exception as e:
                print(f"Button not clickable in new tab for row {i}: {e}")
            driver.switch_to.window(driver.window_handles[-1])
            driver.close()
            driver.switch_to.window(driver.window_handles[0])
            time.sleep(1)
        except Exception:
            traceback.print_exc()
            continue


# ── _cleanup_prefixed_files (local helper) ───────────────────────────────────

def _cleanup_prefixed_files(files_dir, prefix):
    """Remove temp files that start with the given prefix (e.g. CivilCaseJacket)."""
    if not os.path.isdir(files_dir):
        return
    for fname in os.listdir(files_dir):
        if fname.startswith(prefix):
            try:
                os.remove(os.path.join(files_dir, fname))
            except Exception:
                pass
