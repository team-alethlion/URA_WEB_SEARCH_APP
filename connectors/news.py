import os
import requests
from .base import BaseConnector


class NewsConnector(BaseConnector):
    """Fetches real-time news coverage mentioning an entity, via NewsAPI."""

    name = "news"

    def _check_config(self) -> bool:
        self.api_key = os.getenv("NEWS_API_KEY")
        return bool(self.api_key)

    def empty_result(self):
        return []

    def fetch(self, query: str, page_size: int = 5) -> list:
        url = "https://newsapi.org/v2/everything"
        params = {
            "q": query,
            "apiKey": self.api_key,
            "language": "en",
            "sortBy": "relevancy",
            "pageSize": page_size,
        }
        response = requests.get(url, params=params, timeout=5)
        if response.status_code == 200:
            return response.json().get("articles", [])
        return []
