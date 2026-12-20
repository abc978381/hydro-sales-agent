"""FastAPI server: LLM intent extraction -> deterministic routing -> LLM response."""
import json
import logging
import os
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Literal, Optional

import groq
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core.feature_engine import derive_features
from core.router import HYDROENERGISER_MAX_TDS, generate_recommendation, match_model, normalise_model_name
from core.schemas import CustomerProfile
from core.tools import fetch_coordinates, get_nearest_tds, load_index

load_dotenv()
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("hydro.api")

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"

# Groq retires models periodically: override via env vars without a code change.
EXTRACTION_MODEL = os.environ.get("EXTRACTION_MODEL", "openai/gpt-oss-20b")
RESPONSE_MODEL = os.environ.get("RESPONSE_MODEL", "openai/gpt-oss-120b")
RATE_LIMIT_PER_MINUTE = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "15"))
MAX_HISTORY_MESSAGES = 24

_api_key = os.environ.get("GROQ_API_KEY")
client: Optional[groq.Groq] = groq.Groq(api_key=_api_key, max_retries=2, timeout=30) if _api_key else None


@asynccontextmanager
async def lifespan(_: FastAPI):
    load_index()  # load the KD-tree once at startup, not per request
    if client is None:
        logger.warning("GROQ_API_KEY is not set: /chat will return 503 until it is configured.")
    else:
        try:
            available = {m.id for m in client.models.list().data}
            for name in {EXTRACTION_MODEL, RESPONSE_MODEL} - available:
                logger.error("Groq model '%s' is not available to this API key. Set EXTRACTION_MODEL/RESPONSE_MODEL.", name)
        except Exception as exc:  # never block startup on this check
            logger.warning("Could not verify Groq models: %s", exc)
    yield


app = FastAPI(title="Hydro Sales Agent", lifespan=lifespan)

_origins = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
if _origins:
    app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_methods=["POST", "GET"], allow_headers=["*"])


# --------------------------------------------------------------------------- #
# Request models & rate limiting
# --------------------------------------------------------------------------- #
class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1, max_length=60)


class RateLimiter:
    """Sliding-window per-client limiter. In-memory, so per-instance only."""

    def __init__(self, limit: int, window_seconds: float = 60.0):
        self.limit, self.window = limit, window_seconds
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            if len(self.hits) > 10_000:  # crude memory guard
                for k in [k for k, v in self.hits.items() if not v]:
                    del self.hits[k]
            return True


rate_limiter = RateLimiter(RATE_LIMIT_PER_MINUTE)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# --------------------------------------------------------------------------- #
# Prompts & LLM helpers
# --------------------------------------------------------------------------- #
EXTRACTION_PROMPT = """You extract structured data for a water treatment company in India.
Read the conversation. Messages from the assistant are only context; take facts ONLY from what the USER said.
Output ONLY a JSON object with exactly these keys:
- location_or_village (string: village, town or locality)
- district_or_city (string)
- state (string: Indian state)
- tds (number: water TDS in ppm, only if the user states it)
- pipe_size (number in inches; convert fractions, e.g. "3/4 inch" -> 0.75, "1 1/2" -> 1.5.
  If the user gave millimetres, output a string with the unit instead, e.g. "50mm")
- daily_consumption (number: litres per day)
- pumping_hours (number: hours per day the pump runs)
- use_case (one of "Residential", "Agriculture", "Dairy/Poultry", "Commercial")
If the user later corrects a value, use the newest value. Use null for anything not stated. Never guess."""

MODEL_RESOLVER_PROMPT = """The customer was offered these product options, in this order:
{options}
Below are the customer's own replies AFTER seeing these options. Decide which option, if any, the customer has
explicitly chosen (by name, by its use such as "washing machine", or by position such as "the second one").
Describing their pipe, water or property is NOT a choice. Asking a question is NOT a choice.
If they have not clearly picked one, answer null.
Output ONLY JSON: {{"model": "<exact model name from the list>" or null}}"""

RESPONSE_PROMPT = """You are a friendly, concise technical sales assistant for Hydro water treatment systems in India.
Write the reply to the customer using ONLY the facts in the backend output below. Never invent models, prices or numbers.
Format: short markdown bullet points with **bold** for key values. No tables, no headings, no long paragraphs, at most ~100 words.
Use the pre-formatted rupee amounts exactly as given. The chat UI already shows product options and the quote as cards,
so summarise rather than listing every spec.

Water facts: TDS = {tds} ppm ({tds_source}). Systems: Hydroenergiser for TDS up to {threshold} ppm, Hydro-soft above that.

Backend output:
{backend}

Rules by status:
- "clarification_needed": briefly say what you know so far, then ask exactly what the instruction says. If options are listed, present each with its use and price.
- "complete": present the recommended system, any accessories, and the total MRP; explain it was chosen because the TDS is {tds} ppm{flow_note}. End with a short, polite sign-off and offer to answer questions.
- "out_of_range": follow the instruction.
If the customer's latest message asks a question, answer it briefly first if the backend output supports it."""


def _model_kwargs(model: str) -> dict:
    # gpt-oss models reason before answering; keep that short for latency and token budget.
    return {"reasoning_effort": "low"} if "gpt-oss" in model else {}


def _llm_json(messages: list[dict], model: str) -> dict:
    response = client.chat.completions.create(
        messages=messages, model=model, temperature=0.0, max_tokens=1024,
        response_format={"type": "json_object"}, **_model_kwargs(model),
    )
    try:
        data = json.loads(response.choices[0].message.content or "{}")
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        logger.warning("LLM returned invalid JSON")
        return {}


def extract_profile(history: list[dict]) -> CustomerProfile:
    data = _llm_json([{"role": "system", "content": EXTRACTION_PROMPT}] + history, EXTRACTION_MODEL)
    return CustomerProfile(**data)  # lenient: never raises on messy values


def resolve_selected_model(history: list[dict], options: list[Dict[str, Any]]) -> Optional[str]:
    """Pick a model ONLY from what the user wrote, never from the assistant's own option list."""
    user_texts = [m["content"] for m in history if m["role"] == "user"]
    # Deterministic fast path: the user typed a model name.
    for text in reversed(user_texts):
        squashed = normalise_model_name(text)
        named = [o for o in options if normalise_model_name(o["model"]) in squashed]
        if named:
            return max(named, key=lambda o: len(o["model"]))["model"]
    # Descriptive picks ("the washing machine one") only count once the options were actually shown:
    # look at user replies after the first assistant message that mentioned one of these models.
    option_keys = [normalise_model_name(o["model"]) for o in options]
    shown_at = next(
        (i for i, m in enumerate(history)
         if m["role"] == "assistant" and any(k in normalise_model_name(m["content"]) for k in option_keys)),
        None,
    )
    if shown_at is None:
        return None
    replies = [m["content"] for m in history[shown_at + 1:] if m["role"] == "user"]
    if not replies:
        return None
    listing = "\n".join(f"{i + 1}. {o['model']} - {o['application_desc']}" for i, o in enumerate(options))
    convo = "\n".join(f"Customer: {t}" for t in replies[-6:])
    data = _llm_json(
        [{"role": "system", "content": MODEL_RESOLVER_PROMPT.format(options=listing)}, {"role": "user", "content": convo}],
        EXTRACTION_MODEL,
    )
    chosen = match_model(data.get("model"), options)
    return chosen["model"] if chosen else None


def format_inr(amount: int) -> str:
    """Indian digit grouping: 206600 -> ₹2,06,600."""
    s = str(int(amount))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return f"₹{s}"


def add_display_prices(result: Dict[str, Any]) -> Dict[str, Any]:
    quote = result.get("quote")
    if quote:
        quote["primary_system"]["price_display"] = format_inr(quote["primary_system"]["price"])
        for acc in quote.get("accessories", []):
            acc["price_display"] = format_inr(acc["price"])
        quote["total_mrp_display"] = format_inr(quote["total_mrp"])
    for opt in result.get("options", []):
        opt["price_display"] = format_inr(opt["price"])
    return result


def generate_reply(result: Dict[str, Any], tds: int, tds_source: str, latest_user_msg: str) -> str:
    flow = result.get("required_flow_lph")
    prompt = RESPONSE_PROMPT.format(
        tds=tds,
        tds_source="provided by the customer" if tds_source == "user" else "estimated from the nearest government (CGWB) groundwater sample",
        threshold=HYDROENERGISER_MAX_TDS,
        # Suggestions are rendered as buttons by the UI; keep them out of the prose.
        backend=json.dumps({k: v for k, v in result.items() if k != "suggestions"}, ensure_ascii=False),
        flow_note=f" and the required flow rate is {flow} LPH" if flow else "",
    )
    response = client.chat.completions.create(
        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": latest_user_msg}],
        model=RESPONSE_MODEL,
        temperature=0.4,
        max_tokens=1500,
        **_model_kwargs(RESPONSE_MODEL),
    )
    return (response.choices[0].message.content or "").strip()


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
def _reply(message: str, profile: Dict[str, Any], backend: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"agent_message": message, "profile": profile, "backend_data": backend or {}}


@app.get("/health")
def health():
    return {"status": "ok", "llm_configured": client is not None}


@app.get("/__ip", include_in_schema=False)
def debug_ip(request: Request):
    # TEMPORARY: shows the caller only their own proxy headers, to configure client_ip(). Remove after.
    h = request.headers
    return {
        "cf_connecting_ip": h.get("cf-connecting-ip"),
        "true_client_ip": h.get("true-client-ip"),
        "x_forwarded_for": h.get("x-forwarded-for"),
        "x_real_ip": h.get("x-real-ip"),
        "client_host": request.client.host if request.client else None,
        "computed": client_ip(request),
    }


@app.post("/chat")
def chat_with_agent(payload: ChatRequest, request: Request):
    # Sync endpoint on purpose: FastAPI runs it in a threadpool, so the blocking
    # Groq/Nominatim calls don't freeze the event loop for other users.
    if client is None:
        raise HTTPException(status_code=503, detail="The assistant is not configured yet (missing GROQ_API_KEY).")
    if not rate_limiter.allow(client_ip(request)):
        raise HTTPException(status_code=429, detail="You're sending messages too quickly. Please wait a minute and try again.")

    history = [{"role": m.role, "content": m.content} for m in payload.messages][-MAX_HISTORY_MESSAGES:]
    user_texts = [m["content"] for m in history if m["role"] == "user"]
    if not user_texts:
        raise HTTPException(status_code=422, detail="Send at least one user message.")

    try:
        features = derive_features(extract_profile(history))

        # --- Determine TDS: stated by user, else estimated from location ---
        tds, tds_source = features.get("tds"), "user"
        if tds is None:
            tds_source = "groundwater_estimate"
            if not features.get("district_or_city") or not features.get("state"):
                return _reply(
                    "To recommend the right system I need to know your water quality. "
                    "Could you tell me your **district and state** (or your water's **TDS in ppm**, if you've had it tested)?",
                    features,
                    {"status": "clarification_needed", "missing": ["location"]},
                )
            lat, lon = fetch_coordinates(features.get("location_or_village"), features["district_or_city"], features["state"])
            if lat is None:
                return _reply(
                    f"I couldn't find **{features['district_or_city']}, {features['state']}** on the map. "
                    "Could you double-check the spelling, or share your water's TDS (ppm) directly?",
                    features,
                    {"status": "clarification_needed", "missing": ["location"]},
                )
            features["coordinates"] = {"lat": round(lat, 4), "lon": round(lon, 4)}
            tds = get_nearest_tds(lat, lon)
            if tds is None:
                return _reply(
                    "I don't have reliable groundwater data near your location. "
                    "Could you share your water's **TDS in ppm**? A cheap TDS meter or a local lab test will tell you.",
                    features,
                    {"status": "clarification_needed", "missing": ["tds"]},
                )
        features["tds"], features["tds_source"] = tds, tds_source

        # --- Deterministic routing (+ model choice resolved from user's words only) ---
        result = generate_recommendation(features, tds)
        if result.get("options"):
            chosen = resolve_selected_model(history, result["options"])
            if chosen:
                features["selected_model"] = chosen
                result = generate_recommendation(features, tds)
        features["flow_rate"] = features.get("flow_rate") or result.get("required_flow_lph")
        result["tds"], result["tds_source"] = tds, tds_source
        add_display_prices(result)

        message = generate_reply(result, tds, tds_source, user_texts[-1])
        return _reply(message, features, result)

    except groq.RateLimitError:
        logger.warning("Groq rate limit hit")
        raise HTTPException(status_code=503, detail="Our assistant is very busy right now. Please try again in a minute.")
    except groq.APIError as exc:
        logger.error("Groq API error: %s", exc)
        raise HTTPException(status_code=502, detail="The AI service had a problem. Please try again.")
    except Exception:
        logger.exception("Unhandled error in /chat")
        raise HTTPException(status_code=500, detail="Something went wrong on our side. Please try again.")


@app.exception_handler(HTTPException)
async def http_error_handler(_: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


# --------------------------------------------------------------------------- #
# Frontend (served from the same origin, so no CORS needed in production)
# --------------------------------------------------------------------------- #
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(FRONTEND_DIR / "index.html")
