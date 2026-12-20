# 💧 Hydro Sales Agent

A conversational sales assistant that sizes **Hydroenergiser** and **Hydro-soft** water treatment systems for homes, farms, dairies and businesses in India, and gives an exact price.

The LLM is used only for what it's good at: understanding messy natural language and writing a friendly reply. Everything that must be correct (groundwater TDS lookup, product selection and pricing) is plain, deterministic Python, so the agent cannot hallucinate a model or a price.

## How it works

```
User message
   │
   ▼
1. Extract      Groq LLM → strict JSON (location, TDS, pipe size, daily litres, pump hours, use case)
   │            parsed leniently: "3/4 inch", "25mm", "around 500", "Farm" all understood
   ▼
2. Derive       flow rate (LPH) = daily litres ÷ pump hours
   ▼
3. TDS          user-provided, or geocode the location (Nominatim) and query a hand-written
   │            KD-tree over ~15,000 CGWB groundwater samples for the nearest reading
   ▼
4. Route        TDS ≤ 650 ppm → Hydroenergiser by pipe size (+ filter accessory)
   │            TDS > 650 ppm → Hydro-soft by flow rate (smallest unit that fits)
   │            several models fit → ask the user; the choice is taken only from the user's own words
   ▼
5. Reply        Groq LLM turns the deterministic result into a short reply;
                the UI renders options and the quote as cards from the same data
```

## Tech stack

- **Backend:** FastAPI, Pydantic
- **LLM:** Groq (`openai/gpt-oss-20b` for extraction, `openai/gpt-oss-120b` for replies; both configurable)
- **Spatial:** custom KD-tree (`core/kdtree.py`), geopy / Nominatim geocoding
- **Frontend:** dependency-free HTML/CSS/JS served by FastAPI: chat, use-case starters, a live "water profile" panel with a TDS gauge, clickable product options and quote cards
- **Data:** CGWB groundwater quality PDF → CSV → pickled KD-tree; product catalogue in JSON

## Run locally

```bash
python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt

copy .env.example .env           # macOS/Linux: cp .env.example .env
# then put your key from https://console.groq.com/keys into .env

uvicorn api.main:app --reload
```

Open http://127.0.0.1:8000. The API docs are at `/docs`, and `/health` is a health check.

### Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

The tests stub out Groq and the geocoder, so they need no API key or network.

## Deploy (Docker, single service)

The frontend and API ship together as one container, so there's one URL and no CORS setup.

```bash
docker build -t hydro-agent .
docker run -p 8000:8000 -e GROQ_API_KEY=your_key hydro-agent
```

**Render (one click):** the repo includes a `render.yaml` blueprint. In the Render dashboard, choose **New → Blueprint**, select this repo and branch, and enter `GROQ_API_KEY` when prompted. The free plan sleeps after about 15 minutes idle, so the first request after that takes around a minute.

The same image also works on **Railway**, **Fly.io**, **Google Cloud Run** or **Hugging Face Spaces (Docker)**. Point the service at this repo's `Dockerfile` and set the `GROQ_API_KEY` secret. The container listens on `$PORT` (default 8000).

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY` | (required) | Groq API key |
| `EXTRACTION_MODEL` | `openai/gpt-oss-20b` | Model for JSON extraction |
| `RESPONSE_MODEL` | `openai/gpt-oss-120b` | Model for customer replies |
| `RATE_LIMIT_PER_MINUTE` | `15` | Chat requests per client IP per minute |
| `NOMINATIM_USER_AGENT` | `hydro-sales-agent/1.0` | Identify your app (ideally with a contact) per Nominatim policy |
| `MAX_SAMPLE_DISTANCE_DEG` | `1.0` | Max distance (≈111 km/degree) to trust the nearest groundwater sample |
| `CLIENT_IP_HEADER` | `cf-connecting-ip` | Proxy header holding the real client IP, used for rate limiting (Render is behind Cloudflare). `X-Forwarded-For` is deliberately not trusted |
| `ALLOWED_ORIGINS` | (empty) | Comma-separated origins, only if a frontend is hosted elsewhere |

Groq retires models from time to time. On startup the server logs an error if a configured model is no longer available, and you can switch models with the env vars above without changing code.

### Production notes

- **Groq limits:** each chat turn makes 2 or 3 LLM calls. The free tier suits demos; use a paid tier for real traffic.
- **Geocoding:** the public Nominatim server allows about 1 request per second, and the app throttles and caches to match. For heavier traffic, switch to a paid geocoder.
- **Rate limiting** is in-memory per instance. Behind multiple instances, move it to Redis or the platform's edge.

## Rebuilding the data

```bash
pip install -r requirements-dev.txt
python scripts/pdf_extractor.py          # data/raw/cgwb_data.pdf → data/processed/clean_groundwater_data.csv
python spatial_engine/build_index.py     # CSV → spatial_engine/groundwater_index.pkl
```

## Project structure

```text
api/main.py                 FastAPI app: extraction → TDS → routing → reply; rate limiting; serves frontend
core/schemas.py             Lenient Pydantic profile (parses fractions, mm, "around 500", use-case synonyms)
core/feature_engine.py      Derives flow rate, normalises names
core/router.py              Deterministic product selection & pricing
core/tools.py               Cached/throttled geocoding, KD-tree TDS lookup
core/kdtree.py              Hand-written 2-D KD-tree
frontend/                   index.html, styles.css, app.js
data/                       Product catalogue JSON, CGWB source PDF and processed CSV
spatial_engine/             Index build script and pickled KD-tree
scripts/pdf_extractor.py    CGWB PDF → CSV
tests/                      Offline test suite
Dockerfile                  Single-container deployment
```
