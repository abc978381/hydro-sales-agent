"""Deterministic product routing and pricing. No LLM involvement here."""
import json
import logging
import math
import re
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Groundwater at or below this TDS (ppm) is treated with a Hydroenergiser,
# anything above needs a Hydro-soft system.
HYDROENERGISER_MAX_TDS = 650


def load_db(filename: str) -> list[Dict[str, Any]]:
    with open(DATA_DIR / filename, "r", encoding="utf-8") as file:
        return json.load(file)


HYDROENERGISER_DB = load_db("hydroenergiser.json")
HYDROSOFT_DB = load_db("hydrosoft.json")

HYDROENERGISER_SYSTEMS = [m for m in HYDROENERGISER_DB if m.get("type") != "Accessory"]
HYDROENERGISER_ACCESSORIES = [m for m in HYDROENERGISER_DB if m.get("type") == "Accessory"]
AVAILABLE_PIPE_SIZES = sorted({m["pipe_size"] for m in HYDROENERGISER_SYSTEMS})


def normalise_model_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def match_model(selected: Optional[str], candidates: list[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Case/punctuation-insensitive model lookup ("hec 075h" == "HEC-075H").

    Returns None when the selection is empty or doesn't identify exactly one
    candidate, so callers can fall back to asking the user instead of crashing.
    """
    if not selected:
        return None
    wanted = normalise_model_name(selected)
    if not wanted:
        return None
    exact = [m for m in candidates if normalise_model_name(m["model"]) == wanted]
    if len(exact) == 1:
        return exact[0]
    if len(wanted) >= 3:
        partial = [m for m in candidates if wanted in normalise_model_name(m["model"])]
        if len(partial) == 1:
            return partial[0]
    return None


def _format_size(size: float) -> str:
    return f"{size:g}"


_FRACTIONS = {0.5: "½", 0.75: "¾", 1.5: "1½", 2.5: "2½"}
PIPE_SIZE_SUGGESTIONS = [
    {"label": f'{_FRACTIONS.get(s, _format_size(s))}"', "message": f"My main pipe is {_format_size(s)} inch"}
    for s in AVAILABLE_PIPE_SIZES
]


def _pick_accessory(pipe_size: float) -> Optional[Dict[str, Any]]:
    for acc in HYDROENERGISER_ACCESSORIES:
        max_limit = acc.get("max_pipe_size_limit")
        min_limit = acc.get("min_pipe_size_limit")
        if max_limit is not None and pipe_size <= max_limit:
            return acc
        if min_limit is not None and pipe_size >= min_limit:
            return acc
    return None


def process_hydroenergiser(features: Dict[str, Any]) -> Dict[str, Any]:
    pipe_size = features.get("pipe_size")

    if not pipe_size:
        return {
            "status": "clarification_needed",
            "system_type": "Hydroenergiser",
            "missing": ["pipe_size"],
            "instruction": "Ask the user for the size of their main water pipe in inches (e.g. 3/4\", 1\", 2\").",
            "suggestions": PIPE_SIZE_SUGGESTIONS,
        }

    matches = [m for m in HYDROENERGISER_SYSTEMS if math.isclose(m["pipe_size"], pipe_size, abs_tol=0.01)]

    if not matches:
        size_options = ", ".join(_format_size(s) for s in AVAILABLE_PIPE_SIZES)
        return {
            "status": "clarification_needed",
            "system_type": "Hydroenergiser",
            "missing": ["pipe_size"],
            "instruction": (
                f"Tell the user we don't manufacture systems for a {_format_size(pipe_size)}-inch pipe. "
                f"Ask if they can adapt their plumbing to one of our available sizes: {size_options} inches."
            ),
            "suggestions": PIPE_SIZE_SUGGESTIONS,
        }

    if len(matches) > 1:
        chosen = match_model(features.get("selected_model"), matches)
        if chosen is None:
            options = [f"{m['model']} (designed for {m['application_desc'].lower()})" for m in matches]
            return {
                "status": "clarification_needed",
                "system_type": "Hydroenergiser",
                "missing": ["selected_model"],
                "instruction": (
                    f"We have multiple models that fit a {_format_size(pipe_size)}-inch pipe. "
                    f"Ask the user which of these fits their setup best: {' OR '.join(options)}"
                ),
                "options": [
                    {"model": m["model"], "application_desc": m["application_desc"], "price": m["price"], "flow_rate_lpm": m.get("flow_rate_lpm")}
                    for m in matches
                ],
            }
        matches = [chosen]

    final_model = matches[0]
    accessory = _pick_accessory(pipe_size)
    accessories = [accessory] if accessory else []
    total = final_model["price"] + sum(a["price"] for a in accessories)

    return {
        "status": "complete",
        "system_type": "Hydroenergiser",
        "quote": {"primary_system": final_model, "accessories": accessories, "total_mrp": total},
    }


def process_hydrosoft(features: Dict[str, Any]) -> Dict[str, Any]:
    flow_rate = features.get("flow_rate")

    if not flow_rate:
        has_daily = bool(features.get("daily_consumption"))
        has_hours = bool(features.get("pumping_hours"))
        if has_daily and not has_hours:
            ask = "how many hours per day their pump runs"
            missing = ["pumping_hours"]
        elif has_hours and not has_daily:
            ask = "their total daily water consumption in litres"
            missing = ["daily_consumption"]
        else:
            ask = "their daily water consumption (litres) and how many hours per day the pump runs"
            missing = ["daily_consumption", "pumping_hours"]
        return {
            "status": "clarification_needed",
            "system_type": "Hydro-soft",
            "missing": missing,
            "instruction": f"Explain their water is hard (high TDS) so a Hydro-soft system is needed, then ask for {ask} so we can calculate the required flow rate.",
        }

    suitable = sorted((m for m in HYDROSOFT_DB if m["max_lph"] >= flow_rate), key=lambda m: m["max_lph"])

    if not suitable:
        largest = max(HYDROSOFT_DB, key=lambda m: m["max_lph"])
        return {
            "status": "out_of_range",
            "system_type": "Hydro-soft",
            "required_flow_lph": flow_rate,
            "max_catalog_lph": largest["max_lph"],
            "instruction": (
                f"Tell the user their required flow rate of {flow_rate} LPH exceeds our largest single unit "
                f"({largest['model']}, {largest['max_lph']} LPH). Suggest either running the pump for more hours "
                "to lower the flow rate, or contacting our sales team for a custom multi-unit installation."
            ),
        }

    final_model = suitable[0]
    return {
        "status": "complete",
        "system_type": "Hydro-soft",
        "required_flow_lph": flow_rate,
        "quote": {"primary_system": final_model, "accessories": [], "total_mrp": final_model["price"]},
    }


def generate_recommendation(features: Dict[str, Any], tds: int) -> Dict[str, Any]:
    logger.info("Routing with TDS=%s", tds)
    if tds <= HYDROENERGISER_MAX_TDS:
        return process_hydroenergiser(features)
    return process_hydrosoft(features)
