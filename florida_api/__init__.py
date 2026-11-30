"""Florida court scraping API and its vendored runtime helpers."""

# The API is also designed to be usable as a standalone checkout. Several
# legacy helper modules use top-level imports (``pipeline``, ``counties``,
# etc.); make those resolve only against this package's vendored directories.
from pathlib import Path
import sys

_PACKAGE_DIR = str(Path(__file__).resolve().parent)
_VENDOR_DIR = str(Path(_PACKAGE_DIR) / "_vendor")
for _path in (_PACKAGE_DIR, _VENDOR_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from florida_api.config import settings
from florida_api.counties import get_supported_counties, resolve_county_config
from florida_api.runner import run_florida_scrape
from florida_api.schemas import CountyListResponse, ScrapeRequest, ScrapeResponse
from florida_api.server import app

__all__ = [
    "app",
    "settings",
    "run_florida_scrape",
    "get_supported_counties",
    "resolve_county_config",
    "ScrapeRequest",
    "ScrapeResponse",
    "CountyListResponse",
]
