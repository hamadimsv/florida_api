from browser.browser_helpers import *
from download.download_monitor import *


def search_case_number_brevard(driver, case):


    if element_exists_id(driver,'content') and "denied" in driver.find_element(By.ID,'content'):
        return 1
    #Split the case number into 6
    case_chunks = case.split('-')

    #Enter each part of the case number in it's correct place
    ci1 = WebDriverWait(driver, 20).until(
        EC.element_to_be_clickable((By.XPATH, '/html/body/form/div[1]/input[1]'))
    )
    ci1.send_keys(case_chunks[0])
    WebDriverWait(driver, 20).until(
        EC.element_to_be_clickable((By.XPATH, '/html/body/form/div[1]/input[2]'))
    ).send_keys(case_chunks[1])
    WebDriverWait(driver, 20).until(
        EC.element_to_be_clickable((By.XPATH, '/html/body/form/div[1]/input[3]'))
    ).send_keys(case_chunks[2])
    WebDriverWait(driver, 20).until(
        EC.element_to_be_clickable((By.XPATH, '/html/body/form/div[1]/input[4]'))
    ).send_keys(case_chunks[3])

    driver.find_element("xpath", "/html/body/form/div[3]/input[1]").click()
    #
    try:#
        invalid_case = WebDriverWait(driver, 2).until(
            EC.element_to_be_clickable((By.XPATH, '/html/body/div[4]/h4'))
        )
        if "Invalid Case Number" in invalid_case.text:
            return 2
        if "A Case Number Must" in invalid_case.text:
            return search_case_number_brevard(driver, case)
    except TimeoutException:
        pass


def navigate_to_search_brevard(driver):
    try:
        first_element = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.XPATH, '/html/body/form/table/tbody/tr[2]/td/center/input'))
        )
    except TimeoutException:
        return
    first_element.click()

    # Wait for "General public search" button to appear (indicates page reload)
    try:
        wait_and_click(driver, By.XPATH, "/html/body/div[3]/button[1]")
    except TimeoutException:
        #If it fails to load, the page gets reloaded
        if element_exists_xpath(driver, '//*[@id="content"]/div/fieldset/h2'):
            driver.refresh()
            return navigate_to_search_brevard(driver)

    # Click on "Case Number" Button

    #wait_and_click(driver, By.XPATH, '/html/body/div[2]/button[1]')
    wait_and_click(driver, By.XPATH, '//*[@id="csnbr"]/a')

def navigate_to_files_table_brevard(driver):
    pass

def navigate_to_url_brevard(driver,case_id):
    request_url(driver,"https://vmatrix1.brevardclerk.us/beca/CaseNumber_Search.cfm")




def trigger_download_brevard(driver, docket_eg, row_index, download_mgr, before_files, matching_row=None):
    import urllib.parse

    href = matching_row.get('href') if matching_row else None
    set_download_dir(driver, download_mgr.download_dir)
    driver.switch_to.window(driver.window_handles[0])

    # Check button existence and status
    button_xpath = f'//*[@id="tbl-content"]/tbody/tr[{row_index}]/td[1]/a'
    if not element_exists_xpath(driver, button_xpath):
        return 2

    try:
        button = docket_eg.find_element(By.XPATH, button_xpath)
        if button.get_attribute('title') == "View On Request":
            return 2
        if not href:
            btn_href = button.get_attribute("href")
            if btn_href and not btn_href.startswith("javascript:"):
                href = urllib.parse.urljoin(driver.current_url, btn_href)
    except Exception:
        button = None

    if not href and not button:
        return 2

    # 1. Direct fetch via Scrapling HTTP fetcher
    if href:
        try:
            target_url = urllib.parse.urljoin(driver.current_url, href)
            saved = fetch_pdf_with_scrapling(driver, target_url, target_dir=download_mgr.download_dir)
            if saved:
                down_flag = download_mgr.wait_for_download_start(before_files, timeout=5)
                if down_flag:
                    return None
        except Exception as e:
            print(f"[Brevard] Direct PDF fetch failed: {e}, falling back to click...")

    # 2. Fallback: click button and capture opened tab / download
    down_flag = None
    attempt = 0
    windows_before = list(driver.window_handles)

    while attempt < 3 and not down_flag:
        try:
            driver.switch_to.window(windows_before[0])
            if button:
                button.click()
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
            print(f"[Brevard] Download attempt {attempt + 1} failed: {e}")
        attempt += 1

    return None if down_flag else 1
