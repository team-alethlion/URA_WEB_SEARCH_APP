"""
Abstract API Sub‑Engine – Company enrichment v2 (logo, industry, social, size)
Usage:
    uv run engines/subengine_abstract.py --domain "airbnb.com" --pretty
    uv run engines/subengine_abstract.py -q "mtn" --country UG --pretty
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests
from dotenv import load_dotenv, find_dotenv

load_dotenv(find_dotenv())

ABSTRACT_API_KEY = os.getenv("ABSTRACT_API_KEY")
CACHE_FILE = "abstract_cache.json"
CACHE_TTL_HOURS = 72

# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
def load_cache():
    if not os.path.exists(CACHE_FILE):
        return {}
    try:
        with open(CACHE_FILE) as f:
            data = json.load(f)
    except:
        return {}
    now = datetime.now(timezone.utc)
    cleaned = {}
    for k, v in data.items():
        if (now - datetime.fromisoformat(v["timestamp"])) < timedelta(hours=CACHE_TTL_HOURS):
            cleaned[k] = v
    if len(cleaned) != len(data):
        save_cache(cleaned)
    return cleaned

def save_cache(cache):
    with open(CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=2)

# ---------------------------------------------------------------------------
# Resolve domain from Wikidata
# ---------------------------------------------------------------------------
def get_domain_from_wikidata(query: str, country: Optional[str]) -> Optional[str]:
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from subengine_wikidata import search_company
        results = search_company(query, country)
        for r in results:
            url = r.get("official_website")
            if url and "wikipedia" not in url:
                domain = url.replace("https://", "").replace("http://", "").split("/")[0].strip()
                if domain:
                    return domain
    except Exception as e:
        print(f"Error resolving domain via Wikidata: {e}", file=sys.stderr)
    return None

# ---------------------------------------------------------------------------
# Abstract API v2 call
# ---------------------------------------------------------------------------
def fetch_company_by_domain(domain: str) -> dict:
    if not ABSTRACT_API_KEY:
        print("Missing ABSTRACT_API_KEY.", file=sys.stderr)
        return {}

    # v2 endpoint (no api_key in query string – uses header or query param)
    url = f"https://companyenrichment.abstractapi.com/v2/?api_key={ABSTRACT_API_KEY}&domain={domain}"
    try:
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        data = resp.json()

        # Map v2 fields to a standardised flat format
        return {
            "name": data.get("name"),
            "legal_name": data.get("legal_name"),
            "domain": data.get("domain"),
            "logo": data.get("logo_url") or data.get("logo"),
            "description": data.get("description"),
            "industry": data.get("industry"),
            "sector": data.get("sector"),
            "employees": data.get("employees_count") or data.get("employees"),
            "annual_revenue": data.get("annual_revenue"),
            "founded_year": data.get("founded_year"),
            "location": {
                "country": data.get("country"),
                "city": data.get("locality") or data.get("city"),
                "state": data.get("region") or data.get("state"),
                "postal_code": data.get("postal_code"),
            },
            "social": {
                "linkedin": data.get("linkedin_url"),
                "twitter": data.get("twitter_url"),
                "facebook": data.get("facebook_url"),
            },
            "tags": data.get("tags", []),
        }
    except Exception as e:
        print(f"Abstract API error: {e}", file=sys.stderr)
        return {}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def enrich_domain(domain: str = None, query: str = None, country: str = None,
                  use_cache: bool = True) -> dict:
    cache = load_cache() if use_cache else {}
    now = datetime.now(timezone.utc)

    if not domain and query:
        domain = get_domain_from_wikidata(query, country)
    if not domain:
        return {"error": "No domain provided and could not resolve via Wikidata."}

    cache_key = domain.lower()
    if use_cache and cache_key in cache:
        entry = cache[cache_key]
        if (now - datetime.fromisoformat(entry["timestamp"])) < timedelta(hours=CACHE_TTL_HOURS):
            return entry["data"]

    result = fetch_company_by_domain(domain)
    if result:
        if use_cache:
            cache[cache_key] = {"timestamp": now.isoformat(), "data": result}
            save_cache(cache)
        return result
    return {"error": f"No data returned for domain {domain}"}

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Abstract API Company Enrichment (v2)")
    parser.add_argument("--domain", help="Domain to enrich")
    parser.add_argument("-q", "--query", help="Company name (auto‑resolves domain via Wikidata)")
    parser.add_argument("--country", default=None, help="Country code for Wikidata lookup")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    if not args.domain and not args.query:
        print("Provide --domain or --query", file=sys.stderr)
        sys.exit(1)

    result = enrich_domain(
        domain=args.domain,
        query=args.query,
        country=args.country,
        use_cache=not args.no_cache,
    )
    indent = 2 if args.pretty else None
    print(json.dumps(result, indent=indent))

if __name__ == "__main__":
    main()