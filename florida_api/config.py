"""
florida_api/config.py
=====================
Centralized configuration settings for the Florida Scraper API.
"""

from __future__ import annotations

import os
from pathlib import Path
from dataclasses import dataclass
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")



@dataclass(frozen=True)
class Settings:
    """Application settings and environment variable bindings."""
    
    API_TITLE: str = "Florida Court Scraper API"
    API_DESCRIPTION: str = "Synchronous HTTP API for downloading court filings across Florida counties."
    API_VERSION: str = "1.0.0"
    
    # Server host and port
    HOST: str = os.getenv("FLORIDA_API_HOST", "0.0.0.0")
    PORT: int = int(os.getenv("FLORIDA_API_PORT", "8500"))
    
    # Storage settings
    DEFAULT_OUTPUT_DIR: Path = PROJECT_ROOT / "downloaded_files"
    
    # Scraper timeouts (seconds)
    CLIENT_TIMEOUT_SECONDS: int = int(os.getenv("FLORIDA_CLIENT_TIMEOUT", "600"))
    HEALTH_TIMEOUT_SECONDS: int = int(os.getenv("FLORIDA_HEALTH_TIMEOUT", "5"))


settings = Settings()
