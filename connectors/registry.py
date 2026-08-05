import os
import requests
from .base import BaseConnector


class RegistryConnector(BaseConnector):
    """
    Fetches registry-backed company information (e.g. OpenCorporates).

    This is the "ground truth" source when available — if it returns a
    verified profile, the app should prefer it over AI-inferred data.
    """

    name = "registry"

    def _check_config(self) -> bool:
        self.api_key = os.getenv("OPENCORPORATES_API_KEY")
        # OpenCorporates search works unauthenticated at low rate limits,
        # so we don't hard-require a key here — just record whether one exists.
        return True

    def fetch(self, query: str, jurisdiction: str = None) -> dict:
        url = "https://api.opencorporates.com/v0.4/companies/search"
        # If no jurisdiction is provided, perform a global search by omitting
        # the `jurisdiction_code` parameter. This improves worldwide lookup
        # behavior instead of forcing 'ug' for every query.
        params = {"q": query, "per_page": 1}
        if jurisdiction:
            params["jurisdiction_code"] = jurisdiction
        if self.api_key:
            params["api_token"] = self.api_key

        response = requests.get(url, params=params, timeout=10)
        if response.status_code != 200:
            return {}

        companies = response.json().get("results", {}).get("companies", [])
        if not companies:
            return {}

        # OpenCorporates nests each match under a "company" key
        company = companies[0].get("company", companies[0])

        return {
            "business_name": company.get("name") or query.title(),
            "physical_address": company.get("registered_address_in_full") or "N/A",
            "industry": company.get("company_type") or "N/A",
            "registration_number": company.get("company_number") or "N/A",
            "jurisdiction": company.get("jurisdiction_code") or "N/A",
            "description": f"Registry-backed company profile for {query}.",
            "compliance": {
                "registration": "Active" if not company.get("inactive") else "Inactive",
                "status_color": "success" if not company.get("inactive") else "danger",
                "vat": "Unknown",
                "vat_color": "secondary",
                "lst": "Unknown",
                "lst_color": "secondary",
            },
            "risk": {"level": "Unknown", "color": "secondary", "score": 0, "flags": []},
            "tin": "N/A",
            "data_source": "registry",
        }
