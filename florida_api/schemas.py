"""
florida_api/schemas.py
======================
Pydantic data models for API requests, responses, and county listing.
"""

from __future__ import annotations

from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class ScrapeRequest(BaseModel):
    """Payload for submitting a Florida court scraping job."""
    
    case_id: str = Field(
        ...,
        description="Court case or docket number (e.g. '2024-CA-001234')",
        examples=["2024-CA-001234"],
    )
    county: str = Field(
        ...,
        description="County name or alias code (e.g. 'bay', 'orange', 'broward', 'lee')",
        examples=["bay"],
    )
    output_dir: Optional[str] = Field(
        None,
        description="Optional custom base directory path for downloaded filings",
    )
    headless: bool = Field(
        True,
        description="Run browser in headless background mode (default: True)",
    )
    custom_keywords: Optional[List[str]] = Field(
        None,
        description="Optional list of keyword filters for filings to download",
    )
    custom_unwanted: Optional[List[str]] = Field(
        None,
        description="Optional list of unwanted keyword filters to exclude filings",
    )


class ScrapeResponse(BaseModel):
    """Result returned by the synchronous court scraping endpoint."""
    
    success: bool = Field(..., description="True if scraping completed successfully")
    case_id: str = Field(..., description="Target case or docket number")
    county: str = Field(..., description="Resolved county display name")
    county_key: Optional[str] = Field(None, description="Internal canonical county identifier")
    files_dir: Optional[str] = Field(None, description="Absolute directory path where filings were saved")
    downloaded_files: List[str] = Field(default_factory=list, description="Names of all downloaded files")
    file_count: int = Field(0, description="Total number of valid files downloaded")
    block_statuses: Dict[str, str] = Field(default_factory=dict, description="Pipeline step execution statuses")
    duration_seconds: float = Field(0.0, description="Total runtime of the scrape in seconds")
    error: Optional[str] = Field(None, description="Error message if scraping failed")


class CountyListResponse(BaseModel):
    """Supported counties listing response."""
    
    counties: List[str]
    total: int
