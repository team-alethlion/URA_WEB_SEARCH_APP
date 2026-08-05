import pytest
import main
from main import app


@pytest.fixture
def client():
    app.config.update(TESTING=True)
    with app.test_client() as client:
        yield client


def test_home_page_renders(client):
    response = client.get('/')
    assert response.status_code == 200
    assert b'Entity Intelligence Engine' in response.data


def test_health_endpoint(client):
    response = client.get('/health')
    assert response.status_code == 200
    assert b'ura-webapp' in response.data


def test_search_history_is_displayed(client, monkeypatch):
    monkeypatch.setattr(
        main,
        "query_openrouter_intelligence",
        lambda query: {
            "business_name": "MTN Uganda",
            "url": "https://mtn.co.ug",
            "physical_address": "Kampala, Uganda",
            "phone_number": "+256 000 000000",
            "official_email": "info@mtn.co.ug",
            "industry": "Telecommunications",
            "opening_hours": "08:00 AM - 05:00 PM",
            "coordinates": "Lat: 0.3, Lng: 32.5",
            "description": "MTN Uganda Company Profile",
            "tin": "1000123456"
        }
    )
    monkeypatch.setattr(
        main,
        "fetch_company_news",
        lambda query: []
    )
    response = client.post('/', data={'company_name': 'MTN Uganda'})
    assert response.status_code == 200
    assert b'Audit Logs' in response.data
    assert b'MTN Uganda' in response.data


def test_query_openrouter_uses_configured_model(monkeypatch):
    captured = {}

    class DummyResponse:
        status_code = 200

        def json(self):
            return {
                "choices": [
                    {"message": {"content": '{"business_name": "Test Corp", "url": "https://test.example"}'}}
                ]
            }

    def fake_post(url, headers, json, timeout):
        captured["url"] = url
        captured["headers"] = headers
        captured["payload"] = json
        captured["timeout"] = timeout
        return DummyResponse()

    monkeypatch.setenv("OPEN_ROUTER", "test-openrouter-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
    monkeypatch.setattr(main.requests, "post", fake_post)

    result = main.query_openrouter_intelligence("MTN Uganda")

    assert result["business_name"] == "Test Corp"
    assert captured["headers"]["Authorization"] == "Bearer test-openrouter-key"
    assert captured["payload"]["model"] == "openai/gpt-4o-mini"


def test_fetch_opencorporates_data_parses_registry_response(monkeypatch):
    captured = {}

    class DummyResponse:
        status_code = 200

        def json(self):
            return {
                "results": {
                    "companies": [
                        {
                            "name": "Example Uganda Ltd",
                            "company_type": "Private Limited Company",
                            "registered_address_in_full": "Kampala, Uganda",
                            "jurisdiction_code": "ug",
                            "inactive": False,
                            "company_number": "12345"
                        }
                    ]
                }
            }

    def fake_get(url, params=None, timeout=10):
        captured["url"] = url
        captured["params"] = params
        captured["timeout"] = timeout
        return DummyResponse()

    monkeypatch.setattr(main.requests, "get", fake_get)

    result = main.fetch_opencorporates_data("Example Uganda")

    assert result["business_name"] == "Example Uganda Ltd"
    assert result["physical_address"] == "Kampala, Uganda"
    assert result["industry"] == "Private Limited Company"
    assert result["registration_number"] == "12345"
    assert result["jurisdiction"] == "ug"
    assert captured["params"]["q"] == "Example Uganda"


def test_gather_web_evidence_merges_tavily_and_apify_results(monkeypatch):
    monkeypatch.setenv("TAVILY_API_TOKEN", "tavily-test")
    monkeypatch.setenv("APIFY_API_TOKEN", "apify-test")

    class DummyResponse:
        def __init__(self, payload, status_code=200):
            self._payload = payload
            self.status_code = status_code

        def json(self):
            return self._payload

    def fake_post(url, json=None, timeout=15):
        if "tavily" in url:
            return DummyResponse({"results": [{"title": "Tavily result", "url": "https://example.com/tavily"}]})
        if "apify" in url:
            return DummyResponse({"defaultDatasetItems": [{"title": "Apify result", "url": "https://example.com/apify"}]})
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(main.requests, "post", fake_post)

    evidence = main.gather_web_evidence("Example Uganda")

    assert len(evidence) == 2
    assert any(item["source"] == "tavily" for item in evidence)
    assert any(item["source"] == "apify" for item in evidence)


def test_incomplete_profile_data_is_not_rendered_as_verified(client, monkeypatch):
    monkeypatch.setattr(
        main,
        "query_openrouter_intelligence",
        lambda query: {"business_name": "Example Corp"}
    )

    response = client.post('/', data={'company_name': 'Example Corp'})

    assert response.status_code == 200
    assert b'No verified profile data could be retrieved' in response.data
    assert b'Application status' not in response.data
    assert b'Data Confidence:' not in response.data
