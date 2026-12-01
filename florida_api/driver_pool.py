"""
florida_api/driver_pool.py
==========================
Driver lifecycle management and pool shims for the standalone scraper runner.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger("florida_api.driver_pool")


class DummyDriverPool:
    """
    Minimal DriverPool shim for FloridaPipelineContext.
    Avoids overhead of maintaining persistent idle browser pools;
    each synchronous scrape request initializes and terminates its driver explicitly,
    and recreates a fresh driver if the orchestrator requests a retry.
    """

    def __init__(
        self,
        driver: Any = None,
        config: Optional[dict] = None,
        headless: bool = True,
        files_dir: Optional[str] = None,
    ):
        self.driver = driver
        self.config = config
        self.headless = headless
        self.files_dir = files_dir

    def release_driver(self, driver: Any) -> None:
        pass

    def reset_vpn_pool(self, driver: Any) -> None:
        pass

    def close_and_refill(self, driver: Any) -> Any:
        close_driver(driver)
        if not self.config:
            return driver
        new_driver = create_driver(self.config, headless=self.headless)
        if self.files_dir:
            try:
                new_driver.files_dir = self.files_dir
            except Exception:
                pass
            try:
                from download.download_monitor import set_download_dir
                set_download_dir(new_driver, self.files_dir)
            except Exception as exc:
                logger.warning(f"Could not set download directory on refilled driver: {exc}")
        self.driver = new_driver
        return new_driver


def create_driver(config: dict, headless: bool = True) -> Any:
    """
    Instantiate the appropriate browser automation driver based on county config.
    """
    engine = config.get("engine", "").lower()
    if engine == "scrapling":
        from browser.scrapling_driver import ScraplingDriver
        driver = ScraplingDriver(headless=headless)
        driver.start()
        return driver
    else:
        from browser.driver_helpers import setup_driver
        driver = setup_driver(headless)
        return driver


def close_driver(driver: Optional[Any]) -> None:
    """Safely terminate and quit the browser automation driver."""
    if driver is None:
        return
    try:
        driver.quit()
    except Exception as exc:
        logger.warning(f"Error while quitting driver: {exc}")
