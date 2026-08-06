"""
Website Text Extractor – Scrapes a company's website, caches raw text, extracts emails & phone numbers
Usage:
    uv run engines/subengine_website_extractor.py -q "mtn" --country UG --use-wikidata --pretty
    uv run engines/subengine_website_extractor.py --url "https://www.mtn.co.ug" --pretty
"""
import argparse
import json
import os
import re
import sys
import html
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urljoin

import requests
from dotenv import load_dotenv, find_dotenv

load_dotenv(find_dotenv())

TAVILY_API_KEY = os.getenv("TAVILY_API_TOKEN")
CACHE_FILE = "website_extractor_cache.json"
CACHE_TTL_HOURS = 48

# ---------------------------------------------------------------------------
# Cache helpers (can be disabled for serverless environments)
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
# 1. Get official website from Wikidata (cache + direct API fallback)
# ---------------------------------------------------------------------------
def get_website_from_wikidata(query: str, country: Optional[str]) -> Optional[str]:
    """
    Try to obtain the official website for a company using the Wikidata engine.
    First checks the local cache file, then falls back to calling the engine directly.
    """
    # --- Try the local Wikidata cache first ---
    wd_cache_file = "wikidata_cache.json"
    if os.path.exists(wd_cache_file):
        try:
            with open(wd_cache_file) as f:
                wd = json.load(f)

            query_lower = query.lower()
            # Build keys to try
            keys_to_try = []
            if country:
                keys_to_try.append(f"{query_lower}||{country.upper()}")
            keys_to_try.append(f"{query_lower}||ALL")
            # Also scan all keys that start with the query
            for key in wd.keys():
                if key.startswith(f"{query_lower}||") and key not in keys_to_try:
                    keys_to_try.append(key)

            for key in keys_to_try:
                entries = wd.get(key, {}).get("results", [])
                print(f"[cache] Key '{key}': {len(entries)} entries", file=sys.stderr)
                for e in entries:
                    url = e.get("official_website")
                    if url and "wikipedia" not in url:
                        print(f"[cache] Found URL: {url}", file=sys.stderr)
                        return url.split(" ")[0].strip()
            print("[cache] No suitable URL found in Wikidata cache.", file=sys.stderr)
        except Exception as exc:
            print(f"[cache] Error reading Wikidata cache: {exc}", file=sys.stderr)

    # --- Fallback: call the Wikidata engine directly ---
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from subengine_wikidata import search_company

        print("[api] Querying Wikidata directly...", file=sys.stderr)
        results = search_company(query, country)
        for r in results:
            url = r.get("official_website")
            if url and "wikipedia" not in url:
                print(f"[api] Found URL: {url}", file=sys.stderr)
                return url.split(" ")[0].strip()
        print("[api] No suitable URL returned by Wikidata engine.", file=sys.stderr)
    except Exception as exc:
        print(f"[api] Could not use Wikidata engine: {exc}", file=sys.stderr)

    return None

# ---------------------------------------------------------------------------
# 2. Tavily search (last resort)
# ---------------------------------------------------------------------------
def search_website(query: str) -> Optional[str]:
    if not TAVILY_API_KEY:
        return None
    try:
        resp = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key": TAVILY_API_KEY,
                "query": f"{query} official website",
                "search_depth": "basic",
                "max_results": 3,
            },
            timeout=10,
        )
        resp.raise_for_status()
        for r in resp.json().get("results", []):
            url = r.get("url", "")
            if url and "wikipedia" not in url:
                return url
    except Exception as e:
        print(f"Tavily search error: {e}", file=sys.stderr)
    return None

# ---------------------------------------------------------------------------
# 3. Tavily Extract – get clean text from a page (detailed for full content)
# ---------------------------------------------------------------------------
def extract_page_text(url: str) -> str:
    if not TAVILY_API_KEY:
        return ""
    try:
        resp = requests.post(
            "https://api.tavily.com/extract",
            json={
                "api_key": TAVILY_API_KEY,
                "urls": [url],
                "extract_depth": "basic",     # free tier only supports basic
            },
            timeout=15,
        )
        resp.raise_for_status()
        pages = resp.json().get("results", [])
        if pages:
            return pages[0].get("raw_content", "")
    except Exception as e:
        print(f"Tavily Extract error: {e}", file=sys.stderr)
    return ""

# ---------------------------------------------------------------------------
# Text cleaner (runs before any URL / email / phone extraction)
# ---------------------------------------------------------------------------
def clean_extracted_text(text: str) -> str:
    """Normalise raw text from web scraping to remove common artifacts."""
    if not text:
        return ""
    # 1. Collapse multiple newlines/tabs into a single newline
    text = re.sub(r'[\t\r]+', ' ', text)
    text = re.sub(r'\n{2,}', '\n', text)
    # 2. Remove trailing punctuation from URLs (common Markdown artifact)
    #    e.g., "https://example.com/contact/)" -> "https://example.com/contact/"
    text = re.sub(r'(https?://\S+?)\)(\s|$)', r'\1\2', text)
    # 3. Strip excessive whitespace
    text = re.sub(r' {2,}', ' ', text)
    # 4. Decode HTML entities (Tavily usually handles this, but just in case)
    text = html.unescape(text)
    # 5. Trim leading/trailing whitespace
    return text.strip()

# ---------------------------------------------------------------------------
# 4. Email & Phone extraction (pure regex, no external API)
# ---------------------------------------------------------------------------
def extract_emails(text: str) -> list:
    """Return a deduplicated list of email addresses found in the text."""
    if not text:
        return []
    emails = []
    # 1. mailto: links (most reliable)
    mailto_pattern = re.compile(r'mailto:([a-zA-Z0-9._%+\-@]+)', re.IGNORECASE)
    for match in mailto_pattern.finditer(text):
        addr = match.group(1).strip().lower()
        if '@' in addr and addr not in emails:
            emails.append(addr)
    # 2. Generic email regex
    generic_pattern = r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
    for match in re.finditer(generic_pattern, text):
        addr = match.group(0).strip().lower()
        if addr not in emails:
            emails.append(addr)
    return emails

def extract_phone_numbers(text: str) -> list:
    """Return a deduplicated list of plausible phone numbers (any country)."""
    if not text:
        return []
    # Broad pattern: optional +, then digits, spaces, hyphens, parentheses, dots
    # minimum 7 chars total, end with digit
    phone_pattern = re.compile(
        r'\+?[\d][\d\s\-\(\)\.]{5,}[\d]'
    )
    found = phone_pattern.findall(text)

    cleaned = []
    seen = set()
    for num in found:
        num = num.strip()
        digits_only = re.sub(r'[^\d]', '', num)
        # Must have 7-15 digits
        if not (7 <= len(digits_only) <= 15):
            continue
        # Remove unformatted long digit strings (likely image dimensions, IDs)
        if len(digits_only) > 10 and not any(c in num for c in ' -()'):
            continue
        if num not in seen:
            seen.add(num)
            cleaned.append(num)
    return cleaned

# ---------------------------------------------------------------------------
# Helper – parse Markdown-style links from raw text
# ---------------------------------------------------------------------------
def parse_links(raw_text: str) -> list:
    """Extract all [label](url) pairs, even if the closing ) is missing."""
    pattern = re.compile(r'\[([^\]]+)\]\(([^\s\)]+)')  # stops at whitespace or )
    links = []
    for match in pattern.finditer(raw_text):
        label = match.group(1).strip()
        url = match.group(2).strip().rstrip(')')
        links.append({"label": label, "url": url})
    return links
# ---------------------------------------------------------------------------
# Helper – find the real contact page URL from the homepage text
# ---------------------------------------------------------------------------
def find_contact_url(base_url: str, homepage_text: str) -> str:
    """
    Look for a contact‑page link in the homepage text.
    First checks Markdown links for "contact" in the label,
    then falls back to href / plain URL searches.
    """
    # 1. Use Markdown links (most common and reliable)
    links = parse_links(homepage_text)
    for link in links:
        if "contact" in link["label"].lower():
            return urljoin(base_url, link["url"])

    # 2. Try to find an href containing "contact"
    hrefs = re.findall(r'href="([^"]*)"', homepage_text)
    contact_hrefs = [l for l in hrefs if 'contact' in l.lower()]
    if contact_hrefs:
        for link in contact_hrefs:
            link = link.rstrip(')')
            if link.startswith('http'):
                return link
            elif link.startswith('/'):
                return urljoin(base_url, link)

    # 3. Search for any plain URL containing "contact"
    url_pattern = re.compile(r'https?://[^\s<>"]*?contact[^\s<>"]*', re.IGNORECASE)
    found_urls = url_pattern.findall(homepage_text)
    if found_urls:
        found_url = found_urls[0].rstrip(')')
        return found_url

    # 4. Fallback: common paths
    candidates = [
        '/contact-us', '/contact', '/about/contact', '/about-mtn/contact-us',
        '/get-in-touch', '/support', '/help'
    ]
    for cand in candidates:
        candidate_url = urljoin(base_url, cand)
        try:
            resp = requests.head(candidate_url, timeout=5)
            if resp.status_code == 200:
                return candidate_url
        except Exception:
            pass

    # 5. Ultimate fallback
    return urljoin(base_url, '/contact')

# ---------------------------------------------------------------------------
# Main pipeline – returns raw text + extracted emails + phone numbers
# ---------------------------------------------------------------------------
def extract_company_text(query: str = None, url: str = None, country: str = None,
                         use_cache: bool = True, use_wikidata: bool = False) -> dict:
    cache = load_cache() if use_cache else {}
    cache_key = url or f"{query}||{country or ''}"
    now = datetime.now(timezone.utc)

    if use_cache and cache_key in cache:
        entry = cache[cache_key]
        if (now - datetime.fromisoformat(entry["timestamp"])) < timedelta(hours=CACHE_TTL_HOURS):
            return entry["data"]

    # Determine URL
    target_url = url
    if not target_url and use_wikidata and query:
        target_url = get_website_from_wikidata(query, country)
    if not target_url and query:
        target_url = search_website(query)

    if not target_url:
        return {"error": "Could not determine website URL."}

    # Scrape homepage first – keep raw text for link discovery
    raw_main = extract_page_text(target_url)
    # Find the real contact page using the raw homepage (Markdown links intact)
    contact_url = find_contact_url(target_url, raw_main or "")
    # Fetch the contact page
    raw_contact = extract_page_text(contact_url) if contact_url else ""

    # Clean both texts for display and extraction
    main_text = clean_extracted_text(raw_main or "")
    contact_text = clean_extracted_text(raw_contact or "")

    # Combine text for extraction
    combined_text = main_text + "\n" + contact_text
    emails = extract_emails(combined_text)
    phone_numbers = extract_phone_numbers(combined_text)

    result = {
        "source_url": target_url,
        "contact_page_url": contact_url,   # helpful for debugging
        "homepage_text": main_text,
        "contact_page_text": contact_text,
        "emails": emails,
        "phone_numbers": phone_numbers,
    }

    if not main_text and not contact_text:
        result["error"] = "No content extracted from website."

    if use_cache:
        cache[cache_key] = {"timestamp": now.isoformat(), "data": result}
        save_cache(cache)

    return result

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Website Text Extractor with Emails & Phone Numbers")
    parser.add_argument("-q", "--query", help="Company name")
    parser.add_argument("--url", help="Explicit website URL")
    parser.add_argument("--country", default=None, help="Country code (UG, ZA, etc.)")
    parser.add_argument("--use-wikidata", action="store_true", help="Get website URL from Wikidata engine")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    if not args.query and not args.url:
        print("Provide --query or --url", file=sys.stderr)
        sys.exit(1)

    result = extract_company_text(
        query=args.query,
        url=args.url,
        country=args.country,
        use_cache=not args.no_cache,
        use_wikidata=args.use_wikidata,
    )
    indent = 2 if args.pretty else None
    print(json.dumps(result, indent=indent))

if __name__ == "__main__":
    main()