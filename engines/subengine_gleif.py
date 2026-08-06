"""
GLEIF Sub‑Engine – Official company identity lookup
Usage:
    uv run subengine_gleif.py -q "mtn" --country UG
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import requests

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
GLEIF_API_URL = "https://api.gleif.org/api/v1/lei-records"
CACHE_FILE = "gleif_cache.json"
CACHE_TTL_HOURS = 72
MAX_RESULTS = 20

# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------
def _cache_key(query: str, country: str | None) -> str:
    """Generate unique cache key."""
    country_part = country.upper() if country else "ALL"
    return f"{query.lower()}||{country_part}"

def load_cache():
    if not os.path.exists(CACHE_FILE):
        return {}
    try:
        with open(CACHE_FILE, "r") as fh:
            data = json.load(fh)
    except (json.JSONDecodeError, IOError):
        return {}
    now = datetime.now(timezone.utc)
    cleaned = {}
    for key, entry in data.items():
        ts = datetime.fromisoformat(entry["timestamp"])
        if (now - ts) < timedelta(hours=CACHE_TTL_HOURS):
            cleaned[key] = entry
    if len(cleaned) != len(data):
        save_cache(cleaned)
    return cleaned

def save_cache(cache):
    with open(CACHE_FILE, "w") as fh:
        json.dump(cache, fh, indent=2)

# ---------------------------------------------------------------------------
# API request
# ---------------------------------------------------------------------------
def fetch_from_gleif(query: str, country: str | None = None, max_results: int = MAX_RESULTS) -> list:
    """
    Search LEI records by entity legal name, optionally filtered by country.
    Returns list of dicts with keys:
      lei, legal_name, status, city, country, postal_code, address_lines
    """
    # Base filters: wildcard search on legal name
    filters = [f"filter[entity.legalName]=*{query}*"]
    if country:
        filters.append(f"filter[entity.legalAddress.country]={country.upper()}")

    # Build initial URL with filters
    base_url = GLEIF_API_URL + "?" + "&".join(filters + [f"page[size]=50"])

    entities = []
    url = base_url

    while url and len(entities) < max_results:
        try:
            resp = requests.get(url, timeout=10)
            resp.raise_for_status()
            data = resp.json()
        except (requests.RequestException, json.JSONDecodeError) as exc:
            print(f"GLEIF API error: {exc}", file=sys.stderr)
            break

        for item in data.get("data", []):
            attrs = item.get("attributes", {})
            entity = attrs.get("entity", {})
            addr = entity.get("legalAddress", {})

            entities.append({
                "lei": attrs.get("lei"),
                "legal_name": entity.get("legalName", {}).get("name"),
                "status": attrs.get("registration", {}).get("status"),
                "city": addr.get("city"),
                "country": addr.get("country"),
                "postal_code": addr.get("postalCode"),
                "address_lines": addr.get("addressLines"),
            })

            if len(entities) >= max_results:
                break

        # Follow pagination link (if any)
        links = data.get("links", {})
        next_link = links.get("next")
        url = next_link if next_link else None

    return entities

# ---------------------------------------------------------------------------
# Main search function (with caching)
# ---------------------------------------------------------------------------
def search_company(query: str, country: str | None = None, use_cache: bool = True) -> list:
    """Return list of matching companies, possibly from cache."""
    cache = load_cache() if use_cache else {}
    ckey = _cache_key(query, country)
    now = datetime.now(timezone.utc)

    if use_cache and ckey in cache:
        entry = cache[ckey]
        ts = datetime.fromisoformat(entry["timestamp"])
        if (now - ts) < timedelta(hours=CACHE_TTL_HOURS):
            return entry["results"]

    results = fetch_from_gleif(query, country)
    if use_cache and results:
        cache[ckey] = {
            "timestamp": now.isoformat(),
            "results": results,
        }
        save_cache(cache)
    return results

# ---------------------------------------------------------------------------
# Command-line interface
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="GLEIF company search")
    parser.add_argument("-q", "--query", required=True, help="Company name to search")
    parser.add_argument("--country", default=None, help="Optional 2-letter country code (e.g. UG, US)")
    parser.add_argument("--no-cache", action="store_true", help="Force live API call")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON")
    args = parser.parse_args()

    results = search_company(args.query, country=args.country, use_cache=not args.no_cache)

    indent = 2 if args.pretty else None
    print(json.dumps(results, indent=indent))

if __name__ == "__main__":
    main()