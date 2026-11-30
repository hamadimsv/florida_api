import os
import re
import sys
import time
import traceback
import requests
import pysnooper
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from browser.browser_helpers import (
    element_exists_xpath,
    fetch_pdf_with_scrapling,
    human_type,
    request_url,
    set_download_dir,
)
from browser.captcha import turnstile_solver
from config import settings

MARION_SEARCH_URL = "https://www.civitekflorida.com/ocrs/county/42/disclaimer.xhtml"
MARION_TURNSTILE_SITEKEY = "0x4AAAAAAAR0Af-5MfzdbO3p"
TWOCAPTCHA_FALLBACK_KEY = os.getenv("TWOCAPTCHA_API_KEY", "")


def navigate_to_url_marion(driver, case_id=None):
    """Step 1: Navigate to the Marion County (Civitek) disclaimer URL."""
    request_url(driver, MARION_SEARCH_URL)


def parse_marion_case_number(case_str):
    """
    Extract (year, court_type, docket) from various Florida case formats:
      - '2023-CA-001234' -> ('2023', 'CA', '001234')
      - '23-CA-1234'     -> ('2023', 'CA', '1234')
      - '2023 CA 001234' -> ('2023', 'CA', '001234')
      - 'CA-2023-001234' -> ('2023', 'CA', '001234')
    """
    case_str = str(case_str).strip()

    # 1. Year: 4 digits (e.g. 2023) or 2 digits
    year_match = re.search(r'\b(19\d{2}|20\d{2})\b', case_str)
    if year_match:
        year = year_match.group(1)
    else:
        # Fallback to 2-digit year at start or separated
        m2 = re.search(r'\b(\d{2})\b', case_str)
        year = f"20{m2.group(1)}" if m2 else ""

    # 2. Court Type: 2-3 letters (e.g. CA, CC, CO, CP, CF, SC, DR)
    type_match = re.search(r'([A-Za-z]{2,3})', case_str)
    court_type = type_match.group(1).upper() if type_match else ""

    # 3. Docket: remaining sequence of digits
    # Remove the year digits from candidate digits
    digits = re.findall(r'\d+', case_str)
    docket = None
    for d in digits:
        if d != year and (not year.endswith(d) or len(d) > 2):
            docket = d
            break
    if not docket and digits:
        docket = digits[-1]

    return year, court_type, docket or ""

@pysnooper.snoop()
def navigate_to_search_marion(driver):
    """
    Step 2: Accept disclaimer and click the search tab.
    - Clicks disclaimer accept button: /html/body/div[1]/div[1]/form/button
    - Waits for search tab to load: /html/body/div[1]/div[1]/form[2]/div[1]/ul/li[2]
    - If tab hasn't loaded, retries clicking disclaimer button every 5 seconds (20s timeout)
    - Clicks search tab once loaded
    """
    disclaimer_xpath = '/html/body/div[1]/div[1]/form/button'
    tab_xpath = '/html/body/div[1]/div[1]/form[2]/div[1]/ul/li[2]'

    try:
        # Check if search tab is already present (disclaimer was already accepted)
        try:
            tab_element = driver.find_element(By.XPATH, tab_xpath)
            if tab_element and tab_element.is_displayed():
                tab_element.click()
                time.sleep(1)
                return 0
        except Exception:
            pass

        # Initial click on disclaimer button
        try:
            agree_btn = WebDriverWait(driver, 5).until(
                EC.element_to_be_clickable((By.XPATH, disclaimer_xpath))
            )
            agree_btn.click()
        except Exception:
            pass

        # Wait for tab_element to load; if it doesn't, keep clicking agree_btn every 5s (20s timeout)
        start_time = time.time()
        timeout = 20

        while (time.time() - start_time) < timeout:
            try:
                tab_element = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((By.XPATH, tab_xpath))
                )
                if tab_element:
                    tab_element.click()
                    time.sleep(1)
                    return 0
            except (TimeoutException, Exception):
                print("⏳ [Marion] tab_element not loaded yet, re-clicking disclaimer button...")
                try:
                    agree_btn = driver.find_element(By.XPATH, disclaimer_xpath)
                    driver.execute_script("arguments[0].click();", agree_btn)
                except Exception:
                    pass

        # Final check if tab became ready
        tab_element = WebDriverWait(driver, 3).until(
            EC.element_to_be_clickable((By.XPATH, tab_xpath))
        )
        tab_element.click()
        time.sleep(1)
        return 0

    except TimeoutException:
        print("⚠️ [Marion] Failed to accept disclaimer or locate search tab within timeout")
        return 1
    except Exception as e:
        print(f"⚠️ [Marion] Error in navigate_to_search_marion: {e}")
        return 1


def _solve_marion_turnstile(driver, site_url: str) -> str:
    """Solve Cloudflare Turnstile for Marion via 2Captcha (SDK or HTTP fallback)."""
    api_key = getattr(settings, "apikey_2captcha", None) or os.getenv("TWOCAPTCHA_API_KEY") or TWOCAPTCHA_FALLBACK_KEY
    print(f"🤖 [Marion] Solving Cloudflare Turnstile (sitekey: {MARION_TURNSTILE_SITEKEY})...")

    token = None
    try:
        token = turnstile_solver(driver, MARION_TURNSTILE_SITEKEY, site_url, timeout=120)
    except Exception as e:
        print(f"⚠️ [Marion] turnstile_solver wrapper error: {e}")

    if not token:
        # Fallback to direct HTTP API
        try:
            payload = {
                "key": api_key,
                "method": "turnstile",
                "sitekey": MARION_TURNSTILE_SITEKEY,
                "pageurl": site_url,
                "json": 1,
            }
            resp = requests.post("https://2captcha.com/in.php", data=payload, timeout=20).json()
            task_id = resp.get("request")
            if task_id:
                print(f"🤖 [Marion] Direct 2Captcha task submitted: {task_id}")
                for _ in range(60):
                    time.sleep(2)
                    res = requests.get(
                        f"https://2captcha.com/res.php?key={api_key}&action=get&json=1&id={task_id}",
                        timeout=10,
                    ).json()
                    status = res.get("request")
                    if status == "CAPCHA_NOT_READY":
                        continue
                    elif "ERROR" in str(status):
                        print(f"❌ [Marion] 2Captcha error: {status}")
                        break
                    else:
                        token = status
                        break
        except Exception as http_err:
            print(f"❌ [Marion] Direct 2Captcha HTTP error: {http_err}")

    return token


@pysnooper.snoop()
def search_case_number_marion(driver, case_id):
    """
    Step 3: Enter docket number, select case type, solve turnstile, and submit.
    
    1. Enter year at:
       /html/body/div[1]/div[1]/form[2]/div[1]/div/div[2]/span/div/div/div/div[1]/input
    2. Click dropdown label to open case type menu:
       /html/body/div[1]/div[1]/form[2]/div[1]/div/div[2]/span/div/div/div/div[2]/div[1]/label
    3. Select matching <li> inside /html/body/div[4]/div/ul based on (type) abbreviation
    4. Enter docket number at:
       /html/body/div[1]/div[1]/form[2]/div[1]/div/div[2]/span/div/div/div/div[3]/input
    5. Solve Turnstile (sitekey: 0x4AAAAAAAR0Af-5MfzdbO3p) and inject into:
       /html/body/div[1]/div[1]/form[2]/div[3]/div/div/input
    6. Click submit button:
       /html/body/div[1]/div[1]/form[2]/div[4]/button[1]/span
    """
    API_KEY = os.getenv("TWOCAPTCHA_API_KEY", "")  # Your 2Captcha API Key
    SITE_URL = driver.current_url  # Target page URL
    SITEKEY = "0x4AAAAAAAR0Af-5MfzdbO3p"  # Target page's Turnstile sitekey
    year, court_type, docket = parse_marion_case_number(case_id)
    print(f"🔍 [Pasco] Parsed case '{case_id}' -> Year: '{year}', Type: '{court_type}', Docket: '{docket}'")

    try:
        # --- 1. Enter Year ---
        case_number_tab_xpath = "/html/body/div[1]/div[1]/form[2]/div[1]/ul/li[2]"
        case_number_tab = WebDriverWait(driver, 5).until(
            EC.presence_of_element_located((By.XPATH, case_number_tab_xpath))
        )
        case_number_tab.click()

        year_input_xpath = "/html/body/div[1]/div[1]/form[2]/div[1]/div/div[2]/span/div/div/div/div[1]/input"
        year_input = WebDriverWait(driver, 5).until(
            EC.presence_of_element_located((By.XPATH, year_input_xpath))
        )
        year_input.click()
        year_input.clear()

        year_input.send_keys(year)

        # --- 2. Open Case Type Dropdown ---
        case_type_label_xpath = "/html/body/div[1]/div[1]/form[2]/div[1]/div/div[2]/span/div/div/div/div[2]/div[1]/label"
        case_type_label = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.XPATH, case_type_label_xpath))
        ).click()
        time.sleep(0.5)

        # --- 3. Select Case Type Option ---
        # Look for li elements in /html/body/div[4]/div/ul (or PrimeFaces dropdown panel)
        options_xpath = "/html/body/div[4]/div/ul/li"
        try:
            WebDriverWait(driver, 5).until(EC.presence_of_element_located((By.XPATH, options_xpath)))
            options = driver.find_elements(By.XPATH, options_xpath)
        except TimeoutException:
            # Fallback for dynamic PrimeFaces panel id
            options = driver.find_elements(By.XPATH, "//div[contains(@class, 'ui-selectonemenu-panel')]//ul/li")

        target_str = f"({court_type.upper()})"
        matched_option = None
        for opt in options:
            opt_text = opt.text.strip().upper()
            if target_str in opt_text:
                matched_option = opt
                break

        if matched_option:
            driver.execute_script("arguments[0].click();", matched_option)
        else:
            print(f"⚠️ [Pasco] Case type '{court_type}' not found in dropdown options. Available: {[o.text for o in options[:5]]}")

        time.sleep(0.5)

        # --- 5. Solve Turnstile Captcha ---
        print("🤖 [Pasco] Solving Cloudflare Turnstile...")
        print(f"SITE_URL : {SITE_URL}")
        data = {
            "key": API_KEY,
            "method": "turnstile",
            "sitekey": SITEKEY,
            "pageurl": SITE_URL,
            "json": 1
        }
        response = requests.post("https://2captcha.com/in.php", data=data)
        task_id = response.json()["request"]
        print(f"Task submitted, ID: {task_id}")

        # 4. Poll for solving result
        token = None
        while True:
            time.sleep(2)  # Check every 10 seconds
            result = requests.get(
                f"https://2captcha.com/res.php?key={API_KEY}&action=get&json=1&id={task_id}"
            ).json()
            
            if result["request"] == "CAPCHA_NOT_READY":
                continue
            elif "ERROR" in result["request"]:
                raise Exception(f"Solving failed: {result['request']}")
            else:
                token = result["request"]
                break
        
        """driver.execute_script(
        "document.getElementById('j_id1:javax.faces.ViewState:1').value = arguments[0];",
        token
        )
        driver.execute_script(
        "document.getElementById('j_id1:javax.faces.ViewState:0').value = arguments[0];",
        token
        )"""
        
        driver.execute_script(
        "document.getElementsByName('cf-turnstile-response')[0].value = arguments[0];",
        token
    )
        # --- 4. Enter Docket Number ---
        docket_input_xpath = "/html/body/div[1]/div[1]/form[2]/div[1]/div/div[2]/span/div/div/div/div[3]/input"
        docket_input = WebDriverWait(driver, 5).until(
            EC.presence_of_element_located((By.XPATH, docket_input_xpath))
        )

        docket_input.clear()
        docket_input.send_keys(docket)




        # --- 6. Click Submit ---
        submit_btn_xpath = "/html/body/div[1]/div[1]/form[2]/div[4]/button[1]"
        submit_btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.XPATH, submit_btn_xpath))
        ).click()



        return 0

    except Exception as e:
        print(f"⚠️ [Pasco] Error in enter_docket_number_marion: {e}")
        traceback.print_exc()
        return 1    


enter_docket_number_marion = search_case_number_marion


@pysnooper.snoop()
def trigger_download_marion(driver, docket_eg, row_index, download_mgr, before_files, matching_row=None):
    """
    Triggers document download for Marion County (Civitek portal).
    Finds the document link in row_index or docket_eg, attempts direct fetch or click.
    """
    import urllib.parse

    set_download_dir(driver, download_mgr.download_dir)
    driver.switch_to.window(driver.window_handles[0])

    pdf_url = matching_row.get("href") if matching_row else None

    file_button = None
    candidate_xpaths = [
        f'/html/body/div[1]/div[1]/form[2]/div[6]/div[2]/div/div[2]/table/tbody/tr[{row_index}]/td[1]/a',
        f'//table[contains(@id, "docket") or contains(@class, "docket")]//tr[{row_index}]//a',
    ]

    for xp in candidate_xpaths:
        try:
            if docket_eg and hasattr(docket_eg, "find_element"):
                file_button = docket_eg.find_element(By.XPATH, ".//a")
                if file_button:
                    break
        except Exception:
            pass
        try:
            file_button = driver.find_element(By.XPATH, xp)
            if file_button:
                break
        except Exception:
            pass

    if file_button and not pdf_url:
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
            print(f"[Marion] Direct PDF fetch failed: {e}, falling back to click...")

    if not file_button:
        return 2

    # Fallback to click and capture popup
    windows_before = list(driver.window_handles)
    attempt = 0
    down_flag = None

    while attempt < 3 and not down_flag:
        try:
            driver.switch_to.window(windows_before[0])
            driver.execute_script("arguments[0].scrollIntoView();", file_button)
            file_button.click()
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
            print(f"[Marion] Download attempt {attempt + 1} failed: {e}")
        attempt += 1

    return None if down_flag else 1

