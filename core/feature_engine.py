import logging

from core.schemas import CustomerProfile

logger = logging.getLogger(__name__)


def derive_features(profile: CustomerProfile) -> dict:
    """Derive variables the router needs (e.g. flow rate) and normalise text fields."""
    features = profile.model_dump(mode="json")

    if features.get("flow_rate") is None:
        daily_req = features.get("daily_consumption")
        hours = features.get("pumping_hours")
        if daily_req and hours and hours > 0:
            features["flow_rate"] = int(round(daily_req / hours))
            logger.info("Derived flow rate: %s LPH", features["flow_rate"])

    for key in ("location_or_village", "district_or_city", "state"):
        if features.get(key):
            features[key] = features[key].strip().title()

    return features


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    mock = CustomerProfile(district_or_city="palghar", state="maharashtra", daily_consumption=6000, pumping_hours=2.5)
    print(derive_features(mock))
