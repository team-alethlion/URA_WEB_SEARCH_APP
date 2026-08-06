"""
Central Orchestrator – aggregates all sub‑engines, handles failures gracefully.
Now uses the BS4 direct scraper instead of Tavily/Abstract.
Usage (from Flask):
    from engines.orchestrator import search_entity
    info = search_entity(query="mtn", jurisdiction="ug")

CLI test:
    uv run engines/orchestrator.py -q "mtn" --country UG --pretty
"""
import argparse
import json
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Optional

# Conditional imports for both direct execution and package import
try:
    from .subengine_gleif import search_company as gleif_search
    from .subengine_wikidata import search_company as wikidata_search
    from .subengine_bs4_scraper import scrape_company as bs4_scrape
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from subengine_gleif import search_company as gleif_search
    from subengine_wikidata import search_company as wikidata_search
    from subengine_bs4_scraper import scrape_company as bs4_scrape

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

def _safe_call(engine_name, func, *args, **kwargs):
    """Call a sub‑engine function, return None on any failure."""
    try:
        result = func(*args, **kwargs)
        logger.info(f"[{engine_name}] returned {type(result)} with keys: {list(result.keys()) if isinstance(result, dict) else 'N/A'}")
        return result
    except Exception as e:
        logger.warning(f"Engine {engine_name} failed: {e}")
        return None

def search_entity(query: str, jurisdiction: Optional[str] = None) -> dict:
    """
    Run all available sub‑engines and merge their results into a single profile.
    """
    results = {}
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {
            executor.submit(
                _safe_call, "gleif", gleif_search,
                query, jurisdiction, False
            ): "gleif",
            executor.submit(
                _safe_call, "wikidata", wikidata_search,
                query, jurisdiction, False
            ): "wikidata",
            executor.submit(
                _safe_call, "bs4_scraper", bs4_scrape,
                query=query, country=jurisdiction, use_cache=False, use_wikidata=True
            ): "bs4_scraper",
        }
        for future in as_completed(futures):
            engine = futures[future]
            try:
                results[engine] = future.result()
            except Exception as e:
                logger.warning(f"Engine {engine} unexpected error: {e}")
                results[engine] = None

    # Debug: print raw results summary
    logger.info("Raw results summary:")
    for k, v in results.items():
        if isinstance(v, dict):
            logger.info(f"{k}: {json.dumps(v, indent=2)[:500]}")
        elif isinstance(v, list):
            logger.info(f"{k}: list with {len(v)} items")
        else:
            logger.info(f"{k}: {v}")

    return _merge_results(query, results, jurisdiction)

def _merge_results(query: str, results: dict, jurisdiction: Optional[str]) -> dict:
    """Combine engine outputs into the template‑compatible info dictionary."""
    profile = {
        "business_name": query.title(),
        "url": "N/A",
        "physical_address": "N/A",
        "phone_number": "N/A",
        "official_email": "N/A",
        "industry": "N/A",
        "opening_hours": "N/A",
        "coordinates": "N/A",
        "description": "No verified description available.",
        "tin": "N/A",
        "compliance": {
            "registration": "Unknown",
            "status_color": "secondary",
            "vat": "Unknown",
            "vat_color": "secondary",
            "lst": "Unknown",
            "lst_color": "secondary",
        },
        "risk": {"level": "Unknown", "color": "secondary", "score": 0, "flags": []},
        "directors": [],
        "associated_entities": [],
        "social_profile": {
            "platform": "N/A",
            "handle": "N/A",
            "follower_count": "N/A",
            "engagement_metrics": "N/A",
            "post_captions": [],
            "video_url": "",
            "comments_count": 0,
        },
        "confidence": 0,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "data_source": "multi-engine",
        "markdown_summary": "",   # new: rich details from the website
    }

    # --- Merge GLEIF (legal name, address, status) ---
    gleif_data = results.get("gleif")
    if gleif_data and isinstance(gleif_data, list) and len(gleif_data) > 0:
        entity = gleif_data[0]
        profile["business_name"] = entity.get("legal_name") or profile["business_name"]
        addr_parts = entity.get("address_lines", [])
        if entity.get("city"):
            addr_parts.append(entity["city"])
        if addr_parts:
            profile["physical_address"] = ", ".join(addr_parts)
        profile["compliance"]["registration"] = "Active" if entity.get("status") == "ISSUED" else "Inactive"
        profile["compliance"]["status_color"] = "success" if entity.get("status") == "ISSUED" else "danger"

    # --- Merge Wikidata (industry, website, inception) ---
    wd_data = results.get("wikidata")
    if wd_data and isinstance(wd_data, list) and len(wd_data) > 0:
        entity = wd_data[0]
        if entity.get("official_website") and profile["url"] == "N/A":
            profile["url"] = entity["official_website"]
        if entity.get("industry"):
            profile["industry"] = entity["industry"]
        if profile["physical_address"] == "N/A" and entity.get("headquarters"):
            profile["physical_address"] = entity["headquarters"]
        if entity.get("inception"):
            profile["description"] = f"Founded: {entity['inception']}"

    # --- Merge BS4 Scraper (email, phone, address, markdown) ---
    bs4_data = results.get("bs4_scraper")
    if bs4_data and isinstance(bs4_data, dict):
        # Emails
        emails = bs4_data.get("emails", [])
        if emails:
            profile["official_email"] = emails[0]
        # Phones
        phones = bs4_data.get("phone_numbers", [])
        if phones:
            profile["phone_number"] = phones[0]
        # Address fallback from contact page (if GLEIF missing)
        if profile["physical_address"] == "N/A" and bs4_data.get("contact_page_text"):
            import re
            match = re.search(r"Physical address\s*(.*?)\n", bs4_data["contact_page_text"], re.IGNORECASE)
            if match:
                profile["physical_address"] = match.group(1).strip()
        # Rich markdown summary for "More Details"
        profile["markdown_summary"] = bs4_data.get("markdown_summary", "")

    # Confidence score
    fields = ["url", "physical_address", "phone_number", "official_email", "industry"]
    filled = sum(1 for f in fields if profile[f] != "N/A")
    profile["confidence"] = min(filled * 20, 100)

    return profile

# ---------------------------------------------------------------------------
# CLI for direct testing
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Test the multi-engine orchestrator")
    parser.add_argument("-q", "--query", required=True)
    parser.add_argument("--country", default=None, help="2-letter country code (e.g. UG)")
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    result = search_entity(query=args.query, jurisdiction=args.country)
    indent = 2 if args.pretty else None
    print(json.dumps(result, indent=indent))

if __name__ == "__main__":
    main()