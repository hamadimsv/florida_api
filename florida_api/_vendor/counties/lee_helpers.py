
from humancursor import WebCursor
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from browser.browser_helpers import (
    element_exists_id,
    element_exists_xpath,
    fetch_pdf_with_scrapling,
    human_type_helper,
    load_cookies,
    refresh_url,
    request_url,
    save_cookies,
    set_download_dir,
    wait_and_click,
    wait_for_page_to_load,
)
from browser.captcha import captcha_solver
from browser.HumanCursorSimulator import *
from utils.formatting import *
import requests

LEE_MATRIX_URL = "https://matrix.leeclerk.org"
LEE_RECAPTCHA_SITEKEY = "6LeKIk4nAAAAAHE9Ozur9gVZ_6HMnYI6x3IGvQAJ"
TWOCAPTCHA_API_KEY = os.getenv("TWOCAPTCHA_API_KEY", "")


def trigger_download_lee(driver, row, index, download_mgr, before_files, matching_row=None):
    down_flag = None
    attempt = 0
    set_download_dir(driver, download_mgr.download_dir)
    row_xpath = f'//*[@id="docketCollapse"]/div/div[2]/div[1]/table/tbody/tr[{index}]/td[5]/a'
    driver.switch_to.window(driver.window_handles[0])

    try:
        file_element = driver.find_element(By.XPATH, row_xpath)
    except NoSuchElementException:
        print(f"[Lee] No clickable file element found for row {index}")
        return 1

    pdf_url = None
    if matching_row and matching_row.get("href"):
        pdf_url = matching_row.get("href")

    if not pdf_url:
        try:
            href = file_element.get_attribute("href")
            if href and not href.startswith("javascript:"):
                import urllib.parse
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
            print(f"[Lee] Direct PDF fetch failed: {e}, falling back to click flow...")

    windows_before = list(driver.window_handles)
    while attempt < 3 and not down_flag:
        try:
            driver.switch_to.window(windows_before[0])
            if hasattr(driver, "human_cursor"):
                driver.human_cursor.click_on(file_element, speed=random.uniform(0.4, 1.3))
            else:
                file_element.click()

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
        except Exception as exc:
            print(f"[Lee] Download attempt {attempt + 1} failed: {exc}")
        attempt += 1

    return None if down_flag else 1



def check_for_error_lee(driver):
    if element_exists_id(driver,"/html/body/div[3]/div/div/h2"):
        error_label=driver.find_element('xpath','/html/body/div[3]/div/div/h2')
        if error_label:
            if "Error Encountered!" in error_label.text.lower():
                return True
    return False

def solve_recaptcha_2captcha(api_key: str, sitekey: str, page_url: str) -> str | None:
    """Submit and poll reCAPTCHA v2 using 2Captcha API."""
    if not api_key:
        return None

    print(f"   [2Captcha] Submitting reCAPTCHA v2 task (sitekey: {sitekey[:10]}...)...")
    payload = {
        "key": api_key,
        "method": "userrecaptcha",
        "googlekey": sitekey,
        "pageurl": page_url,
        "json": 1
    }
    try:
        resp = requests.post("https://2captcha.com/in.php", data=payload, timeout=20).json()
        if resp.get("status") != 1:
            print(f"   [2Captcha] Submission failed: {resp.get('request')}")
            return None

        task_id = resp["request"]
        print(f"   [2Captcha] Task accepted (ID: {task_id}). Polling for token...")

        for _ in range(35):
            time.sleep(3)
            check = requests.get(
                f"https://2captcha.com/res.php?key={api_key}&action=get&json=1&id={task_id}",
                timeout=15
            ).json()

            if check.get("request") == "CAPCHA_NOT_READY":
                continue
            if check.get("status") == 1:
                token = check.get("request")
                print(f"   [2Captcha] Solved successfully! Token: {token[:25]}...")
                return token
            print(f"   [2Captcha] Error: {check.get('request')}")
            break
    except Exception as e:
        print(f"   [2Captcha] Exception during solve: {e}")

    return None

def solve_lee_captcha(driver):
    print("captchaV2submitButton")
    continue_button = driver.find_element(By.ID, 'captchaV2submitButton')
    while True:
        try:
            res = solve_recaptcha_2captcha(TWOCAPTCHA_API_KEY, LEE_RECAPTCHA_SITEKEY, driver.current_url)
            save_cookies(driver, "lee.pkl")
            break
        except TimeoutError:
            print("captcha timed out, retrying")
            refresh_url(driver)
    print(res)
    driver.execute_script("document.getElementById('g-recaptcha-response').innerHTML = " + f"'{res}'")
    driver.execute_script("arguments[0].removeAttribute('disabled');", continue_button)
    while (element_exists_id(driver, 'captchaV2submitButton')):
        driver.human_cursor.click_on(continue_button,speed=random.uniform(0.4,1.3))
        time.sleep(1)

def solve_lee_captcha_acamai(driver):
    iframe = WebDriverWait(driver, 10).until(
        EC.presence_of_element_located(
            (By.ID, 'sec-cpt-if'))
    )
    driver.switch_to.frame(iframe)
    driver.find_element(By.ID, 'robot-checkbox').click()
    btn = driver.find_element("xpath", '//*[@id="sec-if-cpt-container"]/div/div[2]/div')
    driver.execute_script("arguments[0].className = 'behavioral-button progress-btn';", btn)
    driver.find_element(By.ID, 'progress-button').click()
    while element_exists_id(driver, 'progress-button'):
        wait_and_click(driver,By.ID, 'progress-button')
        time.sleep(2)
    try:
        wait_for_page_to_load(driver)
    except TimeoutException:
        driver.find_element(By.ID, 'progress-button').click()
        time.sleep(5)



def navigate_to_search_lee(driver):
    while (element_exists_id(driver, 'captchaV2submitButton') or element_exists_id(driver,
                                                                                   "sec-cpt-if") or check_for_error_lee(
            driver) or element_exists_id(driver, 'byCaseNumber_CaseNumber')):
        if element_exists_id(driver, 'byCaseNumber_CaseNumber'):
            # Fill the case number field
            return
        if element_exists_id(driver, 'captchaV2submitButton'):
            solve_lee_captcha(driver)

        if element_exists_id(driver, "sec-cpt-if"):
            solve_lee_captcha_acamai(driver)
        if check_for_error_lee(driver):
            driver.refresh()
    return
def navigate_to_url_lee(driver,case_id):
    request_url(driver, "https://matrix.leeclerk.org")
    if not hasattr(driver, 'human_cursor'):
        driver.human_cursor = WebCursor(driver)
        
def search_case_number_lee(driver,case_id):
    input_case = driver.find_element(By.ID, 'byCaseNumber_CaseNumber')
    driver.human_cursor.show_cursor()
    driver.human_cursor.click_on(input_case,speed=random.uniform(0.4,1.3))
    
    human_type_helper(input_case, case_id,verify=False)
    
    time.sleep(1)
    search_case = driver.find_element(By.XPATH, "/html/body/div[3]/div[2]/div[3]/div/div[2]/div/div[1]/div/div/div[1]/form/div[7]/button[2]")
    driver.human_cursor.click_on(search_case,speed=random.uniform(0.4,1.3))

    form = driver.find_element(By.XPATH, "/html/body/div[3]/div[2]/div[3]/div/div[2]/div/div[1]/div/div/div[1]/form")
    form.submit()

    if element_exists_xpath(driver, '/html/body/div[3]/div/div[1]/ul/li[1]') and "0" in driver.find_element("xpath",'/html/body/div[3]/div/div[1]/ul/li[1]').text:
        return 0
    if element_exists_xpath(driver, '/html/body/h1') and "Access Denied" in driver.find_element("xpath",'/html/body/h1').text:
        print("Access Denied")
        return 3

def navigate_to_files_table_lee(driver):
    if element_exists_id(driver, "sec-cpt-if"):
        solve_lee_captcha_acamai(driver)


