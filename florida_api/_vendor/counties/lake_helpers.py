"""
counties/lake_helpers.py
========================
Helper functions for Lake County, Florida.

Portal: https://courtrecords.lakecountyclerk.org/

Navigation flow (up to file navigation):
  1. navigate_to_url_lake    – Open the Lake County court records portal
  2. navigate_to_search_lake – Click the Case Search nav link
  3. search_case_number_lake – Enter the case number and click search
  4. navigate_to_files_lake  – Click on the case result row, then click the Documents tab/link

XPaths (as provided):
  Search nav link  : /html/body/nav/div/div/div[2]/ul[1]/li[1]/a
  Case number input: /html/body/div[3]/div/div/form/div[1]/div[1]/p/input
  Search button    : /html/body/div[3]/div/div/form/div[2]/div[1]/div[1]/button
  Result row link  : /html/body/div[2]/div/div/div[3]/table/tbody/tr/td[2]/a
  Documents tab    : /html/body/div[2]/div/div/div[7]/a[4]
"""

import pysnooper
import os
import re
import sys
import time

from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from browser.browser_helpers import (
    fetch_pdf_with_scrapling,
    request_url,
    set_download_dir,
)

# ── Constants ─────────────────────────────────────────────────────────────────
_URL_LAKE = "https://courtrecords.lakecountyclerk.org/"

# Step 2 – Navigate to search
_XPATH_SEARCH_NAV_LINK = "/html/body/nav/div/div/div[2]/ul[1]/li[1]/a"

# Step 3 – Search form
_XPATH_CASE_NUMBER_INPUT = "/html/body/div[3]/div/div/form/div[1]/div[1]/p/input"
_XPATH_SEARCH_BUTTON     = "/html/body/div[3]/div/div/form/div[2]/div[1]/div[1]/button"

# Step 4 – Navigate to files
_XPATH_RESULT_ROW_LINK   = "/html/body/div[2]/div/div/div[3]/table/tbody/tr/td[2]/a"
_XPATH_DOCUMENTS_TAB     = "/html/body/div[2]/div/div/div[7]/a[4]"

_DEFAULT_WAIT = 15


# ── Navigation helpers ────────────────────────────────────────────────────────

def navigate_to_url_lake(driver, case_id: str = None) -> None:
    """
    Step 1 – Navigate to the Lake County court records portal:
    https://courtrecords.lakecountyclerk.org/
    """
    request_url(driver, _URL_LAKE)


def navigate_to_search_lake(driver) -> None:
    """
    Step 2 – Click the Case Search navigation link until the case number input shows up.
    Keeps clicking _XPATH_SEARCH_NAV_LINK every 4 seconds until _XPATH_CASE_NUMBER_INPUT appears,
    with a 16-second total timeout.
    """
    start_time = time.time()
    timeout = 16

    # If case number input is already visible, we are already on the search page
    try:
        inputs = driver.find_elements(By.XPATH, _XPATH_CASE_NUMBER_INPUT)
        if inputs and any(inp.is_displayed() for inp in inputs):
            return
    except Exception:
        pass

    while (time.time() - start_time) < timeout:
        # Click the search navigation link
        try:
            search_nav = WebDriverWait(driver, 4).until(
                EC.element_to_be_clickable((By.XPATH, _XPATH_SEARCH_NAV_LINK))
            )
            try:
                search_nav.click()
            except ElementClickInterceptedException:
                driver.execute_script("arguments[0].click();", search_nav)
        except Exception:
            pass

        # Wait up to 4 seconds for _XPATH_CASE_NUMBER_INPUT to appear
        try:
            case_input = WebDriverWait(driver, 4).until(
                EC.visibility_of_element_located((By.XPATH, _XPATH_CASE_NUMBER_INPUT))
            )
            if case_input:
                return
        except (TimeoutException, Exception):
            pass

    # Final check after timeout loop
    try:
        WebDriverWait(driver, 2).until(
            EC.visibility_of_element_located((By.XPATH, _XPATH_CASE_NUMBER_INPUT))
        )
    except Exception:
        pass


def search_case_number_lake(driver, case_num: str) -> int | None:
    """
    Step 3 – Enter the case number and submit the search.

    1. Sends case_num to:
       /html/body/div[3]/div/div/form/div[1]/div[1]/p/input
    2. Clicks the search button at:
       /html/body/div[3]/div/div/form/div[2]/div[1]/div[1]/button

    Returns
    -------
    None : Search submitted successfully (pipeline continues).
    1    : Timeout or error — step should be retried.
    2    : Case not found on portal.
    """
    case_num = str(case_num).strip()

    # ── Enter case number ─────────────────────────────────────────────────────
    try:
        case_input = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_CASE_NUMBER_INPUT))
        )
        case_input.clear()
        case_input.send_keys(case_num)
    except TimeoutException:
        return 1
    except Exception:
        return 1

    # ── Click search button ───────────────────────────────────────────────────
    try:
        search_btn = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_SEARCH_BUTTON))
        )
        try:
            search_btn.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", search_btn)
    except TimeoutException:
        return 1
    except Exception:
        return 1

    time.sleep(2)

    # ── Verify results loaded ─────────────────────────────────────────────────
    try:
        # Wait for result row or a "no results" indicator
        WebDriverWait(driver, _DEFAULT_WAIT).until(
            lambda d: (
                _element_exists(d, By.XPATH, _XPATH_RESULT_ROW_LINK) or
                _element_exists(d, By.XPATH, "//td[contains(text(),'No cases') or contains(text(),'no results') or contains(text(),'0 results')]")
            )
        )
    except TimeoutException:
        # Page may still have content; continue
        pass

    # Check for no-results message
    try:
        no_results_indicators = driver.find_elements(
            By.XPATH,
            "//*[contains(translate(text(),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'), 'no cases') "
            "or contains(translate(text(),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'), 'no results') "
            "or contains(translate(text(),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'), '0 cases found')]"
        )
        if no_results_indicators:
            return 2
    except Exception:
        pass

    return None

@pysnooper.snoop()
def navigate_to_files_lake(driver) -> None:
    """
    Step 4 – Navigate to the case documents by:
      1. Clicking the case result row link:
         /html/body/div[2]/div/div/div[3]/table/tbody/tr/td[2]/a
      2. Clicking the Documents tab:
         /html/body/div[2]/div/div/div[7]/a[4]
    """
    # ── 4a: Click on the case result row ─────────────────────────────────────
    try:
        result_link = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_RESULT_ROW_LINK))
        )
        try:
            result_link.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", result_link)
        time.sleep(2)
    except TimeoutException as exc:
        raise exc
    except Exception as exc:
        raise exc

    # ── 4b: Click on the Documents tab ───────────────────────────────────────
    try:
        docs_tab = WebDriverWait(driver, _DEFAULT_WAIT).until(
            EC.element_to_be_clickable((By.XPATH, _XPATH_DOCUMENTS_TAB))
        )
        try:
            docs_tab.click()
        except ElementClickInterceptedException:
            driver.execute_script("arguments[0].click();", docs_tab)
        time.sleep(2)
    except TimeoutException as exc:
        raise exc
    except Exception as exc:
        raise exc


def _click_open_button_in_tab(driver, download_mgr, before_files, timeout=12) -> bool:
    """
    Finds and clicks the blue 'Open' button on the intermediate viewer page.
    Handles standard DOM elements, iframes, and Chromium shadow DOM.
    Returns True if a download was started or PDF was fetched.
    """
    import urllib.parse

    initial_url = driver.current_url
    print(f"[Lake] Intermediate tab opened: {initial_url}")

    # 1. Quick check: if download already started without clicking, return True
    if download_mgr.wait_for_download_start(before_files, timeout=2):
        return True

    # If the tab already navigated straight to a PDF
    if initial_url and (".pdf" in initial_url.lower() or ("document" in initial_url.lower() and "viewer" not in initial_url.lower())):
        try:
            fetch_pdf_with_scrapling(driver, initial_url, target_dir=download_mgr.download_dir)
            if download_mgr.wait_for_download_start(before_files, timeout=4):
                return True
        except Exception:
            pass

    open_btn_xpaths = [
        "//*[@id='open-button']",
        "//button[contains(@id, 'open') or contains(@id, 'Open')]",
        "//a[contains(@id, 'open') or contains(@id, 'Open')]",
        "//button[contains(translate(., 'OPEN', 'open'), 'open')]",
        "//a[contains(translate(., 'OPEN', 'open'), 'open')]",
        "//span[contains(translate(., 'OPEN', 'open'), 'open')]/ancestor::button",
        "//span[contains(translate(., 'OPEN', 'open'), 'open')]/ancestor::a",
        "//*[contains(@class, 'btn') and contains(translate(., 'OPEN', 'open'), 'open')]",
        "//button[contains(@class, 'btn-primary') or contains(@class, 'btn-info') or contains(@class, 'btn-blue')]",
        "//a[contains(@class, 'btn-primary') or contains(@class, 'btn-info') or contains(@class, 'btn-blue')]",
        "//input[@type='button' or @type='submit'][contains(translate(@value, 'OPEN', 'open'), 'open')]",
        "//div[contains(@class, 'open-button') or @id='open-button']",
        "//a[contains(@href, '.pdf') or contains(@href, 'Document') or contains(@href, 'document')]",
    ]

    open_btn = None
    start_time = time.time()

    # Retry loop waiting for Open button to render
    while (time.time() - start_time) < timeout:
        # Check in main document
        for xp in open_btn_xpaths:
            try:
                elems = driver.find_elements(By.XPATH, xp)
                for el in elems:
                    if el and el.is_displayed():
                        open_btn = el
                        break
                if open_btn:
                    break
            except Exception:
                pass

        if open_btn:
            break

        # Check in iframes if not found in main document
        frames = []
        try:
            frames = driver.find_elements(By.TAG_NAME, "iframe") + driver.find_elements(By.TAG_NAME, "frame")
        except Exception:
            pass

        for fr in frames:
            try:
                driver.switch_to.frame(fr)
                for xp in open_btn_xpaths:
                    try:
                        elems = driver.find_elements(By.XPATH, xp)
                        for el in elems:
                            if el and el.is_displayed():
                                open_btn = el
                                break
                        if open_btn:
                            break
                    except Exception:
                        pass
                if open_btn:
                    break
                driver.switch_to.parent_frame()
            except Exception:
                try:
                    driver.switch_to.default_content()
                except Exception:
                    pass

        if open_btn:
            break

        # Check Shadow DOM via JS
        try:
            found_via_js = driver.execute_script("""
                function findOpen() {
                    var selectors = [
                        '#open-button', 'button.btn-primary', 'a.btn-primary',
                        'button[title*="Open"]', 'a[title*="Open"]',
                        'cr-icon-button#download'
                    ];
                    function search(root) {
                        if (!root) return null;
                        for (var i = 0; i < selectors.length; i++) {
                            var el = root.querySelector(selectors[i]);
                            if (el && el.offsetParent !== null) return el;
                        }
                        var all = root.querySelectorAll('*');
                        for (var j = 0; j < all.length; j++) {
                            if (all[j].shadowRoot) {
                                var res = search(all[j].shadowRoot);
                                if (res) return res;
                            }
                        }
                        return null;
                    }
                    return search(document) !== null;
                }
                return findOpen();
            """)
            if found_via_js:
                break
        except Exception:
            pass

        time.sleep(0.5)

    # Now act on the Open button
    windows_before_open = list(driver.window_handles)

    if open_btn:
        print(f"[Lake] Found Open button: tag={open_btn.tag_name}, text='{open_btn.text.strip()}'")
        try:
            href = open_btn.get_attribute("href")
            if href and not href.startswith("javascript:"):
                target_url = urllib.parse.urljoin(driver.current_url, href)
                print(f"[Lake] Direct PDF URL found on Open button: {target_url}")
                fetch_pdf_with_scrapling(driver, target_url, target_dir=download_mgr.download_dir)
                if download_mgr.wait_for_download_start(before_files, timeout=4):
                    return True
        except Exception:
            pass

        print("[Lake] Clicking the blue Open button...")
        try:
            open_btn.click()
        except Exception:
            try:
                driver.execute_script("arguments[0].click();", open_btn)
            except Exception as e:
                print(f"[Lake] Click failed: {e}")
    else:
        # Fallback: check Shadow DOM or JS click
        print("[Lake] Open button not found via standard selectors, attempting JS click...")
        try:
            driver.execute_script("""
                function clickOpen() {
                    var selectors = [
                        '#open-button', 'button.btn-primary', 'a.btn-primary',
                        'button[title*="Open"]', 'a[title*="Open"]',
                        'cr-icon-button#download', 'button[title*="Download"]'
                    ];
                    function search(root) {
                        if (!root) return null;
                        for (var i = 0; i < selectors.length; i++) {
                            var el = root.querySelector(selectors[i]);
                            if (el) return el;
                        }
                        var all = root.querySelectorAll('*');
                        for (var j = 0; j < all.length; j++) {
                            if (all[j].shadowRoot) {
                                var res = search(all[j].shadowRoot);
                                if (res) return res;
                            }
                        }
                        return null;
                    }
                    var b = search(document);
                    if (b) { b.click(); return true; }
                    return false;
                }
                clickOpen();
            """)
        except Exception as e:
            print(f"[Lake] Shadow DOM click exception: {e}")

    try:
        driver.switch_to.default_content()
    except Exception:
        pass

    # Give browser a moment to react (navigate, open tab, or start download)
    time.sleep(1.5)

    # Check if a 3rd tab was opened by clicking Open
    windows_after_open = [w for w in driver.window_handles if w not in windows_before_open]
    if windows_after_open:
        third_tab = windows_after_open[-1]
        print(f"[Lake] Clicking Open opened a new tab: {third_tab}")
        try:
            driver.switch_to.window(third_tab)
            time.sleep(1)
            third_url = driver.current_url
            print(f"[Lake] Third tab URL: {third_url}")
            if third_url and third_url != "about:blank":
                fetch_pdf_with_scrapling(driver, third_url, target_dir=download_mgr.download_dir)
        except Exception as e:
            print(f"[Lake] Error inspecting third tab: {e}")

    # Check if the current tab navigated to the PDF URL
    try:
        cur_url = driver.current_url
        if cur_url and cur_url != initial_url and cur_url != "about:blank":
            print(f"[Lake] Tab navigated after clicking Open: {cur_url}")
            fetch_pdf_with_scrapling(driver, cur_url, target_dir=download_mgr.download_dir)
    except Exception:
        pass

    # Wait for download start
    if download_mgr.wait_for_download_start(before_files, timeout=6):
        return True

    return False



def trigger_download_lake(driver, row, index, download_mgr, before_files, matching_row=None, max_retries=3):
    """
    Download a single document from the Lake County files table.

    1. Checks for direct PDF URL in matching_row or button attributes.
    2. If not found or direct fetch fails, clicks the document button.
    3. Handles the intermediary tab with the blue 'Open' button:
       finds and clicks it (in DOM, iframe, or Shadow DOM) to start the download or navigate to the PDF.
    """
    import urllib.parse

    set_download_dir(driver, download_mgr.download_dir)
    driver.switch_to.window(driver.window_handles[0])

    # 1. Locate the download button for the row
    download_link = None
    try:
        download_link = driver.find_element(
            By.XPATH,
            f"/html/body/div[2]/div/div/div[8]/div[1]/div/div[1]/div[2]/div[2]/div/table/tbody/tr[{index}]/td[1]/button"
        )
    except NoSuchElementException:
        if row and hasattr(row, "find_element"):
            try:
                download_link = row.find_element(By.XPATH, ".//td[1]//button | .//button | .//a")
            except Exception:
                pass
        if not download_link:
            return 2

    pdf_url = None

    # 2. Check if matching_row already contains an href
    if matching_row and matching_row.get("href"):
        pdf_url = matching_row.get("href")

    # 3. Check attributes on the button itself or child/parent anchors
    if not pdf_url and download_link:
        try:
            onclick = download_link.get_attribute("onclick") or ""
            url_match = re.search(r"['\"]([^'\"]+\.pdf[^'\"]*)['\"]", onclick, re.I)
            if not url_match:
                url_match = re.search(r"(?:window\.open|location\.href\s*=)\s*\(\s*['\"]([^'\"]+)['\"]", onclick, re.I)
            if url_match:
                pdf_url = url_match.group(1)

            if not pdf_url:
                pdf_url = download_link.get_attribute("href") or download_link.get_attribute("data-url") or download_link.get_attribute("data-href")

            if not pdf_url and row and hasattr(row, "find_elements"):
                anchors = row.find_elements(By.XPATH, ".//a[@href]")
                for a in anchors:
                    a_href = a.get_attribute("href") or ""
                    if a_href and not a_href.startswith("javascript:"):
                        pdf_url = a_href
                        break
        except Exception:
            pass

    # 4. If URL was found statically, fetch directly via Scrapling HTTP fetcher
    if pdf_url and not pdf_url.startswith("javascript:"):
        try:
            target_url = urllib.parse.urljoin(driver.current_url, pdf_url)
            fetch_pdf_with_scrapling(driver, target_url, target_dir=download_mgr.download_dir)
            down_flag = download_mgr.wait_for_download_start(before_files, timeout=5)
            if down_flag:
                return None
        except Exception as e:
            print(f"[Lake] Direct PDF fetch failed: {e}, falling back to click flow...")

    # 5. Click the button and handle the tab with the blue 'Open' button
    windows_before = list(driver.window_handles)
    try:
        download_link.click()
    except ElementClickInterceptedException:
        driver.execute_script("arguments[0].click();", download_link)

    time.sleep(1.5)

    # Check if a new tab / window opened
    windows_after = [w for w in driver.window_handles if w not in windows_before]
    if windows_after:
        popup_handle = windows_after[-1]
        try:
            driver.switch_to.window(popup_handle)
            # Find and click the blue 'Open' button in the opened tab
            _click_open_button_in_tab(driver, download_mgr, before_files)
        except Exception as exc:
            print(f"[Lake] Exception handling popup tab: {exc}")
        finally:
            try:
                # Close any extra tabs opened beyond the original window
                for w in list(driver.window_handles):
                    if w not in windows_before:
                        try:
                            driver.switch_to.window(w)
                            driver.close()
                        except Exception:
                            pass
            except Exception:
                pass
            try:
                driver.switch_to.window(windows_before[0])
            except Exception:
                pass

    elif driver.current_url != "https://courtrecords.lakecountyclerk.org/":
        # Current URL changed to the PDF or viewer
        try:
            fetch_pdf_with_scrapling(driver, driver.current_url, target_dir=download_mgr.download_dir)
            driver.execute_script("window.history.back();")
            time.sleep(1)
        except Exception as exc:
            print(f"[Lake] Exception on current page PDF fetch: {exc}")

    # 6. Verify file appeared on disk
    attempt = 0
    down_flag = None
    while not down_flag and attempt < max_retries:
        down_flag = download_mgr.wait_for_download_start(before_files, timeout=6)
        attempt += 1

    if not down_flag:
        return 1

    return None


# ── Internal utility ──────────────────────────────────────────────────────────

def _element_exists(driver, by, value) -> bool:
    """Return True if the element is present in the DOM (no wait)."""
    try:
        driver.find_element(by, value)
        return True
    except NoSuchElementException:
        return False


