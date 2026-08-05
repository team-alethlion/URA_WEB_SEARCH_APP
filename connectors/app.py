import os
import logging
import json
import requests
from flask import Flask, render_template, request, send_from_directory, jsonify
from flask_caching import Cache
from dotenv import load_dotenv, find_dotenv
from datetime import datetime

from connectors import (
    NewsConnector,
    RegistryConnector,
    SocialConnector,
    WebConnector,
    WebsiteConnector,
)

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

# --- Data connectors -----------------------------------------------------
# Each connector owns its own credential loading, request logic, and
# graceful-failure behaviour. The app just calls .safe_fetch() on each.
news_connector = NewsConnector()
registry_connector = RegistryConnector()
social_connector = SocialConnector()
web_connector = WebConnector()
website_connector = WebsiteConnector()

# --- LLM reasoning layer (OpenRouter) --------------------------------
# This isn't a raw data connector — it's the interpretation layer that
# turns aggregated evidence into a structured entity profile.
OPENROUTER_API_KEY = None
OPENROUTER_MODEL = None


def load_openrouter_config():
    global OPENROUTER_API_KEY, OPENROUTER_MODEL
    OPENROUTER_API_KEY = os.getenv('OPEN_ROUTER')
    OPENROUTER_MODEL = os.getenv('OPENROUTER_MODEL', 'google/gemini-2.5-flash:free')


load_openrouter_config()

if not OPENROUTER_API_KEY:
    logging.warning("OPEN_ROUTER API key is missing or could not be read.")


@app.route('/components/<filename>')
def serve_image(filename):
    return send_from_directory(IMAGE_FOLDER, filename)


def query_openrouter_intelligence(query: str) -> dict:
    """Uses OpenRouter API to fetch AI-generated corporate intelligence for a target company."""
    load_openrouter_config()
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
    - "url": Official website domain or representative link (e.g. "https://mtn.co.ug").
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

    # Social Profile nested dictionary (AI-inferred, kept separate from
    # the social_connector's live search evidence in "social_evidence")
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


def enrich_with_supplementary_connectors(company_info: dict, query: str) -> dict:
    """Attaches news, web evidence, social evidence and live website metadata
    to an already-sanitized profile, using the connectors package."""
    company_info["news"] = news_connector.safe_fetch(query)
    company_info["web_evidence"] = web_connector.safe_fetch(query)
    company_info["social_evidence"] = social_connector.safe_fetch(query)

    site_url = company_info.get("url")
    if site_url and site_url != "N/A":
        company_info["website_details"] = website_connector.safe_fetch(query, url=site_url)
    else:
        company_info["website_details"] = {}

    return company_info


@app.route('/', methods=['GET', 'POST'])
def index():
    company_info = None
    error = None

    if request.method == 'POST':
        query = request.form.get('company_name', '').strip()
        if not query:
            return render_template('index.html', error="Please enter a valid entity name.")

        # Check Cache
        company_info = cache.get(query.lower())

        if not company_info:
            try:
                registry_data = registry_connector.safe_fetch(query)
                openrouter_data = query_openrouter_intelligence(query) if not registry_data else {}

                if registry_data:
                    company_info = sanitize_intelligence_data(registry_data, query)
                    source = "registry"
                elif openrouter_data:
                    company_info = sanitize_intelligence_data(openrouter_data, query)
                    source = "openrouter"
                else:
                    company_info = None
                    source = None

                if company_info:
                    company_info = enrich_with_supplementary_connectors(company_info, query)
                    conf = get_intelligence_score(company_info)
                    company_info["confidence"] = conf
                    company_info["timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                    cache.set(query.lower(), company_info, timeout=86400)

                    search_history.append({
                        "query": query,
                        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "source": source
                    })
                else:
                    if not OPENROUTER_API_KEY and not registry_connector.is_available():
                        error = f"No verified profile data could be retrieved for '{query}'. The service is not configured with a live data source yet."
                    else:
                        error = f"No verified profile data could be retrieved for '{query}'. Please verify the entity name or try again later."
            except Exception as e:
                logging.error(f"Error processing query '{query}': {str(e)}")
                error = "An error occurred while compiling entity intelligence. Please try again."

    history = list(reversed(search_history[-8:]))
    return render_template('index.html', info=company_info, error=error, history=history)


@app.route('/health')
def health():
    connector_status = {
        "news": news_connector.is_available(),
        "registry": registry_connector.is_available(),
        "social_media": social_connector.is_available(),
        "web": web_connector.is_available(),
        "website": website_connector.is_available(),
        "openrouter": bool(OPENROUTER_API_KEY),
    }
    return jsonify({"status": "ok", "service": "ura-webapp", "connectors": connector_status})


if __name__ == '__main__':
    port = int(os.getenv('PORT', '5001'))
    debug_mode = os.getenv('FLASK_DEBUG', '0').lower() in {'1', 'true', 'yes'}
    app.run(host='0.0.0.0', debug=debug_mode, port=port)
