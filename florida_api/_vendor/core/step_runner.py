"""
core/step_runner.py
-------------------
Step execution and page-state verification engine (Florida pipeline).
Extracted from main.py. Re-imported in main.py for backward compatibility.
"""

import pysnooper
import inspect
import time
import traceback

from selenium.webdriver.support.ui import WebDriverWait

from app import log_message
from browser.browser_helpers import element_exists_id, element_exists_xpath, take_screenshot


# ── ScraplingDriver detection ─────────────────────────────────────────────────

def _is_scrapling_driver(driver) -> bool:
    """Return True if *driver* is a ScraplingDriver (Patchright/Playwright-backed)."""
    return type(driver).__name__ == 'ScraplingDriver'


# ── Exceptions ────────────────────────────────────────────────────────────────

class StepAbort(Exception):
    """Raised by run_step when a step cannot be recovered."""
    def __init__(self, step_name="unknown", cause=None):
        self.step_name = step_name
        self.cause = cause
        msg = f"Step '{step_name}' failed after retries"
        if cause:
            msg += f" (Cause: {type(cause).__name__}: {cause})"
        super().__init__(msg)


class VerifyFailed(Exception):
    """Raised when page verification fails, triggering a full case retry."""
    def __init__(self, step_name="unknown", verifier=None, verifier_desc=None):
        self.step_name = step_name
        self.verifier = verifier
        self.verifier_desc = verifier_desc or get_verifier_description(verifier)
        super().__init__(f"{step_name} verifier failed: {self.verifier_desc}")


class StepTimeout(Exception):
    """Raised when a step exceeds its configured timeout."""
    def __init__(self, step_name="unknown", timeout=60):
        self.step_name = step_name
        self.timeout = timeout
        super().__init__(f"{step_name} timed out after {timeout}s")


# ── STEP_VERIFIERS ────────────────────────────────────────────────────────────

STEP_VERIFIERS = {
    'oc': {
        'navigate_to_url':    lambda d: 'myorangeclerk' in d.current_url,
        'navigate_to_search': lambda d: element_exists_id(d, 'caseNumber'),
        'search_case_number': lambda d: element_exists_xpath(d, '//*[@id="caseList"]/tbody/tr/td'),
        'navigate_to_files':  lambda d: element_exists_xpath(d, '//*[@id="docketTable"]/tbody'),
    },
    'pb': {
        'navigate_to_url':    None,
        'navigate_to_search': lambda d: element_exists_id(d, 'SearchRequest_CaseNumber'),
        'search_case_number': lambda d: element_exists_xpath(d, '//*[@id="searchResults"]/tbody/tr/td[1]/button'),
        'navigate_to_files':  lambda d: element_exists_id(d, 'docketTable'),
    },
    'Lee': {
        'navigate_to_url':    lambda d: 'leeclerk' in d.current_url,
        'navigate_to_search': lambda d: element_exists_id(d, 'byCaseNumber_CaseNumber'),
        'search_case_number': lambda d: 'leeclerk' in d.current_url,
        'navigate_to_files':  lambda d: element_exists_xpath(
            d, '//*[@id="docketCollapse"]/div/div[2]/div[1]/table/tbody'),
    },
    'Seminole': {
        'navigate_to_url':    lambda d: 'seminoleclerk' in d.current_url,
        'navigate_to_search': None,
        'search_case_number': lambda d: element_exists_id(d, 'CaseNum') or element_exists_id(d, 'CaseGrid'),
        'navigate_to_files':  lambda d: element_exists_id(d, 'collapseDockets'),
    },
    'Sarasota': {
        'navigate_to_url':    lambda d: 'sarasotaclerk' in d.current_url,
        'navigate_to_search': lambda d: element_exists_id(d, 'ctl00_cphBody_tbCaseNumber'),
        'search_case_number': lambda d: 'sarasotaclerk' in d.current_url,
        'navigate_to_files':  lambda d: element_exists_xpath(
            d, '//*[@id="ctl00_cphBody_rgDocket_ctl00"]/tbody'),
    },
    'Manatee': {
        'navigate_to_url':    lambda d: element_exists_id(d, 'CaseNumber'),
        'navigate_to_search': None,
        'search_case_number': None,
        'navigate_to_files':  lambda d: element_exists_xpath(d, '//*[@id="dockets"]/tbody'),
    },
    'bw': {
        'navigate_to_url':    lambda d: 'browardclerk' in d.current_url,
        'navigate_to_search': lambda d: element_exists_id(d, 'CaseNumber'),
        'search_case_number': lambda d: element_exists_xpath(d, '//*[@id="SearchResultsGrid"]'),
        'navigate_to_files':  lambda d: element_exists_xpath(d, '//*[@id="tblEvents"]/tbody'),
    },
    'Miami Dade': {
        'navigate_to_url':    lambda d: 'miamidadeclerk' in d.current_url,
        'navigate_to_search': lambda d: 'miamidadeclerk' in d.current_url,
        'search_case_number': lambda d: 'miamidadeclerk' in d.current_url,
        'navigate_to_files':  lambda d: element_exists_xpath(
            d, '//*[@id="content"]/div/div[5]/div/div[2]/div[5]/div/div[2]/div[3]'),
    },
    'dv': {
        'navigate_to_url':    lambda d: 'duvalclerk' in d.current_url,
        'navigate_to_search': None,
        'search_case_number': lambda d: element_exists_xpath(d, '//*[@id="ContentPlaceHolder1_WebTab1"]'),
        'navigate_to_files':  lambda d: element_exists_xpath(d, '//*[@id="c_DocketsPanel"]/div/table'),
    },
    'Osceola': {
        'navigate_to_url':    lambda d: 'osceolaclerk' in d.current_url,
        'navigate_to_search': lambda d: element_exists_id(d, 'caseNumber'),
        'search_case_number': lambda d: 'osceolaclerk' in d.current_url,
        'navigate_to_files':  lambda d: element_exists_xpath(d, '//*[@id="gridDockets"]/tbody'),
    },
    'Volusia': {
        'navigate_to_url':    lambda d: 'clerk.org' in d.current_url,
        'navigate_to_search': lambda d: element_exists_id(d, 'Content1_CaseNum'),
        'search_case_number': lambda d: 'clerk.org' in d.current_url,
        'navigate_to_files':  lambda d: element_exists_xpath(d, '//*[@id="GridDocket"]/tbody'),
    },
    'Polk': {
        'navigate_to_url':    None,
        'navigate_to_search': lambda d: element_exists_id(d, 'UCN'),
        'search_case_number': lambda d: element_exists_xpath(d, '//*[@id="gridtable"]/tbody'),
        'navigate_to_files':  lambda d: element_exists_xpath(d, '//*[@id="doctable"]/tbody'),
    },
    'Brevard': {
        'navigate_to_url':    lambda d: (
            element_exists_xpath(d, '/html/body/form/table/tbody/tr[2]/td/center/input') or
            element_exists_xpath(d, '/html/body/form/div[1]/input[2]')
        ),
        'navigate_to_search': lambda d: element_exists_xpath(d, '/html/body/form/div[1]'),
        'search_case_number': lambda d: 'brevardclerk' in d.current_url,
        'navigate_to_files':  lambda d: element_exists_xpath(d, '//*[@id="tbl-content"]/tbody'),
    },
    'Pasco': {
        'navigate_to_url':lambda d: element_exists_xpath(
            d, '/html/body/div/div[1]/form/button'),
        'navigate_to_search': lambda d: element_exists_xpath(
            d, '/html/body/div[1]/div[1]/form[2]/div[4]/button[1]'),
        'search_case_number': None,
        'navigate_to_files':  lambda d: element_exists_xpath(
            d, '/html/body/div[1]/div[1]/form[2]/div[6]/div[2]/div/div[2]/table'),
    },
    'Marion': {
        'navigate_to_url': lambda d: element_exists_xpath(
            d, '/html/body/div[1]/div[1]/form/button') or 'civitekflorida' in d.current_url,
        'navigate_to_search': lambda d: element_exists_xpath(
            d, '/html/body/div[1]/div[1]/form[2]/div[4]/button[1]'),
        'search_case_number': None,
        'navigate_to_files': lambda d: element_exists_xpath(
            d, '/html/body/div[1]/div[1]/form[2]/div[6]/div[2]/div/div[2]/table'),
    },
    'Summit': {
        'navigate_to_url':    lambda d: 'summitoh.net' in d.current_url,
        'navigate_to_search': lambda d: 'SearchByCaseNbrCivil' in d.current_url or element_exists_xpath(d, '/html/body/table[2]/tbody/tr[1]/td/form/table[2]/tbody/tr/td/table/tbody/tr[1]/td[2]/input[1]'),
        'search_case_number': lambda d: 'CaseDetail' in d.current_url,
        'navigate_to_files':  lambda d: 'CaseDetail' in d.current_url,
    },
    'Lake': {
        'navigate_to_url':    lambda d: 'lakecountyclerk' in d.current_url,
        'navigate_to_search': lambda d: element_exists_xpath(d, '/html/body/div[3]/div/div/form/div[1]/div[1]/p/input'),
        'search_case_number': lambda d: element_exists_xpath(d, '/html/body/div[2]/div/div/div[3]/table/tbody/tr/td[2]/a'),
        'navigate_to_files':  lambda d: element_exists_xpath(d, '/html/body/div[2]/div/div/div[7]/a[4]'),
    },
    'St. Johns': {
        #https://apps.stjohnsclerk.com/Benchmark/Home.aspx/Search
        'navigate_to_url':    lambda d: element_exists_xpath(d, '/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[1]/div/div[2]'),
        'navigate_to_search': lambda d: element_exists_xpath(d, '/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[1]/div/div[2]/input[2]'),
        'search_case_number': None,
        'navigate_to_files':  None,
    },
    'Clay': {
        #https://apps.stjohnsclerk.com/Benchmark/Home.aspx/Search
        'navigate_to_url':    lambda d: element_exists_xpath(d, '/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[1]/div/div[2]') or element_exists_xpath(d, '/html/body/div[3]/table/tbody/tr/td[1]/div/table/tbody/tr/td[1]/div/table/tbody/tr[2]/td/div[1]/div[4]/a'),
        'navigate_to_search': lambda d: element_exists_xpath(d, '/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[1]/div/div[2]/input[2]') or element_exists_xpath(d, '/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table/tbody/tr[2]/td[2]/div/div[2]/div[1]/div/div[3]/input[2]'),
        'search_case_number': None,
        #
        'navigate_to_files':  lambda d: element_exists_xpath(d, '/html/body/div[3]/table/tbody/tr/td[2]/div/table/tbody/tr/td/table[2]/tbody/tr[1]/td[2]/div[2]/div[2]/div/div[5]/div'),
    },
    'Okaloosa': {
        'navigate_to_url':    lambda d: 'okaloosa' in getattr(d, 'current_url', '').lower(),
        'navigate_to_search': lambda d: element_exists_xpath(d, '/html/body/div[2]/section/main/div[1]/div[1]/div/div[2]/form/fieldset/div[6]/div/input'),
        'search_case_number': lambda d: element_exists_xpath(d, '/html/body/div[2]/section/main/div[1]/div/div[2]/div[2]/div/div/table/tbody/tr/td[2]/a'),
        'navigate_to_files':  None,
    },
    'Charlotte': {
        'navigate_to_url':    lambda d: 'charlotteclerk' in getattr(d, 'current_url', '').lower(),
        'navigate_to_search': lambda d: element_exists_xpath(d, '/html/body/div[3]/div[4]/div[2]/div/form/div[1]/div[1]/div[1]/div/input'),
        'search_case_number': None,
        'navigate_to_files':  None,
    },
    'Bay': {
        'navigate_to_url':    lambda d: 'baycoclerk' in getattr(d, 'current_url', '').lower(),
        'navigate_to_search': None,
        'search_case_number': None,
        'navigate_to_files':  None,
    },
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def get_verifier_description(verify_fn):
    """Return a concise readable description of the verifier callable."""
    if not verify_fn:
        return "None"
    doc = getattr(verify_fn, "__doc__", None)
    if doc and not doc.startswith("lambda"):
        return doc.strip()
    try:
        src = inspect.getsource(verify_fn).strip()
        if "lambda" in src:
            src = "lambda" + src.split("lambda", 1)[1]
        if src.endswith(","):
            src = src[:-1].strip()
        return " ".join(src.split())
    except Exception:
        pass
    name = getattr(verify_fn, "__name__", None)
    if name and name != "<lambda>":
        return name
    return str(verify_fn)


def _get_verifier(county_name, step_name):
    """Return the verification lambda for a county+step, or None."""
    if not county_name:
        return None
    v = (
        STEP_VERIFIERS.get(county_name)
        or STEP_VERIFIERS.get(county_name.lower())
        or STEP_VERIFIERS.get(county_name.capitalize())
        or STEP_VERIFIERS.get(county_name.title())
    )
    return v.get(step_name) if v else None


def _recover_error_page(driver, max_reloads=2):
    """Silently reload if the browser is showing an error page."""
    # ScraplingDriver uses Playwright — no chrome-error:// pages possible.
    # For Scrapling drivers we do a lightweight URL check instead.
    if _is_scrapling_driver(driver):
        try:
            url = driver.current_url
            if url.startswith("chrome-error://") or not url:
                driver.refresh()
        except Exception:
            pass
        return

    for _ in range(max_reloads):
        try:
            is_error = driver.execute_script("""
                return !!(
                    document.getElementById('main-frame-error') ||
                    document.getElementById('sub-frame-error') ||
                    window.location.href.startsWith('chrome-error://') ||
                    (document.body && (
                        document.body.innerText.includes('ERR_') ||
                        document.body.innerText.includes('Aw, Snap') ||
                        document.body.innerText.includes("This page isn't working")
                    ))
                );
            """)
        except Exception:
            return
        if not is_error:
            return
        log_message("Browser error page detected — reloading")
        take_screenshot(driver, label="browser_error")
        try:
            driver.execute_script("location.reload();")
            WebDriverWait(driver, 10).until(
                lambda d: d.execute_script("return document.readyState") == "complete"
            )
        except Exception:
            time.sleep(3)


def _wait_and_verify(driver, verify_fn, county_name, case_id, step_name,
                     attempts=3, delay=2):
    for attempt in range(attempts):
        _recover_error_page(driver)

        # Wait for page to settle — ScraplingDriver and Selenium path differ
        if _is_scrapling_driver(driver):
            try:
                driver.page.wait_for_load_state("domcontentloaded", timeout=delay * 1000)
            except Exception:
                pass
        else:
            try:
                WebDriverWait(driver, delay).until(lambda d: (
                    d.execute_script("return document.readyState") == "complete"
                    and "loading" not in (
                        d.execute_script("return document.body ? document.body.innerText : ''") or ""
                    ).lower()
                ))
            except Exception:
                pass

        try:
            if verify_fn(driver):
                return True
        except Exception:
            pass
        if attempt < attempts - 1:
            log_message(
                f"[{county_name}] {step_name} verify {attempt + 1}/{attempts}, retrying..."
            )
    return False


# ── Step runner ───────────────────────────────────────────────────────────────

def run_step(step_fn, step_args, driver, driver_pool, county_name, case_id,
             verify=None, max_retries=2, step_timeout=60):
    """
    Execute one navigation step and verify the resulting page state.

    Return-flag semantics from step_fn:
        None/0  OK
        1       transient failure (retry)
        2       case not found (returns False cleanly)
        3       VPN reset required

    Returns True on success, False if case not found.
    Raises StepAbort on unrecoverable failure.
    """
    step_name = getattr(step_fn, "__name__", str(step_fn))
    for attempt in range(max_retries + 1):
        start = time.time()
        log_message(
            f"[{county_name}] [{case_id}] Step '{step_name}' "
            f"attempt {attempt + 1}/{max_retries + 1}..."
        )
        try:
            raw_flag = step_fn(*step_args)
        except StepTimeout:
            raise
        except Exception as err:
            traceback.print_exc()
            curr_url = getattr(driver, "current_url", "unknown")
            log_message(
                f"[{county_name}] [{case_id}] Step '{step_name}' error: "
                f"{type(err).__name__}: {err} (URL: {curr_url})"
            )
            if attempt < max_retries:
                continue
            raise StepAbort(step_name, cause=err)

        if raw_flag == 2:
            log_message(f"[{county_name}] [{case_id}] '{step_name}': Case Not Found")
            return False
        if raw_flag == 1:
            if attempt < max_retries:
                continue
            print(f"step_name : {step_name} ")
            # Close browser first, then switch VPN
            if hasattr(driver, "quit"):
                try:
                    driver.quit()
                except Exception:
                    pass
            driver_pool.reset_vpn_pool(driver)
            driver_pool.close_and_refill(driver)
            raise StepAbort(step_name, cause=RuntimeError("Retry flag 1 after max attempts"))
        if raw_flag == 3:
            # Close browser first, then switch VPN
            if hasattr(driver, "quit"):
                try:
                    driver.quit()
                except Exception:
                    pass
            driver_pool.reset_vpn_pool(driver)
            driver_pool.close_and_refill(driver)
            raise StepAbort(step_name, cause=RuntimeError("VPN reset requested (flag 3)"))

        if verify:
            if not _wait_and_verify(driver, verify, county_name, case_id, step_name):
                v_desc = get_verifier_description(verify)
                curr_url = getattr(driver, "current_url", "unknown")
                log_message(
                    f"[{county_name}] [{case_id}] {step_name} verify failed: "
                    f"{v_desc} (URL: {curr_url})"
                )
                take_screenshot(driver, label=f"verify_fail_{step_name}", case_id=case_id)
                raise VerifyFailed(step_name, verifier=verify, verifier_desc=v_desc)

        elapsed = time.time() - start
        log_message(
            f"[{county_name}] [{case_id}] Step '{step_name}' done in {elapsed:.2f}s"
        )
        return True

    raise StepAbort(step_name)


# Keep old private alias for any existing callers
_run_step = run_step
