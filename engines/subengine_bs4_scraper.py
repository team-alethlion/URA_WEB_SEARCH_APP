"""
BeautifulSoup4 Direct Scraper – no API keys, no rate limits.
Includes dynamic text cleaner that removes navigation menus,
preserves key‑value pairs, and collapses excessive whitespace.

Usage:
    uv run engines/subengine_bs4_scraper.py --url "https://www.mtn.co.ug" --pretty
    uv run engines/subengine_bs4_scraper.py -q "mtn" --country UG --use-wikidata --pretty
"""
import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

# ---------------------------------------------------------------------------
# Cache (simple JSON file, optional – safe for serverless if not used)
# ---------------------------------------------------------------------------
CACHE_FILE = "bs4_scraper_cache.json"
CACHE_TTL_HOURS = 48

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
# 1. Get official website from Wikidata
# ---------------------------------------------------------------------------
def get_website_from_wikidata(query: str, country: Optional[str]) -> Optional[str]:
    """Resolve domain from Wikidata cache or live engine."""
    wd_cache_file = "wikidata_cache.json"
    if os.path.exists(wd_cache_file):
        try:
            with open(wd_cache_file) as f:
                wd = json.load(f)
            query_lower = query.lower()
            keys_to_try = []
            if country:
                keys_to_try.append(f"{query_lower}||{country.upper()}")
            keys_to_try.append(f"{query_lower}||ALL")
            for key in list(wd.keys()):
                if key.startswith(f"{query_lower}||") and key not in keys_to_try:
                    keys_to_try.append(key)
            for key in keys_to_try:
                entries = wd.get(key, {}).get("results", [])
                for e in entries:
                    url = e.get("official_website")
                    if url and "wikipedia" not in url:
                        return url.split(" ")[0].strip()
        except Exception:
            pass
    # Fallback: direct engine call
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from subengine_wikidata import search_company
        results = search_company(query, country)
        for r in results:
            url = r.get("official_website")
            if url and "wikipedia" not in url:
                return url.split(" ")[0].strip()
    except Exception:
        pass
    return None

# ---------------------------------------------------------------------------
# 2. HTTP fetching (no Tavily)
# ---------------------------------------------------------------------------
def fetch_html(url: str) -> Optional[str]:
    """Return the HTML string of a page, or None on failure."""
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; URA-Intel-Engine/1.0)"
    }
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.text
    except Exception as e:
        print(f"HTTP fetch error for {url}: {e}", file=sys.stderr)
        return None

# ---------------------------------------------------------------------------
# 3. Discover contact page from homepage HTML
# ---------------------------------------------------------------------------
def find_contact_url(base_url: str, html: str) -> str:
    """Return the most likely contact page URL found in the HTML."""
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        text = a.get_text(strip=True).lower()
        if "contact" in text or "contact" in href.lower():
            if href.startswith("mailto:") or href.startswith("tel:") or href == "#":
                continue
            return urljoin(base_url, href)
    # Fallback common paths
    for path in ["/contact", "/contact-us", "/about/contact", "/about-mtn/contact-us"]:
        candidate = urljoin(base_url, path)
        try:
            if requests.head(candidate, timeout=5).status_code == 200:
                return candidate
        except Exception:
            continue
    return urljoin(base_url, "/contact")

# ---------------------------------------------------------------------------
# 4. Dynamic text cleaner
# ---------------------------------------------------------------------------
COOKIE_LINES = {
    "this website uses cookies", "manage cookie preferences",
    "accept all cookies", "close", "search for:",
}

def html_to_text(html: str) -> list:
    """Extract raw text lines from HTML."""
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(separator="\n")
    return text.splitlines()

def text_to_markdown_summary(raw_lines: list) -> str:
    """
    Convert raw lines to a compact, deduplicated markdown summary.
    Removes navigation menus, cookie text, duplicate addresses, and boilerplate.
    """
    # ---- Step 1: strip and filter obvious noise ----
    stripped = []
    for line in raw_lines:
        s = line.strip()
        if not s:
            stripped.append("")
            continue
        low = s.lower()
        # Remove cookie/consent whole sentences and fragments
        if "cookie" in low and ("website uses" in low or "clicking" in low):
            continue
        if low in {"manage cookie preferences", "accept all cookies", "close",
                   "search for:", "learn more", "for all purposes.", "use of cookies"}:
            continue
        # Remove pure symbol lines / image alt text placeholders
        if s.startswith("![") and s.endswith("]"):
            continue
        stripped.append(s)

    # ---- Step 2: identify menu items and duplicate lines ----
    from collections import Counter
    # Use lower‑cased version for duplicate detection
    counts = Counter(s.lower() for s in stripped if s)
    menu_items = set()
    duplicate_lines = set()
    for line, cnt in counts.items():
        if not line:
            continue
        # Menu items: short (≤40 chars), appear ≥2 times, no sentence punctuation
        if len(line) <= 40 and cnt >= 2:
            if not any(punct in line for punct in {'.', ',', ':', ';', '?', '!'}):
                menu_items.add(line)
        # Highly duplicated lines (3+) – likely addresses or repeated headers
        if cnt >= 3:
            duplicate_lines.add(line)

    # ---- Step 3: rebuild text with collapsing and deduplication ----
    cleaned = []
    blank_count = 0
    seen_menu = set()
    seen_dup = set()

    for s in stripped:
        if s == "":
            blank_count += 1
            continue
        else:
            # Flush blanks: collapse 3+ consecutive blanks → 1 empty line
            if blank_count >= 3:
                if cleaned and cleaned[-1] != "":
                    cleaned.append("")
            elif blank_count >= 1:
                if cleaned and cleaned[-1] != "":
                    cleaned.append("")
            blank_count = 0

            low = s.lower()

            # Skip pure numbers (likely page counters)
            if s.isdigit() and len(s) <= 2:
                continue

            # Skip menu duplicates
            if low in menu_items:
                if low in seen_menu:
                    continue
                seen_menu.add(low)

            # Skip highly duplicated lines (keep first occurrence)
            if low in duplicate_lines:
                if low in seen_dup:
                    continue
                seen_dup.add(low)

            # Skip very short non‑alpha tokens
            if len(s) <= 1 and not s.isalpha():
                continue

            cleaned.append(s)

    # Remove trailing blank lines
    while cleaned and cleaned[-1] == "":
        cleaned.pop()

    # Build final text with double‑newline paragraph separation
    final_text = "\n\n".join(cleaned)
    # Collapse any remaining excessive newlines
    final_text = re.sub(r'\n{3,}', '\n\n', final_text)
    return final_text

# ---------------------------------------------------------------------------
# 5. Email & Phone extraction
# ---------------------------------------------------------------------------
def extract_emails(text: str) -> list:
    if not text:
        return []
    emails = []
    # mailto: links
    mailto_pattern = re.compile(r'mailto:([a-zA-Z0-9._%+\-@]+)', re.IGNORECASE)
    for match in mailto_pattern.finditer(text):
        addr = match.group(1).strip().lower()
        if '@' in addr and addr not in emails:
            emails.append(addr)
    # Generic email pattern
    generic_pattern = r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
    for match in re.finditer(generic_pattern, text):
        addr = match.group(0).strip().lower()
        if addr not in emails:
            emails.append(addr)
    return emails

def extract_phone_numbers(text: str) -> list:
    if not text:
        return []
    phone_pattern = re.compile(r'\+?[\d][\d\s\-\(\)\.]{5,}[\d]')
    found = phone_pattern.findall(text)
    cleaned = []
    seen = set()
    for num in found:
        num = num.strip()
        if '\n' in num:            # skip multi‑line artifacts
            continue
        digits_only = re.sub(r'[^\d]', '', num)
        if not (7 <= len(digits_only) <= 15):
            continue
        if len(digits_only) > 10 and not any(c in num for c in ' -()'):
            continue
        if num not in seen:
            seen.add(num)
            cleaned.append(num)
    return cleaned

# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------
def scrape_company(query: str = None, url: str = None, country: str = None,
                   use_cache: bool = True, use_wikidata: bool = False) -> dict:
    cache = load_cache() if use_cache else {}
    cache_key = url or f"{query}||{country or ''}"
    now = datetime.now(timezone.utc)

    if use_cache and cache_key in cache:
        entry = cache[cache_key]
        if (now - datetime.fromisoformat(entry["timestamp"])) < timedelta(hours=CACHE_TTL_HOURS):
            return entry["data"]

    # Determine target URL
    target_url = url
    if not target_url and use_wikidata and query:
        target_url = get_website_from_wikidata(query, country)
    if not target_url:
        return {"error": "Could not determine website URL."}

    # 1. Fetch homepage
    homepage_html = fetch_html(target_url)
    if not homepage_html:
        return {"error": "Failed to fetch homepage."}

    # 2. Find contact page
    contact_url = find_contact_url(target_url, homepage_html)

    # 3. Fetch contact page
    contact_html = fetch_html(contact_url) if contact_url else ""

    # 4. Extract text and build markdown summary
    homepage_raw_lines = html_to_text(homepage_html)
    contact_raw_lines = html_to_text(contact_html) if contact_html else []

    combined_raw = homepage_raw_lines + contact_raw_lines
    markdown_summary = text_to_markdown_summary(combined_raw)

    homepage_text = text_to_markdown_summary(homepage_raw_lines)
    contact_text = text_to_markdown_summary(contact_raw_lines) if contact_raw_lines else ""

    # 5. Extract emails and phones
    combined_text = homepage_text + "\n" + contact_text
    emails = extract_emails(combined_text)
    phones = extract_phone_numbers(combined_text)

    result = {
        "source_url": target_url,
        "contact_page_url": contact_url,
        "markdown_summary": markdown_summary,
        "homepage_text": homepage_text,
        "contact_page_text": contact_text,
        "emails": emails,
        "phone_numbers": phones,
    }

    if use_cache:
        cache[cache_key] = {"timestamp": now.isoformat(), "data": result}
        save_cache(cache)

    return result

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="BeautifulSoup4 Direct Scraper")
    parser.add_argument("-q", "--query", help="Company name")
    parser.add_argument("--url", help="Explicit website URL")
    parser.add_argument("--country", default=None, help="Country code (UG, ZA, etc.)")
    parser.add_argument("--use-wikidata", action="store_true", help="Use Wikidata to find website")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    if not args.query and not args.url:
        print("Provide --query or --url", file=sys.stderr)
        sys.exit(1)

    result = scrape_company(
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