import os
import requests
from .base import BaseConnector


class SocialConnector(BaseConnector):
    """
    Gathers surface-level social media presence signals for an entity.

    Uses Tavily restricted to major social domains as a lightweight,
    provider-agnostic approach — no separate social API needed. Swap in a
    dedicated Apify social-media actor here later if deeper metrics
    (follower counts, engagement rates) are required.
    """

    name = "social_media"
    SOCIAL_DOMAINS = ["linkedin.com", "twitter.com", "x.com", "facebook.com", "instagram.com"]

    def _check_config(self) -> bool:
        self.tavily_token = os.getenv("TAVILY_API_TOKEN")
        return bool(self.tavily_token)

    def empty_result(self):
        return []

    def fetch(self, query: str, max_results: int = 3) -> list:
        response = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key": self.tavily_token,
                "query": f"{query} official social media profile",
                "search_depth": "basic",
                "max_results": max_results,
                "include_domains": self.SOCIAL_DOMAINS,
            },
            timeout=15,
        )
        results = []
        if response.status_code == 200:
            for item in response.json().get("results", []):
                results.append({
                    "platform": self._detect_platform(item.get("url", "")),
                    "title": item.get("title") or "Untitled",
                    "url": item.get("url") or "",
                    "content": item.get("content") or "",
                })
        return results

    def _detect_platform(self, url: str) -> str:
        url = url.lower()
        if "linkedin" in url:
            return "LinkedIn"
        if "twitter" in url or "x.com" in url:
            return "X (Twitter)"
        if "facebook" in url:
            return "Facebook"
        if "instagram" in url:
            return "Instagram"
        return "Unknown"
