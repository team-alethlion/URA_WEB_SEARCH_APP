import os
import requests
from .base import BaseConnector


class WebConnector(BaseConnector):
    """
    Aggregates general web search evidence from Tavily and Apify.

    This deliberately returns raw, unverified evidence (snippets + source
    links) rather than a structured profile — the LLM reasoning layer or
    the analyst decides what to trust.
    """

    name = "web"

    def _check_config(self) -> bool:
        self.tavily_token = os.getenv("TAVILY_API_TOKEN")
        self.apify_token = os.getenv("APIFY_API_TOKEN")
        return bool(self.tavily_token or self.apify_token)

    def empty_result(self):
        return []

    def fetch(self, query: str, max_results: int = 3) -> list:
        evidence = []
        evidence.extend(self._fetch_tavily(query, max_results))
        evidence.extend(self._fetch_apify(query, max_results))
        return evidence

    def _fetch_tavily(self, query: str, max_results: int) -> list:
        if not self.tavily_token:
            return []
        results = []
        response = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key": self.tavily_token,
                "query": query,
                "search_depth": "basic",
                "max_results": max_results,
            },
            timeout=15,
        )
        if response.status_code == 200:
            for item in response.json().get("results", []):
                results.append({
                    "source": "tavily",
                    "title": item.get("title") or "Untitled",
                    "url": item.get("url") or "",
                    "content": item.get("content") or "",
                })
        return results

    def _fetch_apify(self, query: str, max_results: int) -> list:
        if not self.apify_token:
            return []
        results = []
        response = requests.post(
            f"https://api.apify.com/v2/acts/epctex~google-search-scraper/run-sync?token={self.apify_token}",
            json={"queries": [query], "maxResults": max_results},
            timeout=20,
        )
        if response.status_code == 200:
            items = response.json().get("defaultDatasetItems", [])
            for item in items:
                results.append({
                    "source": "apify",
                    "title": item.get("title") or "Untitled",
                    "url": item.get("url") or "",
                    "content": item.get("description") or "",
                })
        return results
