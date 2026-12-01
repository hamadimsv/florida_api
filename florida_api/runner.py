"""
florida_api/runner.py
=====================
Core execution engine for the Florida Court Scraper API.
Executes the Florida court scraping pipeline for a specific case and county synchronously,
downloading filings to disk without any GUI, SocketIO, or NJ prechecking dependencies.
"""

from __future__ import annotations

import logging
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.settings import DEFAULT_KEYWORDS_LIST, DEFAULT_UNWANTED_LIST
from florida_api.config import settings
from florida_api.counties import (
    COUNTY_KEY_MAP,
    get_supported_counties,
    resolve_county_config,
)
from florida_api.driver_pool import (
    DummyDriverPool,
    close_driver,
    create_driver,
)
from pipeline.base import BlockStatus, FloridaPipelineContext
from pipeline.blocks import (
    DownloadFilesBlock,
    NavigateToFilesBlock,
    NavigateToSearchBlock,
    NavigateToUrlBlock,
    SearchCaseNumberBlock,
)
from pipeline.orchestrator import PipelineOrchestrator
from state import state

logger = logging.getLogger("florida_api.runner")
if not logger.handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
    )


def _prepare_environment(
    case_id: str,
    county_name: str,
    canonical_key: str,
    output_dir: Optional[str],
    custom_keywords: Optional[List[str]],
    custom_unwanted: Optional[List[str]],
) -> Path:
    """Initialize destination folder and scraper state dictionaries."""
    base_dir = Path(output_dir) if output_dir else settings.DEFAULT_OUTPUT_DIR
    safe_case = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in case_id)
    files_dir = base_dir / f"{canonical_key}_{safe_case}"
    files_dir.mkdir(parents=True, exist_ok=True)

    state.report_cases[case_id] = {
        "Case number": case_id,
        "County": county_name,
        "county": county_name,
        "status": "Starting",
        "files": [],
        "case_type": "",
        "court_case_status": "",
    }

    keywords = list(custom_keywords if custom_keywords is not None else DEFAULT_KEYWORDS_LIST)
    if "affidavit" in keywords:
        keywords.remove("affidavit")
    state.keyword_list = keywords
    state.unwanted_list = list(custom_unwanted if custom_unwanted is not None else DEFAULT_UNWANTED_LIST)

    return files_dir


def run_florida_scrape(
    case_id: str,
    county: str,
    output_dir: Optional[str] = None,
    headless: bool = True,
    custom_keywords: Optional[List[str]] = None,
    custom_unwanted: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Synchronously runs the Florida court scraping pipeline for a case and county.
    """
    start_time = time.time()
    case_id_clean = case_id.strip()

    canonical_key, county_cfg = resolve_county_config(county)
    county_name = county_cfg.get("county_name", canonical_key)

    files_dir = _prepare_environment(
        case_id=case_id_clean,
        county_name=county_name,
        canonical_key=canonical_key,
        output_dir=output_dir,
        custom_keywords=custom_keywords,
        custom_unwanted=custom_unwanted,
    )

    driver = None
    driver_pool = None
    block_records: Dict[str, str] = {}

    def on_status_change(cid: str, block_name: str, status: BlockStatus):
        block_records[block_name] = status.value
        logger.info(f"[{cid}] [{block_name}] -> {status.value}")

    try:
        logger.info(f"Starting scrape for Case={case_id_clean}, County={county_name} (key={canonical_key})")
        driver = create_driver(county_cfg, headless=headless)
        driver_pool = DummyDriverPool(
            driver,
            config=county_cfg,
            headless=headless,
            files_dir=str(files_dir),
        )

        # Set driver download directory
        try:
            driver.files_dir = str(files_dir)
        except Exception:
            pass

        try:
            from download.download_monitor import set_download_dir
            set_download_dir(driver, str(files_dir))
        except Exception as exc:
            logger.warning(f"Could not set download directory via helper: {exc}")

        # Construct Florida pipeline context
        ctx = FloridaPipelineContext(
            case_id=case_id_clean,
            config=county_cfg,
            driver=driver,
            driver_pool=driver_pool,
            files_dir=str(files_dir),
            cached_matching_rows=None,
        )

        # Orchestrate Florida blocks
        orchestrator = PipelineOrchestrator(
            blocks=[
                NavigateToUrlBlock(),
                NavigateToSearchBlock(),
                SearchCaseNumberBlock(),
                NavigateToFilesBlock(),
                DownloadFilesBlock(),
            ],
            on_status_change=on_status_change,
        )

        orchestrator.run(ctx)

        # Collect downloaded files from files_dir
        downloaded = [
            f.name for f in files_dir.iterdir()
            if f.is_file() and not f.name.endswith((".tmp", ".crdownload", ".log"))
        ]

        duration = round(time.time() - start_time, 2)
        logger.info(f"Scrape finished for Case={case_id_clean} in {duration}s. Downloaded {len(downloaded)} files.")

        return {
            "success": True,
            "case_id": case_id_clean,
            "county": county_name,
            "county_key": canonical_key,
            "files_dir": str(files_dir),
            "downloaded_files": downloaded,
            "file_count": len(downloaded),
            "block_statuses": block_records,
            "duration_seconds": duration,
            "error": None,
        }

    except Exception as exc:
        duration = round(time.time() - start_time, 2)
        err_msg = f"{type(exc).__name__}: {str(exc)}"
        logger.error(
            f"Failed scraping Case={case_id_clean}, County={county_name}: {err_msg}\n{traceback.format_exc()}"
        )
        return {
            "success": False,
            "case_id": case_id_clean,
            "county": county_name,
            "county_key": canonical_key,
            "files_dir": str(files_dir),
            "downloaded_files": [],
            "file_count": 0,
            "block_statuses": block_records,
            "duration_seconds": duration,
            "error": err_msg,
        }
    finally:
        active_driver = driver_pool.driver if driver_pool is not None else driver
        close_driver(active_driver)
