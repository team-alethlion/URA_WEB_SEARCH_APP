"""
Wikidata Sub‑Engine – Clean company data (no duplicates, no medical studies)
Usage:
    uv run engines/subengine_wikidata.py -q "mtn" --country UG --pretty
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import requests

WIKIDATA_SPARQL_URL = "https://query.wikidata.org/sparql"
CACHE_FILE = "wikidata_cache.json"
CACHE_TTL_HOURS = 72
MAX_RESULTS = 10

# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------
def _cache_key(query, country):
    c = country.upper() if country else "ALL"
    return f"{query.lower()}||{c}"

def load_cache():
    if not os.path.exists(CACHE_FILE):
        return {}
    try:
        with open(CACHE_FILE) as fh:
            data = json.load(fh)
    except (json.JSONDecodeError, IOError):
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
    with open(CACHE_FILE, "w") as fh:
        json.dump(cache, fh, indent=2)

# ---------------------------------------------------------------------------
# SPARQL query – simpler, faster
# ---------------------------------------------------------------------------
def build_query(company_name, country_code=None):
    safe_name = company_name.replace('"', '\\"')
    business_filter = "?item wdt:P31 wd:Q4830453 ."
    name_filter = f'?item rdfs:label ?label . FILTER(CONTAINS(LCASE(?label), LCASE("{safe_name}")))'

    country_filter = ""
    if country_code:
        country_filter = f"""
        ?item wdt:P17 ?country .
        ?country wdt:P297 "{country_code.upper()}" .
        """

    query = f"""
    SELECT ?item
           (SAMPLE(?itemLabel) AS ?itemLabel)
           (SAMPLE(?website) AS ?website)
           (SAMPLE(?logo) AS ?logo)
           (SAMPLE(?industryLabel) AS ?industryLabel)
           (SAMPLE(?inception) AS ?inception)
           (SAMPLE(?headquartersLabel) AS ?headquartersLabel)
    WHERE {{
      {name_filter}
      {business_filter}
      {country_filter}
      # Explicit English label for the company
      ?item rdfs:label ?itemLabel . FILTER(LANG(?itemLabel) = "en")
      OPTIONAL {{ ?item wdt:P856 ?website . }}
      OPTIONAL {{ ?item wdt:P154 ?logo . }}
      OPTIONAL {{ ?item wdt:P452 ?industry . ?industry rdfs:label ?industryLabel . FILTER(LANG(?industryLabel) = "en") }}
      OPTIONAL {{ ?item wdt:P571 ?inception . }}
      OPTIONAL {{ ?item wdt:P159 ?headquarters . ?headquarters rdfs:label ?headquartersLabel . FILTER(LANG(?headquartersLabel) = "en") }}
    }}
    GROUP BY ?item
    LIMIT {MAX_RESULTS}
    """
    return query
# ---------------------------------------------------------------------------
# Fetch & clean
# ---------------------------------------------------------------------------
def fetch_from_wikidata(query, country=None):
    sparql = build_query(query, country)
    headers = {"User-Agent": "URA-Intelligence-Engine/1.0"}
    params = {"format": "json", "query": sparql}

    try:
        resp = requests.get(WIKIDATA_SPARQL_URL, params=params, headers=headers, timeout=30)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"Wikidata query error: {e}", file=sys.stderr)
        return []

    # Build results (already grouped by ?item, so no duplicates)
    results = []
    for b in data.get("results", {}).get("bindings", []):
        label = b.get("itemLabel", {}).get("value", "")
        website = b.get("website", {}).get("value")

        # Filter out obvious non-business items (clinical trials, studies)
        if any(term in label.lower() for term in ["study", "trial", "substudy"]):
            continue

        # If no website and label looks very long/academic, skip
        if not website and len(label) > 60:
            continue

        results.append({
            "wikidata_id": b.get("item", {}).get("value", "").split("/")[-1],
            "label": label,
            "official_website": website,
            "logo_url": b.get("logo", {}).get("value"),
            "industry": b.get("industryLabel", {}).get("value"),
            "inception": b.get("inception", {}).get("value"),
            "headquarters": b.get("headquartersLabel", {}).get("value"),
        })

    return results

# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------
def search_company(query, country=None, use_cache=True):
    cache = load_cache() if use_cache else {}
    ckey = _cache_key(query, country)
    now = datetime.now(timezone.utc)

    if use_cache and ckey in cache:
        entry = cache[ckey]
        if (now - datetime.fromisoformat(entry["timestamp"])) < timedelta(hours=CACHE_TTL_HOURS):
            return entry["results"]

    results = fetch_from_wikidata(query, country)
    if results:
        cache[ckey] = {"timestamp": now.isoformat(), "results": results}
        save_cache(cache)
    return results

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Wikidata company search (clean)")
    parser.add_argument("-q", "--query", required=True)
    parser.add_argument("--country", default=None)
    parser.add_argument("--no-cache", action="store_true", help="Force fresh query and ignore cache")
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    # If --no-cache, delete the cache file so we start fresh
    if args.no_cache and os.path.exists(CACHE_FILE):
        os.remove(CACHE_FILE)

    results = search_company(args.query, args.country, use_cache=not args.no_cache)
    indent = 2 if args.pretty else None
    print(json.dumps(results, indent=indent))

if __name__ == "__main__":
    main()