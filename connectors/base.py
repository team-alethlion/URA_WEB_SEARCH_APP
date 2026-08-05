import logging
from abc import ABC, abstractmethod


class BaseConnector(ABC):
    """
    Base class every data connector inherits from.

    Gives the app a single, consistent interface (`fetch` / `safe_fetch`)
    regardless of which external source a connector talks to, and ensures
    a single connector failing (missing key, timeout, bad response) never
    crashes the whole intelligence pipeline.
    """

    name = "base"

    def __init__(self):
        self.configured = self._check_config()
        if not self.configured:
            logging.warning(f"[{self.name}] connector is not configured (missing credentials).")

    def _check_config(self) -> bool:
        """Override in subclasses to verify required env vars / tokens exist."""
        return True

    def is_available(self) -> bool:
        return self.configured

    @abstractmethod
    def fetch(self, query: str, **kwargs):
        """Run the connector for the given query. Implemented by subclasses."""
        raise NotImplementedError

    def safe_fetch(self, query: str, **kwargs):
        """Wraps fetch() so a single connector failure never breaks the pipeline."""
        if not self.configured:
            return self.empty_result()
        try:
            return self.fetch(query, **kwargs)
        except Exception as e:
            logging.error(f"[{self.name}] fetch error for '{query}': {str(e)}")
            return self.empty_result()

    def empty_result(self):
        """Default empty return value. Override for connectors that return a list."""
        return {}
