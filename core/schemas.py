"""Pydantic models for the customer profile extracted by the LLM.

The LLM output is untrusted and frequently messy ("around 500", "3/4 inch",
"Farm", 2.5 hours). Every field is therefore coerced leniently: values that
can be understood are normalised, values that cannot are dropped to ``None``
instead of raising a ValidationError (which used to crash the request).
"""
import re
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, field_validator


class UseCaseCategory(str, Enum):
    RESIDENTIAL = "Residential"
    AGRICULTURE = "Agriculture"
    DAIRY_POULTRY = "Dairy/Poultry"
    COMMERCIAL = "Commercial"


# Keyword -> category. Checked in order, first hit wins.
_USE_CASE_KEYWORDS: list[tuple[tuple[str, ...], UseCaseCategory]] = [
    (("dairy", "poultry", "cattle", "cow", "buffalo", "chicken", "livestock", "goat", "animal"), UseCaseCategory.DAIRY_POULTRY),
    (("agri", "farm", "irrigat", "crop", "field", "orchard", "drip", "greenhouse", "nursery", "plantation"), UseCaseCategory.AGRICULTURE),
    (("commercial", "hotel", "restaurant", "office", "industr", "factory", "hospital", "school", "shop", "business", "mall"), UseCaseCategory.COMMERCIAL),
    (("resident", "home", "house", "apartment", "flat", "villa", "bungalow", "domestic", "kitchen", "bathroom", "society"), UseCaseCategory.RESIDENTIAL),
]

# Common metric (DN) pipe sizes in mm -> nominal inches.
_MM_TO_INCH = {15: 0.5, 20: 0.75, 25: 1.0, 32: 1.25, 40: 1.5, 50: 2.0, 65: 2.5, 75: 3.0, 80: 3.0, 90: 3.0, 100: 4.0, 110: 4.0}

_NOMINAL_INCHES = sorted(set(_MM_TO_INCH.values()))

_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _first_number(value: Any) -> Optional[float]:
    """Pull the first number out of an int/float/str ("around 1,500 ppm" -> 1500.0)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).replace(",", "")
    match = _NUMBER_RE.search(text)
    return float(match.group()) if match else None


def _clean_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"null", "none", "n/a", "na", "unknown", "not provided"}:
        return None
    return text


def parse_pipe_size(value: Any) -> Optional[float]:
    """Understand 2, "2", "2 inch", "3/4", "1 1/2", "1-1/2\"", "1.5in", "25mm"."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        size = float(value)
    else:
        text = str(value).lower().replace("”", '"').replace("″", '"').strip()
        mixed = re.search(r"(\d+)[\s\-]+(\d+)\s*/\s*(\d+)", text)  # 1 1/2, 1-1/2
        frac = re.search(r"(\d+)\s*/\s*(\d+)", text)              # 3/4
        if mixed and int(mixed.group(3)):
            size = int(mixed.group(1)) + int(mixed.group(2)) / int(mixed.group(3))
        elif frac and int(frac.group(2)):
            size = int(frac.group(1)) / int(frac.group(2))
        else:
            size = _first_number(text)
            if size is None:
                return None
            if "mm" in text:
                return _MM_TO_INCH.get(int(round(size)))
    # Bare numbers >= 12 are almost certainly millimetres.
    if size >= 12:
        return _MM_TO_INCH.get(int(round(size)))
    if size <= 0:
        return None
    # Snap exact metric conversions to the nominal size (50 mm -> 1.97" -> 2").
    nearest = min(_NOMINAL_INCHES, key=lambda n: abs(n - size))
    if abs(nearest - size) / nearest <= 0.07:
        return nearest
    return round(size, 3)


def parse_use_case(value: Any) -> Optional[UseCaseCategory]:
    if value is None:
        return None
    if isinstance(value, UseCaseCategory):
        return value
    text = str(value).strip().lower()
    for category in UseCaseCategory:
        if text == category.value.lower():
            return category
    for keywords, category in _USE_CASE_KEYWORDS:
        if any(k in text for k in keywords):
            return category
    return None


class CustomerProfile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    location_or_village: Optional[str] = None
    district_or_city: Optional[str] = None
    state: Optional[str] = None
    tds: Optional[int] = None
    pipe_size: Optional[float] = None
    flow_rate: Optional[int] = None
    daily_consumption: Optional[int] = None
    pumping_hours: Optional[float] = None
    use_case: Optional[UseCaseCategory] = None
    selected_model: Optional[str] = None

    @field_validator("location_or_village", "district_or_city", "state", "selected_model", mode="before")
    @classmethod
    def _text(cls, v: Any) -> Optional[str]:
        return _clean_text(v)

    @field_validator("tds", "flow_rate", "daily_consumption", mode="before")
    @classmethod
    def _positive_int(cls, v: Any) -> Optional[int]:
        num = _first_number(v)
        if num is None or num <= 0:
            return None
        if isinstance(v, str) and re.search(r"\d\s*k\b", v.lower()):  # "10k litres"
            num *= 1000
        return int(round(num))

    @field_validator("pumping_hours", mode="before")
    @classmethod
    def _hours(cls, v: Any) -> Optional[float]:
        num = _first_number(v)
        if num is None or num <= 0 or num > 24:
            return None
        return num

    @field_validator("pipe_size", mode="before")
    @classmethod
    def _pipe(cls, v: Any) -> Optional[float]:
        return parse_pipe_size(v)

    @field_validator("use_case", mode="before")
    @classmethod
    def _use_case(cls, v: Any) -> Optional[UseCaseCategory]:
        return parse_use_case(v)
