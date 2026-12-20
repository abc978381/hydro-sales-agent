"""Geocoding (Nominatim) and groundwater TDS lookup (KD-tree)."""
import logging
import os
import pickle
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Optional, Tuple

from geopy.exc import GeocoderServiceError, GeocoderTimedOut, GeocoderUnavailable
from geopy.geocoders import Nominatim

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
INDEX_PATH = ROOT_DIR / "spatial_engine" / "groundwater_index.pkl"

# Nearest CGWB sample must be within this many degrees (~111 km per degree)
# for the estimate to be trusted; otherwise we ask the user for their TDS.
MAX_SAMPLE_DISTANCE_DEG = float(os.environ.get("MAX_SAMPLE_DISTANCE_DEG", "1.0"))

# Nominatim's usage policy: identify your app and send at most 1 request/second.
_geolocator = Nominatim(user_agent=os.environ.get("NOMINATIM_USER_AGENT", "hydro-sales-agent/1.0"))
_geocode_lock = threading.Lock()
_last_geocode_at = 0.0


def _geocode(query: str):
    global _last_geocode_at
    with _geocode_lock:
        wait = 1.0 - (time.monotonic() - _last_geocode_at)
        if wait > 0:
            time.sleep(wait)
        try:
            return _geolocator.geocode(query, timeout=10, country_codes="in")
        finally:
            _last_geocode_at = time.monotonic()


@lru_cache(maxsize=2048)
def _cached_coordinates(location: str, district: str, state: str) -> Tuple[Optional[float], Optional[float]]:
    queries = []
    if location:
        queries.append(f"{location}, {district}, {state}, India")
    queries.append(f"{district}, {state}, India")

    for query in queries:
        result = _geocode(query)
        if result:
            logger.info("Geocoded '%s' -> (%.4f, %.4f)", query, result.latitude, result.longitude)
            return result.latitude, result.longitude
    return None, None


def fetch_coordinates(location: Optional[str], district: str, state: str) -> Tuple[Optional[float], Optional[float]]:
    """Return (lat, lon) for a place in India, falling back to district level. (None, None) on failure."""
    key = ((location or "").strip().lower(), district.strip().lower(), state.strip().lower())
    try:
        return _cached_coordinates(*key)
    except (GeocoderTimedOut, GeocoderServiceError, GeocoderUnavailable) as exc:
        # Not cached (exceptions aren't memoised), so a later retry can succeed.
        logger.warning("Geocoding failed for %s: %s", key, exc)
        return None, None


class _IndexUnpickler(pickle.Unpickler):
    """Only allow the KD-tree classes: no third-party types (e.g. numpy) and no arbitrary code."""

    ALLOWED = {("core.kdtree", "CustomKDTree"), ("core.kdtree", "Node")}

    def find_class(self, module, name):
        if (module, name) not in self.ALLOWED:
            raise pickle.UnpicklingError(
                f"Spatial index references {module}.{name}; rebuild it with spatial_engine/build_index.py"
            )
        return super().find_class(module, name)


@lru_cache(maxsize=1)
def load_index():
    if not INDEX_PATH.exists():
        raise FileNotFoundError(f"Spatial index not found at {INDEX_PATH}. Run spatial_engine/build_index.py first.")
    logger.info("Loading groundwater KD-tree from %s", INDEX_PATH)
    with open(INDEX_PATH, "rb") as f:
        return _IndexUnpickler(f).load()


def get_nearest_tds(lat: float, lon: float) -> Optional[int]:
    """Estimated groundwater TDS (ppm) from the nearest CGWB sample, or None if none is close enough."""
    tds, distance = load_index().nearest_with_distance((lat, lon))
    if tds is None or distance > MAX_SAMPLE_DISTANCE_DEG:
        logger.info("No groundwater sample near (%.4f, %.4f); nearest is %.2f deg away", lat, lon, distance)
        return None
    return int(tds)
