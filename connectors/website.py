import re
import requests
from bs4 import BeautifulSoup
from .base import BaseConnector


class WebsiteConnector(BaseConnector):
    """
    Inspects a specific entity's official website (once a URL is known,
    e.g. from the registry or web connector) and extracts basic public
    metadata: page title, meta description, and any contact details
    visible on the homepage.
    """

    name = "website"

    def _check_config(self) -> bool:
        return True  # No API key required — plain HTTP fetch.

    def empty_result(self):
        return {}

    def fetch(self, query: str, url: str = None) -> dict:
        if not url or url.upper() == "N/A":
            return {}
        if not url.startswith("http"):
            url = f"https://{url}"

        headers = {"User-Agent": "Mozilla/5.0 (compatible; URA-EntityIntelligence/1.0)"}
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code != 200:
            return {}

        soup = BeautifulSoup(response.text, "html.parser")

        title = soup.title.string.strip() if soup.title and soup.title.string else ""
        description_tag = soup.find("meta", attrs={"name": "description"})
        description = (
            description_tag["content"].strip()
            if description_tag and description_tag.get("content")
            else ""
        )

        text = soup.get_text(" ", strip=True)
        emails = re.findall(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", text)
        phones = re.findall(r"\+?\d[\d ()\-]{7,}\d", text)

        return {
            "url": url,
            "page_title": title,
            "meta_description": description,
            "detected_emails": list(dict.fromkeys(emails))[:3],
            "detected_phones": list(dict.fromkeys(phones))[:3],
            "data_source": "website",
        }
