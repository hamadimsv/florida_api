import os
import sys
import time
import requests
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

from browser.browser_helpers import fetch_pdf_with_scrapling, request_url, set_download_dir,element_exists_xpath
from browser.captcha import turnstile_solver
from config import settings

try:
    from app import log_message
except Exception:
    def log_message(msg):
        print(msg)


OKALOOSA_URL = "https://clerkapps.okaloosaclerk.com/ClerkQuest/Account/Login"
OKALOOSA_EMAIL_INPUT_XPATH = "/html/body/div[2]/section/main/div/div/div[2]/div[1]/section/form/fieldset/div[1]/div/input"
OKALOOSA_PASSWORD_INPUT_XPATH = "/html/body/div[2]/section/main/div/div/div[2]/div[1]/section/form/fieldset/div[2]/div/input"
OKALOOSA_LOGIN_BUTTON_XPATH = "/html/body/div[2]/section/main/div/div/div[2]/div[1]/section/form/fieldset/div[4]/div[2]/input[1]"
OKALOOSA_DEFAULT_EMAIL = os.getenv("OKALOOSA_EMAIL", "")
OKALOOSA_DEFAULT_PASSWORD = os.getenv("OKALOOSA_PASSWORD", "")

OKALOOSA_CASE_INPUT_XPATH = "/html/body/div[2]/section/main/div[1]/div[1]/div/div[2]/form/fieldset/div[6]/div/input"
OKALOOSA_TURNSTILE_SITEKEY = "0x4AAAAAACyweVrJReuUhwJf"
OKALOOSA_SEARCH_BUTTON_XPATH = "/html/body/div[2]/section/main/div[1]/div[1]/div/div[2]/form/fieldset/div[10]/div/div/button[1]"
OKALOOSA_FILES_LINK_XPATH = "/html/body/div[2]/section/main/div[1]/div/div[2]/div[2]/div/div/table/tbody/tr/td[2]/a"
OKALOOSA_SCROLLABLE_PANEL_XPATH = "/html/body/div[2]/section/main/div[1]/div[2]/div[1]/div[4]/div/div[2]/div/div[2]/div[1]/div[1]"
TWOCAPTCHA_FALLBACK_KEY = os.getenv("TWOCAPTCHA_API_KEY", "")


def navigate_to_url_okaloosa(driver, case_id=None):
    """
    Step 1: Navigate to the Okaloosa County ClerkQuest login page.
    """
    log_message(f"🌐 [Okaloosa] Navigating to {OKALOOSA_URL}...")
    request_url(driver, OKALOOSA_URL)
    log_message("✅ [Okaloosa] navigate_to_url_okaloosa complete")
    return 0


def navigate_to_search_okaloosa(driver, username=None, password=None):
    """
    Step 2: Log in to Okaloosa ClerkQuest before entering case number:
      1. Enter the configured email to the email field.
      2. Enter the configured password to the password field.
      3. Solve Cloudflare Turnstile captcha with sitekey '0x4AAAAAACyweVrJReuUhwJf'
      4. Inject token to element with name attribute 'cf-turnstile-response'
      5. Click /html/body/div[2]/section/main/div/div/div[2]/div[1]/section/form/fieldset/div[4]/div[2]/input[1]
    """
    email = username or OKALOOSA_DEFAULT_EMAIL
    pwd = password or OKALOOSA_DEFAULT_PASSWORD

    log_message(f"🔐 [Okaloosa] Logging in as {email}...")

    # Check if already logged in / on search page
    if element_exists_xpath(driver, OKALOOSA_CASE_INPUT_XPATH):
        log_message("ℹ️ [Okaloosa] Already logged in and on search page.")
        return 0

    try:
        email_elem = WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.XPATH, OKALOOSA_EMAIL_INPUT_XPATH))
        )
        try:
            email_elem.click()
        except Exception:
            driver.execute_script("arguments[0].focus();", email_elem)
        email_elem.clear()
        email_elem.send_keys(email)
        time.sleep(0.5)

        pwd_elem = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.XPATH, OKALOOSA_PASSWORD_INPUT_XPATH))
        )
        try:
            pwd_elem.click()
        except Exception:
            driver.execute_script("arguments[0].focus();", pwd_elem)
        pwd_elem.clear()
        pwd_elem.send_keys(pwd)
        time.sleep(0.5)
    except Exception as e:
        log_message(f"❌ [Okaloosa] Failed to locate login inputs: {e}")
        return 1

    # Solve Cloudflare Turnstile during login
    current_url = getattr(driver, "current_url", None) or OKALOOSA_URL
    token = _solve_okaloosa_turnstile(driver, current_url)
    if not token:
        log_message("⚠️ [Okaloosa] Failed to solve Turnstile captcha during login")
        return 1

    # Inject token to cf-turnstile-response element
    _inject_turnstile_response(driver, token)
    time.sleep(0.5)

    # Click login submit button
    log_message("🔐 [Okaloosa] Submitting login form...")
    try:
        login_btn = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.XPATH, OKALOOSA_LOGIN_BUTTON_XPATH))
        )
        try:
            login_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", login_btn)
    except (ElementClickInterceptedException, TimeoutException):
        try:
            login_btn = driver.find_element(By.XPATH, OKALOOSA_LOGIN_BUTTON_XPATH)
            driver.execute_script("arguments[0].click();", login_btn)
        except Exception as e:
            log_message(f"❌ [Okaloosa] Failed to click login button: {e}")
            return 1

    time.sleep(3)
    log_message("✅ [Okaloosa] Login submitted successfully")
    return 0


def _solve_okaloosa_turnstile(driver, site_url: str) -> str:
    """
    Solves Cloudflare Turnstile for Okaloosa via 2Captcha (SDK with HTTP API fallback).
    """
    api_key = getattr(settings, "apikey_2captcha", None) or os.getenv("TWOCAPTCHA_API_KEY") or TWOCAPTCHA_FALLBACK_KEY
    log_message(f"🤖 [Okaloosa] Solving Cloudflare Turnstile (sitekey: {OKALOOSA_TURNSTILE_SITEKEY})...")

    token = None
    try:
        token = turnstile_solver(driver, OKALOOSA_TURNSTILE_SITEKEY, site_url, timeout=120)
    except Exception as e:
        log_message(f"⚠️ [Okaloosa] turnstile_solver error: {e}")

    if not token:
        # Fallback to direct HTTP API
        try:
            payload = {
                "key": api_key,
                "method": "turnstile",
                "sitekey": OKALOOSA_TURNSTILE_SITEKEY,
                "pageurl": site_url,
                "json": 1,
            }
            resp = requests.post("https://2captcha.com/in.php", data=payload, timeout=20).json()
            task_id = resp.get("request")
            if task_id:
                log_message(f"🤖 [Okaloosa] Direct 2Captcha task submitted: {task_id}")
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
                        log_message(f"❌ [Okaloosa] 2Captcha error: {status}")
                        break
                    else:
                        token = status
                        break
        except Exception as http_err:
            log_message(f"❌ [Okaloosa] Direct 2Captcha HTTP error: {http_err}")

    return token


def _inject_turnstile_response(driver, token: str):
    """
    Sends the token as a value to elements that have the attribute name as 'cf-turnstile-response'.
    """
    script = """
    var token = arguments[0];
    var elems = document.getElementsByName('cf-turnstile-response');
    var injected = 0;
    for (var i = 0; i < elems.length; i++) {
        elems[i].value = token;
        elems[i].setAttribute('value', token);
        try {
            elems[i].dispatchEvent(new Event('input', { bubbles: true }));
            elems[i].dispatchEvent(new Event('change', { bubbles: true }));
        } catch(e) {}
        injected++;
    }
    if (injected === 0) {
        var all = document.querySelectorAll('[name*="cf-turnstile-response"], [name="cf-turnstile-response"]');
        for (var j = 0; j < all.length; j++) {
            all[j].value = token;
            all[j].setAttribute('value', token);
            try {
                all[j].dispatchEvent(new Event('input', { bubbles: true }));
                all[j].dispatchEvent(new Event('change', { bubbles: true }));
            } catch(e) {}
            injected++;
        }
    }
    return injected;
    """
    try:
        count = driver.execute_script(script, token)
        log_message(f"✅ [Okaloosa] Injected Turnstile token into {count} element(s) with name='cf-turnstile-response'")
    except Exception as e:
        log_message(f"❌ [Okaloosa] Error injecting Turnstile token: {e}")


def search_case_number_okaloosa(driver, case_id):
    """
    Step 3:
      1. Send case number to /html/body/div[2]/section/main/div[1]/div[1]/div/div[2]/form/fieldset/div[6]/div/input
      2. Click on /html/body/div[2]/section/main/div[1]/div[1]/div/div[2]/form/fieldset/div[11]/div/div/button[1]
      (Note: Cloudflare Turnstile captcha is solved during login in Step 2)
    """
    case_num = str(case_id).strip()
    log_message(f"🔍 [Okaloosa] Entering case number: '{case_num}'...")

    # 1. Locate case number input
    try:
        case_input = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.XPATH, OKALOOSA_CASE_INPUT_XPATH))
        )
        try:
            case_input.click()
        except Exception:
            driver.execute_script("arguments[0].focus();", case_input)
        case_input.clear()
        case_input.send_keys(case_num)
        time.sleep(0.5)
    except Exception as e:
        log_message(f"❌ [Okaloosa] Failed to locate case input field: {e}")
        return 1

    # 2. Click search button
    log_message("🔍 [Okaloosa] Submitting search...")
    try:
        search_btn = WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.ID, "caseSearch"))
        )
        try:
            search_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", search_btn)
    except (ElementClickInterceptedException, TimeoutException):
        search_btn = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "caseSearch"))
        )
        driver.execute_script("arguments[0].click();", search_btn)

    time.sleep(2)
    log_message(f"✅ [Okaloosa] Search submitted for {case_num}")
    return 0


def navigate_to_files_table_okaloosa(driver):
    """
    Step 4: Navigate to files table by clicking the case link in results:
    /html/body/div[2]/section/main/div[1]/div/div[2]/div[2]/div/div/table/tbody/tr/td[2]/a
    Then scroll to the bottom of the scrollable container:
    /html/body/div[2]/section/main/div[1]/div[2]/div[1]/div[4]/div/div[2]/div/div[2]/div[1]/div[1]
    """
    log_message("📂 [Okaloosa] Navigating to files table...")
    link_clicked = False
    try:
        files_link = WebDriverWait(driver, 30).until(
            EC.element_to_be_clickable((By.XPATH, OKALOOSA_FILES_LINK_XPATH))
        )
        try:
            files_link.click()
            link_clicked = True
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", files_link)
            link_clicked = True
        log_message("✅ [Okaloosa] Clicked files/case link")
    except TimeoutException:
        # Fallback check if link exists via presence
        try:
            files_link = driver.find_element(By.XPATH, OKALOOSA_FILES_LINK_XPATH)
            driver.execute_script("arguments[0].click();", files_link)
            link_clicked = True
            log_message("✅ [Okaloosa] Clicked files/case link via JS fallback")
        except Exception as e:
            log_message(f"❌ [Okaloosa] Failed to find or click files link: {e}")
            return 1
    except Exception as e:
        log_message(f"❌ [Okaloosa] Error clicking files link: {e}")
        return 1

    time.sleep(2)

    # Scroll towards bottom in the scrollable element to trigger lazy loading / rendering of all rows
    try:
        log_message("📜 [Okaloosa] Scrolling docket panel to load all rows...")
        scrollable_elem = WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.XPATH, OKALOOSA_SCROLLABLE_PANEL_XPATH))
        )
        
        # Step 1: Check if there is a pagination dropdown or "all" selector
        try:
            driver.execute_script("""
                // Check for page size dropdowns (e.g. DataTables, Bootstrap, Kendo, custom select)
                var selects = document.querySelectorAll('select[name*="length"], select[name*="page"], select[name*="size"], select[class*="page"], select[class*="size"]');
                for (var s of selects) {
                    var options = Array.from(s.options);
                    var allOpt = options.find(o => o.value == '-1' || o.value == '100' || o.value == '50' || o.text.toLowerCase().includes('all'));
                    if (allOpt) {
                        s.value = allOpt.value;
                        s.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                }
            """)
        except Exception:
            pass

        # Step 2: Incremental scrolling down to bottom so virtual scroll / infinite scroll renders all rows
        driver.execute_script("""
            var el = arguments[0];
            if (el) {
                var totalHeight = el.scrollHeight;
                var current = 0;
                var step = Math.max(100, Math.floor(el.clientHeight / 2));
                var interval = setInterval(function() {
                    current += step;
                    el.scrollTop = current;
                    el.dispatchEvent(new Event('scroll', { bubbles: true }));
                    if (current >= el.scrollHeight) {
                        el.scrollTop = el.scrollHeight;
                        el.dispatchEvent(new Event('scroll', { bubbles: true }));
                        clearInterval(interval);
                    }
                }, 50);
            }
        """, scrollable_elem)

        time.sleep(2)

        # Step 3: Final direct scroll to bottom and top/bottom oscillation
        driver.execute_script("""
            var el = arguments[0];
            if (el) {
                el.scrollTop = el.scrollHeight;
                el.dispatchEvent(new Event('scroll', { bubbles: true }));
            }
        """, scrollable_elem)
        time.sleep(1)

        row_count = driver.execute_script("""
            var rows = document.querySelectorAll('/html/body/div[2]/section/main/div[1]/div[2]/div[1]/div[4]/div/div[2]/div/div[2]/div[1]/div[1]/table/tbody/tr') || [];
            var t = document.querySelector('div[class*="scroll"], .table-responsive, table tbody');
            return document.querySelectorAll('table tbody tr').length;
        """)
        log_message(f"✅ [Okaloosa] Docket scrolling complete (found ~{row_count} table rows on page)")
    except Exception as e:
        log_message(f"⚠️ [Okaloosa] Could not scroll docket container: {e}")

    return 0


@pysnooper.snoop()
def trigger_download_okaloosa(driver, row, row_index, download_mgr, before_files, matching_row=None):
    """
    Download document for Okaloosa County with direct Scrapling fetch + click fallback.
    Ignores rows whose class contains 'unclickable'.
    """
    import urllib.parse
    down_flag = None
    attempt = 0
    set_download_dir(driver, download_mgr.download_dir)
    driver.switch_to.window(driver.window_handles[0])

    # Check if row has "unclickable" in its classname
    row_xpath = f"/html/body/div[2]/section/main/div[1]/div[2]/div[1]/div[4]/div/div[2]/div/div[2]/div[1]/div[1]/table/tbody/tr[{row_index}]"
    try:
        row_elem = row
        class_name = row_elem.get_attribute("class") or ""
        if not class_name:
            try:
                row_elem = driver.find_element(By.XPATH, row_xpath)
                class_name = row_elem.get_attribute("class") or ""
            except Exception:
                pass

        if "unclickable" in class_name.lower():
            log_message(f"⏭️ [Okaloosa] Skipping row {row_index}: class contains 'unclickable' ({class_name})")
            return 2
    except Exception as e:
        log_message(f"⚠️ [Okaloosa] Error checking row class for unclickable: {e}")

    file_button = None
    try:
        file_button = row.find_element(By.XPATH, f"/html/body/div[2]/section/main/div[1]/div[2]/div[1]/div[4]/div/div[2]/div/div[2]/div[1]/div[1]/table/tbody/tr[{row_index}]/td[10]/a")
    except NoSuchElementException:
        try:
            file_button = driver.find_element(By.XPATH, f"{row_xpath}/td[10]/a")
        except NoSuchElementException:
            return 2

    pdf_url = matching_row.get("href") if matching_row else None
    print("PDF URL: ", pdf_url)
    if not pdf_url and file_button:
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
            print(f"[Okaloosa] Direct PDF fetch failed: {e}, falling back to click...")

    windows_before = list(driver.window_handles)
    while attempt < 3 and not down_flag:
        try:
            driver.switch_to.window(windows_before[0])
            try:
                file_button.click()
            except ElementClickInterceptedException:
                driver.execute_script("arguments[0].click();", file_button)
            time.sleep(1.5)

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
            print(f"[Okaloosa] Download attempt {attempt + 1} failed: {e}")
        attempt += 1

    return None if down_flag else 1


if __name__ == "__main__":
    from browser.scrapling_driver import ScraplingDriver

    driver = ScraplingDriver(headless=False)
    driver.start()
    navigate_to_url_okaloosa(driver)
    navigate_to_search_okaloosa(driver)
    search_case_number_okaloosa(driver, "2024-CA-000123")
    time.sleep(30)
    driver.quit()

