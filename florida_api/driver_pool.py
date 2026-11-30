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
    each synchronous scrape request initializes and terminates its driver explicitly.
    """

    def __init__(self, driver: Any = None):
        self.driver = driver

    def release_driver(self, driver: Any) -> None:
        pass

    def reset_vpn_pool(self, driver: Any) -> None:
        pass

    def close_and_refill(self, driver: Any) -> Any:
        return driver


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
