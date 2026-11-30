"""
florida_api/counties.py
=======================
County registry, alias mappings, and configuration resolution for Florida scraper.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List, Tuple


from config.county_config import COUNTY_CONFIGS

# Canonical alias mapping: alias -> canonical key in COUNTY_CONFIGS
COUNTY_KEY_MAP: Dict[str, str] = {
    # Florida counties
    "bay": "bay",
    "brevard": "brevard",
    "broward": "bw",
    "bw": "bw",
    "charlotte": "charlotte",
    "citrus": "citrus",
    "clay": "clay",
    "duval": "dv",
    "dv": "dv",
    "flagler": "flagler",
    "hillsborough": "hillsborough",
    "indian river": "indian_river",
    "indian_river": "indian_river",
    "indianriver": "indian_river",
    "ir": "indian_river",
    "lake": "lake",
    "lee": "lee",
    "manatee": "manatee",
    "marion": "marion",
    "miami": "md",
    "miami-dade": "md",
    "miami dade": "md",
    "md": "md",
    "okaloosa": "okaloosa",
    "orange": "oc",
    "oc": "oc",
    "osceola": "osceola",
    "palm": "pb",
    "palm beach": "pb",
    "palmbeach": "pb",
    "pb": "pb",
    "pasco": "pasco",
    "polk": "polk",
    "sarasota": "sarasota",
    "seminole": "seminole",
    "stjohns": "stjohns",
    "st johns": "stjohns",
    "st. johns": "stjohns",
    "volusia": "volusia",
    "vs": "volusia",
    # Additional states/counties configured in COUNTY_CONFIGS
    "franklin": "franklin",
    "montgomery": "montgomery",
    "ohio": "ohio",
    "ohio supreme": "ohio",
    "ohio_supreme": "ohio",
    "summit": "summit",
}


def get_supported_counties() -> List[str]:
    """Return a sorted list of all supported county names and aliases."""
    return sorted(list(COUNTY_KEY_MAP.keys()))


def resolve_county_config(county_input: str) -> Tuple[str, dict]:
    """
    Resolve a user-provided county string to (canonical_key, county_config_dict).
    
    Raises:
        ValueError: If the county name/alias is not supported.
    """
    cleaned = (county_input or "").strip().lower()
    canonical_key = COUNTY_KEY_MAP.get(cleaned)
    if not canonical_key or canonical_key not in COUNTY_CONFIGS:
        supported = ", ".join(sorted(COUNTY_KEY_MAP.keys()))
        raise ValueError(f"Unsupported county '{county_input}'. Supported counties: {supported}")
    return canonical_key, COUNTY_CONFIGS[canonical_key]
