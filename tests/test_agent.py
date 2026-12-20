"""Offline tests: Groq and Nominatim are stubbed, so no network or API key is needed."""
import json
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("GROQ_API_KEY", "test-key")

from fastapi.testclient import TestClient  # noqa: E402

import api.main as main  # noqa: E402
from core.router import generate_recommendation, match_model  # noqa: E402
from core.schemas import CustomerProfile, UseCaseCategory, parse_pipe_size  # noqa: E402
from core.tools import get_nearest_tds  # noqa: E402


# ----------------------------------------------------------------- schemas
@pytest.mark.parametrize("raw,expected", [
    (2, 2.0), ("2", 2.0), ("2 inch", 2.0), ("3/4", 0.75), ('3/4"', 0.75), ("1 1/2", 1.5),
    ("1-1/2 inch", 1.5), ("1.5in", 1.5), ("25mm", 1.0), (50, 2.0), ("abc", None), (None, None), (0, None),
    (1.97, 2.0), (0.79, 0.75), (3.15, 3.0), (1.25, 1.25), (1.1, 1.1),  # metric conversions snap; odd sizes don't
])
def test_pipe_size_parsing(raw, expected):
    assert parse_pipe_size(raw) == expected


def test_profile_is_lenient_instead_of_crashing():
    p = CustomerProfile(use_case="Farm", pumping_hours=2.5, tds="around 500", daily_consumption="10,000 litres",
                        state="null", unknown_field="ignored")
    assert p.use_case is UseCaseCategory.AGRICULTURE
    assert p.pumping_hours == 2.5
    assert p.tds == 500
    assert p.daily_consumption == 10000
    assert p.state is None


@pytest.mark.parametrize("raw,expected", [
    ("dairy farm", UseCaseCategory.DAIRY_POULTRY), ("my house", UseCaseCategory.RESIDENTIAL),
    ("hotel", UseCaseCategory.COMMERCIAL), ("Agriculture", UseCaseCategory.AGRICULTURE), ("spaceship", None),
])
def test_use_case_mapping(raw, expected):
    assert CustomerProfile(use_case=raw).use_case == expected


# ------------------------------------------------------------------ router
def test_model_match_is_case_insensitive():
    candidates = [{"model": "HEC-075H"}, {"model": "HEC-075US"}, {"model": "HYDRO-E 75"}]
    assert match_model("hec 075h", candidates)["model"] == "HEC-075H"
    assert match_model("hydro e75", candidates)["model"] == "HYDRO-E 75"
    assert match_model("HEC-999", candidates) is None
    assert match_model("hec", candidates) is None  # ambiguous


def test_unknown_selected_model_asks_instead_of_crashing():
    r = generate_recommendation({"pipe_size": 0.75, "selected_model": "something else"}, 300)
    assert r["status"] == "clarification_needed"
    assert {o["model"] for o in r["options"]} == {"HEC-075US", "HYDRO-E 75", "HEC-075H"}


def test_hydroenergiser_quote_with_accessory():
    r = generate_recommendation({"pipe_size": 2.0}, 400)
    assert r["status"] == "complete"
    q = r["quote"]
    assert q["primary_system"]["model"] == "HEC-200"
    assert [a["model"] for a in q["accessories"]] == ["HJF-2"]
    assert q["total_mrp"] == 39000 + 5000

    small = generate_recommendation({"pipe_size": 1.0}, 400)["quote"]
    assert [a["model"] for a in small["accessories"]] == ["HJF-1"]


def test_unsupported_pipe_size():
    r = generate_recommendation({"pipe_size": 1.25}, 400)
    assert r["status"] == "clarification_needed" and r["suggestions"]


def test_hydrosoft_sizing_and_out_of_range():
    r = generate_recommendation({"flow_rate": 1800}, 900)
    assert r["status"] == "complete" and r["quote"]["primary_system"]["model"] == "HS-20"
    assert generate_recommendation({"flow_rate": 50000}, 900)["status"] == "out_of_range"
    asks = generate_recommendation({"daily_consumption": 6000}, 900)
    assert asks["missing"] == ["pumping_hours"]


def test_inr_formatting():
    assert main.format_inr(206600) == "₹2,06,600"
    assert main.format_inr(9500) == "₹9,500"
    assert main.format_inr(500) == "₹500"
    assert main.format_inr(12345678) == "₹1,23,45,678"


def test_index_pickle_needs_no_third_party_modules():
    """The deployed image has no numpy/pandas: the pickle may only reference our own classes."""
    import io
    import pickle
    from collections import OrderedDict

    from core.tools import INDEX_PATH, _IndexUnpickler

    tree = _IndexUnpickler(io.BytesIO(INDEX_PATH.read_bytes())).load()  # raises on any foreign class
    assert type(tree.root.point[0]) is float and type(tree.root.tds_value) is int

    with pytest.raises(pickle.UnpicklingError, match="rebuild"):
        _IndexUnpickler(io.BytesIO(pickle.dumps(OrderedDict()))).load()


def test_nearest_tds_uses_index_and_rejects_far_points():
    assert isinstance(get_nearest_tds(19.70, 72.76), int)  # Palghar
    assert get_nearest_tds(0.0, 0.0) is None  # middle of the ocean


# --------------------------------------------------------------- endpoint
class FakeGroq:
    """Returns queued extraction JSON for json_object calls and a canned reply otherwise."""

    def __init__(self):
        self.extractions: list[dict] = []
        self.resolver_answer = {"model": None}
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, messages, model, response_format=None, **_):
        self.calls.append({"messages": messages, "model": model})
        if response_format:
            system = messages[0]["content"]
            payload = self.resolver_answer if "was offered these" in system else self.extractions.pop(0)
            content = json.dumps(payload)
        else:
            content = "- Here is your recommendation."
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


@pytest.fixture
def fake(monkeypatch):
    f = FakeGroq()
    monkeypatch.setattr(main, "client", f)
    monkeypatch.setattr(main, "fetch_coordinates", lambda *a: (19.70, 72.76))
    monkeypatch.setattr(main, "rate_limiter", main.RateLimiter(1000))
    return f


@pytest.fixture
def http():
    with TestClient(main.app) as c:
        yield c


def _chat(http, *texts):
    msgs = []
    for i, t in enumerate(texts):
        msgs.append({"role": "user" if i % 2 == 0 else "assistant", "content": t})
    return http.post("/chat", json={"messages": msgs})


def test_full_flow_with_location_lookup(fake, http):
    fake.extractions.append({"district_or_city": "palghar", "state": "maharashtra", "pipe_size": "2 inch", "use_case": "farm"})
    r = _chat(http, "Farm in Palghar, Maharashtra, 2 inch pipe")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["profile"]["district_or_city"] == "Palghar"
    assert body["profile"]["tds_source"] == "groundwater_estimate"
    assert body["backend_data"]["tds"] == body["profile"]["tds"]
    assert body["agent_message"]


def test_asks_for_location_without_llm_reply(fake, http):
    fake.extractions.append({"pipe_size": 2})
    r = _chat(http, "hi, I have a 2 inch pipe")
    assert r.status_code == 200
    assert r.json()["backend_data"]["missing"] == ["location"]
    assert len(fake.calls) == 1  # extraction only, no generation call


def test_messy_llm_output_does_not_500(fake, http):
    fake.extractions.append({"tds": "around 500", "pumping_hours": 2.5, "use_case": "Farm", "pipe_size": "3/4"})
    r = _chat(http, "TDS around 500, 3/4 pipe, farm")
    assert r.status_code == 200, r.text
    assert r.json()["backend_data"]["status"] == "clarification_needed"  # three 3/4" models


def test_model_not_chosen_from_assistant_options(fake, http):
    """The assistant listing options must not count as the user choosing one."""
    fake.extractions.append({"tds": 400, "pipe_size": 0.75})
    fake.resolver_answer = {"model": None}
    r = _chat(http, "TDS 400, 3/4 pipe",
              "Which fits best: HEC-075US OR HYDRO-E 75 OR HEC-075H?",
              "what's the difference?")
    assert r.json()["backend_data"]["status"] == "clarification_needed"
    resolver_call = [c for c in fake.calls if "was offered these" in c["messages"][0]["content"]][0]
    assert "HEC-075US OR" not in resolver_call["messages"][1]["content"]  # only user text is sent


def test_resolver_not_used_before_options_were_shown(fake, http):
    """Describing a 3/4" home pipe must not be treated as picking a model."""
    fake.extractions.append({"tds": 400, "pipe_size": 0.75})
    fake.resolver_answer = {"model": "HEC-075H"}  # an over-eager LLM
    r = _chat(http, "My water TDS is 400 ppm and my main pipe is 3/4 inch, it's for my home.")
    assert r.json()["backend_data"]["status"] == "clarification_needed"
    assert not [c for c in fake.calls if "was offered these" in c["messages"][0]["content"]]


def test_model_chosen_by_description_after_options(fake, http):
    fake.extractions.append({"tds": 400, "pipe_size": 0.75})
    fake.resolver_answer = {"model": "HYDRO-E 75"}
    r = _chat(http, "TDS 400, 3/4 pipe",
              "Which fits best: HEC-075US OR HYDRO-E 75 OR HEC-075H?",
              "the washing machine one")
    assert r.json()["backend_data"]["quote"]["primary_system"]["model"] == "HYDRO-E 75"


def test_model_chosen_by_name(fake, http):
    fake.extractions.append({"tds": 400, "pipe_size": 0.75})
    r = _chat(http, "TDS 400, 3/4 pipe", "Which one?", "I'll go with the hec 075h")
    body = r.json()
    assert body["backend_data"]["status"] == "complete"
    assert body["backend_data"]["quote"]["primary_system"]["model"] == "HEC-075H"
    assert body["backend_data"]["quote"]["total_mrp_display"] == "₹26,000"


def test_validation_and_rate_limit(fake, http, monkeypatch):
    assert http.post("/chat", json={"messages": []}).status_code == 422
    assert http.post("/chat", json={"messages": [{"role": "system", "content": "x"}]}).status_code == 422
    monkeypatch.setattr(main, "rate_limiter", main.RateLimiter(1))
    fake.extractions.extend([{}, {}])
    assert _chat(http, "hello").status_code == 200
    assert _chat(http, "hello").status_code == 429


def test_rate_limit_cannot_be_dodged_with_forwarded_for(fake, http, monkeypatch):
    monkeypatch.setattr(main, "rate_limiter", main.RateLimiter(1))
    body = {"messages": [{"role": "assistant", "content": "x"}]}  # rejected before any LLM call
    cf = {"CF-Connecting-IP": "198.51.100.1"}
    assert http.post("/chat", json=body, headers=cf).status_code == 422
    spoof = {**cf, "X-Forwarded-For": "203.0.113.9"}
    assert http.post("/chat", json=body, headers=spoof).status_code == 429  # same real client
    other = {"CF-Connecting-IP": "198.51.100.2"}
    assert http.post("/chat", json=body, headers=other).status_code == 422  # different client


def test_internal_errors_are_not_leaked(fake, http, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("secret internal detail")
    monkeypatch.setattr(main, "extract_profile", boom)
    r = _chat(http, "hello")
    assert r.status_code == 500 and "secret" not in r.text


def test_health_and_frontend(http):
    assert http.get("/health").json()["status"] == "ok"
    assert "Hydro Water Advisor" in http.get("/").text
    assert http.get("/static/app.js").status_code == 200
