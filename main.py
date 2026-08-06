import os
import logging
from flask import Flask, render_template, request, send_from_directory, jsonify
from flask_caching import Cache
from dotenv import load_dotenv, find_dotenv
from datetime import datetime

# Import the orchestrator (multi‑engine aggregator)
from engines.orchestrator import search_entity

# Setup Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

load_dotenv(find_dotenv())

app = Flask(__name__)
app.config['CACHE_TYPE'] = 'SimpleCache'
cache = Cache(app)
search_history = []

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IMAGE_FOLDER = os.path.join(BASE_DIR, "static/components")


@app.route('/components/<filename>')
def serve_image(filename):
    return send_from_directory(IMAGE_FOLDER, filename)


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

        # Check Flask cache
        cache_key = f"{query.lower()}::{jurisdiction or 'global'}"
        company_info = cache.get(cache_key)

        if not company_info:
            try:
                # Call the orchestrator – it runs GLEIF, Wikidata, and BS4 scraper
                company_info = search_entity(query=query, jurisdiction=jurisdiction)

                if company_info and company_info.get("business_name"):
                    company_info["timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    cache.set(cache_key, company_info, timeout=86400)

                    search_history.append({
                        "query": query,
                        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "source": "multi-engine",
                        "jurisdiction": jurisdiction or 'global'
                    })
                else:
                    company_info = None
                    error = f"No verified profile data could be retrieved for '{query}'. Please try another search or check your API configuration."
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