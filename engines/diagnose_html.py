"""
Diagnostic script – prints raw text line‑by‑line with repr to reveal \n patterns.
Usage:
    uv run engines/diagnose_html.py --url "https://www.mtn.co.ug"
"""
import argparse
import sys
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

def fetch_and_diagnose(url: str):
    headers = {"User-Agent": "Mozilla/5.0 (compatible; URA-Intel-Engine/1.0)"}
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        print(f"HTTP error: {e}", file=sys.stderr)
        sys.exit(1)

    soup = BeautifulSoup(resp.text, "html.parser")
    raw_text = soup.get_text()

    print(f"=== RAW TEXT from {url} ===")
    print(f"Total characters: {len(raw_text)}")
    print("--- Line‑by‑line with repr ---")
    for i, line in enumerate(raw_text.splitlines()):
        # Show line number and the repr (so \n, \t, etc. are visible)
        print(f"{i:04d}: {repr(line)}")

    # Also find and print contact link
    for a in soup.find_all("a", href=True):
        if "contact" in a.get_text(strip=True).lower():
            full = urljoin(url, a["href"].strip())
            print(f"\nContact link found: {full}")
            break

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    args = parser.parse_args()
    fetch_and_diagnose(args.url)