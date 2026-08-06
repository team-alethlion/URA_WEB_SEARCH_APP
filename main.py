import os
import logging
import json
import requests
from flask import Flask, render_template, request, send_from_directory, jsonify
from flask_caching import Cache
from dotenv import load_dotenv, find_dotenv
from datetime import datetime

# Setup Logging for Audit Trails
logging.basicConfig(
    level=logging.INFO,
    filename='ura_app.log',
    format='%(asctime)s - %(levelname)s - %(message)s'
)

# Automatically locate and load the nearest .env file
load_dotenv(find_dotenv())

app = Flask(__name__)
app.config['CACHE_TYPE'] = 'SimpleCache'
cache = Cache(app)
search_history = []

# Absolute path to the components folder containing the images
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IMAGE_FOLDER = os.path.join(BASE_DIR, "static/components")

# Load API Keys securely from environment / .env
OPENROUTER_API_KEY = None
OPENROUTER_MODEL = None
NEWS_API_KEY = None
TAVILY_API_TOKEN = None
APIFY_API_TOKEN = None
USE_MOCK_DATA = False


def load_runtime_config():
    global OPENROUTER_API_KEY, OPENROUTER_MODEL, NEWS_API_KEY, TAVILY_API_TOKEN, APIFY_API_TOKEN
    global USE_MOCK_DATA
    OPENROUTER_API_KEY = os.getenv('OPEN_ROUTER')
    OPENROUTER_MODEL = os.getenv('OPENROUTER_MODEL', 'google/gemini-2.5-flash:free')
    NEWS_API_KEY = os.getenv('NEWS_API_KEY')
    TAVILY_API_TOKEN = os.getenv('TAVILY_API_TOKEN')
    APIFY_API_TOKEN = os.getenv('APIFY_API_TOKEN')
    USE_MOCK_DATA = os.getenv('USE_MOCK_DATA', '0').lower() in {'1', 'true', 'yes'}


load_runtime_config()

if not OPENROUTER_API_KEY:
    logging.warning("OPEN_ROUTER API key is missing or could not be read.")
if not NEWS_API_KEY:
    logging.warning("NEWS_API_KEY is missing or could not be read from .env.")


@app.route('/components/<filename>')
def serve_image(filename):
    return send_from_directory(IMAGE_FOLDER, filename)


def fetch_company_news(query: str) -> list:
    """Fetches real-time news articles mentioning the company using NewsAPI."""
    if not NEWS_API_KEY:
        return []
    try:
        url = "https://newsapi.org/v2/everything"
        params = {
            "q": query,
            "apiKey": NEWS_API_KEY,
            "language": "en",
            "sortBy": "relevancy",
            "pageSize": 5
        }
        response = requests.get(url, params=params, timeout=5)
        if response.status_code == 200:
            data = response.json()
            return data.get("articles", [])
    except Exception as e:
        logging.error(f"NewsAPI fetch error for '{query}': {str(e)}")
    return []


def gather_web_evidence(query: str) -> list:
    """Collects web evidence from Tavily and Apify for a query, without assuming it is verified."""
    load_runtime_config()
    evidence = []

    if TAVILY_API_TOKEN:
        try:
            tavily_response = requests.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": TAVILY_API_TOKEN,
                    "query": query,
                    "search_depth": "basic",
                    "max_results": 3,
                },
                timeout=15,
            )
            if tavily_response.status_code == 200:
                for item in tavily_response.json().get("results", []):
                    evidence.append({
                        "source": "tavily",
                        "title": item.get("title") or "Untitled",
                        "url": item.get("url") or "",
                        "content": item.get("content") or "",
                    })
        except Exception as e:
            logging.error(f"Tavily fetch error for '{query}': {str(e)}")

    if APIFY_API_TOKEN:
        try:
            apify_response = requests.post(
                "https://api.apify.com/v2/acts/epctex~google-search-scraper/run-sync?token=" + APIFY_API_TOKEN,
                json={"queries": [query], "maxResults": 3},
                timeout=20,
            )
            if apify_response.status_code == 200:
                payload = apify_response.json()
                items = payload.get("defaultDatasetItems", [])
                for item in items:
                    evidence.append({
                        "source": "apify",
                        "title": item.get("title") or "Untitled",
                        "url": item.get("url") or "",
                        "content": item.get("description") or "",
                    })
        except Exception as e:
            logging.error(f"Apify fetch error for '{query}': {str(e)}")

    return evidence


def query_openrouter_intelligence(query: str) -> dict:
    """Uses OpenRouter API to fetch AI-generated corporate intelligence for a target company."""
    load_runtime_config()

    # Mock data pathway for testing
    if USE_MOCK_DATA and query and 'mtn' in query.lower():
        return {
            "business_name": "MTN Uganda Ltd",
            "url": "https://www.mtn.co.ug",
            "physical_address": "Plot 9 Kampala Road, Kampala",
            "phone_number": "+256 414 123456",
            "official_email": "info@mw.mtn",
            "industry": "Telecommunications",
            "opening_hours": "8:00 AM - 5:00 PM",
            "coordinates": "Lat: 0.3136, Lng: 32.5811",
            "description": "Leading telecommunications operator in Uganda.",
            "tin": "1000123456",
            "compliance": {
                "registration": "Active",
                "status_color": "success",
                "vat": "Registered",
                "vat_color": "success",
                "lst": "Registered",
                "lst_color": "success",
            },
            "risk": {"level": "Low Risk", "color": "success", "score": 10, "flags": []},
            "directors": [],
            "associated_entities": [],
            "social_profile": {
                "platform": "X / LinkedIn",
                "handle": "@mtnug",
                "follower_count": "450K",
                "engagement_metrics": "5.4%",
                "post_captions": [],
                "video_url": "",
                "comments_count": 0
            }
        }

    if not OPENROUTER_API_KEY:
        logging.warning("OpenRouter query skipped because OPEN_ROUTER is not configured.")
        return {}

    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost:5001",
        "X-Title": "URA Enterprise Intelligence Engine"
    }

    prompt = f"""
    You are an AI intelligence assistant for the Uganda Revenue Authority (URA).
    Provide corporate intelligence for the entity: "{query}".

    Important: Only include information that is supported by the available evidence. If details are unknown, unavailable, or uncertain, return empty strings or null values rather than guessing. Do not invent websites, phone numbers, addresses, directors, TINs, risk levels, or social media details.

    Return strictly raw JSON format without markdown ticks or formatting blocks. Do not wrap the JSON in ```json or any other formatting. Output a single, parseable JSON object with these fields and nested structure:
    - "business_name": Canonical corporate name of the entity in Uganda or globally.
    - "url": Official website domain or representative link (e.g. "[https://mtn.co.ug](https://mtn.co.ug)").
    - "physical_address": Physical head office location in Kampala or Uganda.
    - "phone_number": Official contact telephone.
    - "official_email": Official corporate email.
    - "industry": Sector or main line of business.
    - "opening_hours": Operational hours summary.
    - "coordinates": Lat and Lng coordinates string (e.g. "Lat: 0.3476, Lng: 32.5825").
    - "description": High-level operational scope summary.
    - "tin": The 10-digit Uganda Tax Identification Number (TIN) if known. If not known, output "N/A".
    - "compliance": An object containing:
      - "registration": Legal status (e.g. "Active", "Inactive", "Suspended", "Deregistered").
      - "status_color": Bootstrap text/badge color: "success" for active, "danger" for inactive/deregistered, "warning" for suspended/disputed.
      - "vat": Value Added Tax registration status (e.g. "Registered", "Not Registered", "Exempt").
      - "vat_color": Bootstrap color: "success" if registered, "secondary" if not.
      - "lst": Local Service Tax registration status (e.g. "Registered", "Not Registered").
      - "lst_color": Bootstrap color: "success" if registered, "secondary" if not.
    - "risk": An object containing:
      - "level": Risk assessment classification (e.g. "Low Risk", "Medium Risk", "High Risk").
      - "color": Bootstrap color corresponding to level: "success" (Low), "warning" (Medium), "danger" (High).
      - "score": Integer score from 0 (lowest risk) to 100 (highest risk).
      - "flags": A list of strings describing risk flags or compliance notices (e.g. "Pending tax audits", "Unverified address details"). If none, output an empty list [].
    - "directors": A list of objects representing current beneficial owners/directors, each containing:
      - "name": Full name of the director.
      - "role": Corporate role or position.
      - "shareholding": Ownership percentage (e.g. "40%", "10%").
      - "nationality": Nationality of the director.
    - "associated_entities": A list of objects representing related or linked corporate entities, each containing:
      - "name": Associated company name.
      - "link_type": Relationship link type (e.g. "Subsidiary", "Parent Company", "Shared Director").
    - "social_profile": An object containing:
      - "platform": Main platforms used (e.g. "X / LinkedIn / Facebook").
      - "handle": Official social handle (e.g. "@mtnug").
      - "follower_count": Follower count summary (e.g. "450K").
      - "engagement_metrics": e.g. "5.4% Engagement Rate".
      - "post_captions": A list of 2 recent sample promotional or corporate captions representing their actual social media presence.
      - "video_url": Link to an official corporate video if available, otherwise empty "".
      - "comments_count": Estimated comment volume or interaction count (integer).
    """

    payload = {
        "model": OPENROUTER_MODEL,
        "messages": [
            {"role": "system",
             "content": "You output only valid, parseable JSON objects with zero conversational text, comments, or code block formatting ticks (```json ... ```)."},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.2
    }

    try:
        res = requests.post(url, headers=headers, json=payload, timeout=15)
        if res.status_code == 200:
            content = res.json()['choices'][0]['message']['content'].strip()
            # Sanitize response if LLM enclosed it in markdown block fences anyway
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            return json.loads(content.strip())
        else:
            logging.error(f"OpenRouter API returned status code {res.status_code}: {res.text}")
    except Exception as e:
        logging.error(f"OpenRouter API execution error for query '{query}': {str(e)}")

    return {}


def is_meaningful_value(value) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip()) and value.strip().upper() not in {"N/A", "UNKNOWN", "UNAVAILABLE", "NULL", ""}
    if isinstance(value, (list, dict)):
        return bool(value)
    return True


def has_verified_profile(data: dict) -> bool:
    if not isinstance(data, dict):
        return False

    business_name = is_meaningful_value(data.get("business_name"))
    if not business_name:
        return False

    meaningful_fields = [
        is_meaningful_value(data.get("url")),
        is_meaningful_value(data.get("physical_address")),
        is_meaningful_value(data.get("phone_number")),
        is_meaningful_value(data.get("official_email")),
        is_meaningful_value(data.get("industry")),
        is_meaningful_value(data.get("description")),
    ]

    return sum(1 for present in meaningful_fields if present) >= 2


def is_verified_after_enrichment(company_info: dict) -> bool:
    """Apply verification rules after supplementary evidence is attached.

    Requires >=3 meaningful core fields OR at least one external evidence
    source (news, web_evidence, website_details).
    """
    if not isinstance(company_info, dict):
        return False

    core_fields = [
        is_meaningful_value(company_info.get("url")),
        is_meaningful_value(company_info.get("physical_address")),
        is_meaningful_value(company_info.get("phone_number")),
        is_meaningful_value(company_info.get("official_email")),
        is_meaningful_value(company_info.get("industry")),
        is_meaningful_value(company_info.get("description")),
    ]

    meaningful_count = sum(1 for f in core_fields if f)
    has_external = bool(company_info.get('web_evidence')) or bool(company_info.get('news')) or bool(
        company_info.get('website_details'))

    return meaningful_count >= 3 or (meaningful_count >= 2 and has_external)


def get_intelligence_score(data: dict) -> int:
    """Computes an audit confidence score based on the completeness of retrieved profile details."""
    score = 50
    if data.get("url") and data.get("url") != "N/A":
        score += 15
    if data.get("phone_number") and data.get("phone_number") != "N/A":
        score += 15
    if data.get("official_email") and data.get("official_email") != "N/A":
        score += 10
    if data.get("physical_address") and data.get("physical_address") != "N/A":
        score += 10
    return min(score, 100)


def sanitize_intelligence_data(data: dict, query: str) -> dict:
    """Sanitizes the response dictionary to ensure template fields exist without inventing missing facts."""
    if not has_verified_profile(data):
        return {}

    tin_val = data.get("tin")
    if not is_meaningful_value(tin_val):
        tin_val = "N/A"

    sanitized = {
        "business_name": data.get("business_name") or query.title(),
        "url": data.get("url") or "N/A",
        "physical_address": data.get("physical_address") or "N/A",
        "phone_number": data.get("phone_number") or "N/A",
        "official_email": data.get("official_email") or "N/A",
        "industry": data.get("industry") or "N/A",
        "registration_number": data.get("registration_number") or "N/A",
        "jurisdiction": data.get("jurisdiction") or "N/A",
        "opening_hours": data.get("opening_hours") or "N/A",
        "coordinates": data.get("coordinates") or "N/A",
        "description": data.get("description") or "No verified description available.",
        "tin": tin_val,
        "data_source": data.get("data_source") or "openrouter"
    }

    # Compliance nested dictionary
    comp = data.get("compliance") or {}
    sanitized["compliance"] = {
        "registration": comp.get("registration") or "Unknown",
        "status_color": comp.get("status_color") or "secondary",
        "vat": comp.get("vat") or "Unknown",
        "vat_color": comp.get("vat_color") or "secondary",
        "lst": comp.get("lst") or "Unknown",
        "lst_color": comp.get("lst_color") or "secondary"
    }

    # Risk nested dictionary
    risk = data.get("risk") or {}
    sanitized["risk"] = {
        "level": risk.get("level") or "Unknown",
        "color": risk.get("color") or "secondary",
        "score": risk.get("score") if risk.get("score") is not None else 0,
        "flags": risk.get("flags") or []
    }

    # Directors beneficial ownership list
    sanitized["directors"] = data.get("directors") or []

    # Associated entities list
    sanitized["associated_entities"] = data.get("associated_entities") or []

    # Social Profile nested dictionary
    social = data.get("social_profile") or {}
    sanitized["social_profile"] = {
        "platform": social.get("platform") or "N/A",
        "handle": social.get("handle") or "N/A",
        "follower_count": social.get("follower_count") or "N/A",
        "engagement_metrics": social.get("engagement_metrics") or "N/A",
        "post_captions": social.get("post_captions") or [],
        "video_url": social.get("video_url") or "",
        "comments_count": social.get("comments_count") or 0
    }

    return sanitized


@app.route('/', methods=['GET', 'POST'])
def index():
    company_info = None
    error = None

    selected_jurisdiction = None
    if request.method == 'POST':
        query = request.form.get('company_name', '').strip()
        raw_jur = request.form.get('jurisdiction', '')
        selected_jurisdiction = raw_jur.strip() if raw_jur is not None else ''
        jurisdiction = selected_jurisdiction if selected_jurisdiction else None

        if not query:
            return render_template('index.html', error="Please enter a valid entity name.",
                                   selected_jurisdiction=selected_jurisdiction)

        # Check Cache
        cache_key = f"{query.lower()}::{jurisdiction or 'global'}"
        company_info = cache.get(cache_key)

        if not company_info:
            try:
                web_evidence = gather_web_evidence(query)
                openrouter_data = query_openrouter_intelligence(query)

                if openrouter_data:
                    company_info = sanitize_intelligence_data(openrouter_data, query)
                    if company_info:
                        # Enrich and verify profile
                        company_info["news"] = fetch_company_news(query)
                        company_info["web_evidence"] = web_evidence
                        verified = is_verified_after_enrichment(company_info)

                        if verified:
                            conf = get_intelligence_score(company_info)
                            company_info["confidence"] = conf
                            company_info["timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                            cache.set(cache_key, company_info, timeout=86400)

                            search_history.append({
                                "query": query,
                                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                "source": "openrouter",
                                "jurisdiction": jurisdiction or 'global'
                            })
                        else:
                            company_info = None
                            if not OPENROUTER_API_KEY:
                                error = f"No verified profile data could be retrieved for '{query}'. The service is not configured with a live data source yet."
                            else:
                                error = f"No sufficiently verified profile data could be inferred for '{query}'. Try refining the query or enabling more connectors."
                    else:
                        if not OPENROUTER_API_KEY:
                            error = f"No verified profile data could be retrieved for '{query}'. The service is not configured with a live data source yet."
                        else:
                            error = f"No verified profile data could be retrieved for '{query}'. Please verify the entity name or try again later."
                else:
                    if not OPENROUTER_API_KEY:
                        error = f"No verified profile data could be retrieved for '{query}'. The service is not configured with a live data source yet."
                    else:
                        error = f"Failed to retrieve verification data for '{query}'. Please verify the entity name or check API connectivity."
            except Exception as e:
                logging.error(f"Error processing query '{query}': {str(e)}")
                error = "An error occurred while compiling entity intelligence. Please try again."

    history = list(reversed(search_history[-8:]))
    return render_template('index.html', info=company_info, error=error, history=history,
                           selected_jurisdiction=selected_jurisdiction)


@app.route('/health')
def health():
    return jsonify({"status": "ok", "service": "ura-webapp"})



application = app 

if __name__ == '__main__':
    port = int(os.getenv('PORT', '5001'))
    debug_mode = os.getenv('FLASK_DEBUG', '0').lower() in {'1', 'true', 'yes'}
    app.run(host='0.0.0.0', port=port, debug=debug_mode)