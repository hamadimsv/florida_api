"""
florida_api/client.py
=====================
CLI test client to interact with the Florida Court Scraper FastAPI service.

Usage Examples:
---------------
    # Verify server health & supported counties:
    python florida_api/client.py --action health
    python florida_api/client.py --action counties

    # Run default scrape (Bay county):
    python florida_api/client.py

    # Scrape specific case with visible browser (headed):
    python florida_api/client.py --case "2024-CA-001234" --county bay --headed
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any, Dict, Optional
import requests

from florida_api.config import settings

DEFAULT_BASE_URL = f"http://127.0.0.1:{settings.PORT}"


def check_health(base_url: str = DEFAULT_BASE_URL) -> bool:
    """Verify that the FastAPI scraper service is online."""
    print(f"[*] Checking health at {base_url}/health ...")
    try:
        resp = requests.get(f"{base_url}/health", timeout=settings.HEALTH_TIMEOUT_SECONDS)
        if resp.status_code == 200:
            print(f" [+] Server is healthy: {resp.json()}")
            return True
        print(f" [-] Server returned HTTP {resp.status_code}: {resp.text}")
        return False
    except requests.exceptions.ConnectionError:
        print(f" [-] Could not connect to {base_url}.")
        print("     Please start the server first: python -m florida_api.server")
        return False


def get_supported_counties(base_url: str = DEFAULT_BASE_URL) -> Optional[Dict[str, Any]]:
    """Fetch and print supported Florida counties from the server."""
    print(f"[*] Fetching supported counties from {base_url}/api/counties ...")
    try:
        resp = requests.get(f"{base_url}/api/counties", timeout=settings.HEALTH_TIMEOUT_SECONDS)
        if resp.status_code == 200:
            data = resp.json()
            counties = data.get("counties", [])
            print(f" [+] Supported counties ({data.get('total', len(counties))} total):")
            sample = ", ".join(counties[:15]) + (" ..." if len(counties) > 15 else "")
            print(f"     {sample}")
            return data
        print(f" [-] Failed to fetch counties: HTTP {resp.status_code}")
        return None
    except Exception as exc:
        print(f" [-] Error retrieving counties: {exc}")
        return None


def scrape_case(
    case_id: str,
    county: str,
    base_url: str = DEFAULT_BASE_URL,
    headless: bool = True,
    output_dir: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Send a synchronous scrape request to the FastAPI server.
    Blocks until the browser pipeline concludes and returns downloaded documents.
    """
    endpoint = f"{base_url}/api/scrape/florida"
    payload: Dict[str, Any] = {
        "case_id": case_id,
        "county": county,
        "headless": headless,
    }
    if output_dir:
        payload["output_dir"] = output_dir

    print("\n" + "=" * 65)
    print(" FLORIDA COURT SCRAPER - REQUEST")
    print("=" * 65)
    print(f"  Target URL : {endpoint}")
    print(f"  Case ID    : {case_id}")
    print(f"  County     : {county}")
    print(f"  Headless   : {headless}")
    print("  Status     : Waiting for pipeline (browser is running)...")
    print("=" * 65)

    start_time = time.time()
    try:
        resp = requests.post(endpoint, json=payload, timeout=settings.CLIENT_TIMEOUT_SECONDS)
        elapsed = round(time.time() - start_time, 2)
        print(f"\n[*] Response received: HTTP {resp.status_code} ({elapsed}s)")

        if resp.status_code == 200:
            result = resp.json()
            print("\n[+] Scrape Result:")
            print(json.dumps(result, indent=2))

            if result.get("success"):
                print("\n" + "=" * 65)
                print(" SUCCESS - FILES DOWNLOADED")
                print("=" * 65)
                print(f"  Destination : {result.get('files_dir')}")
                print(f"  Count       : {result.get('file_count')} file(s)")
                for idx, fname in enumerate(result.get("downloaded_files", []), start=1):
                    print(f"   {idx}. {fname}")
                print("=" * 65)
            else:
                print(f"\n[-] Scrape finished with errors: {result.get('error')}")
            return result

        print(f"[-] Server returned error HTTP {resp.status_code}: {resp.text}")
        return None

    except requests.exceptions.Timeout:
        print(f"\n[-] Request timed out after {settings.CLIENT_TIMEOUT_SECONDS}s.")
    except Exception as exc:
        print(f"\n[-] Request failed: {exc}")
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="CLI test client for Florida Court Scraper FastAPI")
    parser.add_argument(
        "--action",
        choices=["health", "counties", "scrape", "all"],
        default="all",
        help="Operation to perform (default: all)",
    )
    parser.add_argument("--url", default=DEFAULT_BASE_URL, help=f"Base API URL (default: {DEFAULT_BASE_URL})")
    parser.add_argument("--case", default="2024-CA-000123", help="Case number / docket ID to scrape")
    parser.add_argument("--county", default="bay", help="County name or alias (e.g. bay, orange, broward, lee)")
    parser.add_argument("--headed", action="store_true", help="Launch browser with visible window")
    parser.add_argument("--output", default=None, help="Custom directory path for downloads")

    args = parser.parse_args()

    if args.action in ("health", "all"):
        if not check_health(args.url) and args.action == "all":
            sys.exit(1)

    if args.action in ("counties", "all"):
        get_supported_counties(args.url)

    if args.action in ("scrape", "all"):
        scrape_case(
            case_id=args.case,
            county=args.county,
            base_url=args.url,
            headless=not args.headed,
            output_dir=args.output,
        )


if __name__ == "__main__":
    main()
