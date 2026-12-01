"""
florida_api/server.py
=====================
FastAPI application exposing synchronous Florida court scraping as a clean HTTP API.
"""

from __future__ import annotations

import threading
from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from florida_api.config import settings
from florida_api.counties import get_supported_counties, resolve_county_config
from florida_api.runner import run_florida_scrape
from florida_api.schemas import CountyListResponse, ScrapeRequest, ScrapeResponse

app = FastAPI(
    title=settings.API_TITLE,
    description=settings.API_DESCRIPTION,
    version=settings.API_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["System"])
def health_check():
    """Health check endpoint to verify API server is alive."""
    return {"status": "ok", "service": "florida-scraper-api", "version": settings.API_VERSION}


@app.get("/api/counties", response_model=CountyListResponse, tags=["Counties"])
def list_supported_counties():
    """List all supported Florida counties and alias keys."""
    counties = get_supported_counties()
    return CountyListResponse(counties=counties, total=len(counties))


@app.post(
    "/api/scrape/florida",
    response_model=ScrapeResponse,
    status_code=status.HTTP_200_OK,
    tags=["Scraper"],
)
def scrape_florida_case(request: ScrapeRequest):
    """
    Synchronously scrape and download court files for a given Florida case and county.
    This request blocks until the browser finishes downloading and returns the files list.
    """
    # Pre-validate county name before starting browser
    try:
        resolve_county_config(request.county)
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(val_err),
        )

    result_box: dict = {}
    error_box: list = []

    def _run_in_clean_thread() -> None:
        try:
            result_box["data"] = run_florida_scrape(
                case_id=request.case_id,
                county=request.county,
                output_dir=request.output_dir,
                headless=request.headless,
                custom_keywords=request.custom_keywords,
                custom_unwanted=request.custom_unwanted,
            )
        except Exception as exc:
            error_box.append(exc)

    thread = threading.Thread(target=_run_in_clean_thread, daemon=True)
    thread.start()
    thread.join()

    if error_box:
        raise error_box[0]
    return result_box["data"]


def start_server():
    """Entry point to launch the uvicorn development/production server."""
    import uvicorn
    print(f"Starting {settings.API_TITLE} on {settings.HOST}:{settings.PORT}...")
    uvicorn.run("florida_api.server:app", host=settings.HOST, port=settings.PORT, reload=False)


if __name__ == "__main__":
    start_server()
