from django.conf import settings

from .client import get_json

MIN_QUERY_LENGTH = 3
US_BBOX = "-125,24,-66,50"


def search_places(query: str) -> list[dict]:
    if len(query) < MIN_QUERY_LENGTH:
        return []
    payload = get_json(
        "Geocoding",
        f"{settings.PHOTON_URL}/api/",
        {"q": query, "limit": 6, "lang": "en", "bbox": US_BBOX},
    )
    return [
        parse_place(feature)
        for feature in payload["features"]
        if feature["properties"].get("countrycode") == "US"
    ]


def parse_place(feature: dict) -> dict:
    lon, lat = feature["geometry"]["coordinates"]
    return {"label": label(feature["properties"]), "lat": lat, "lon": lon}


def label(properties: dict) -> str:
    name = properties.get("name") or properties.get("street")
    if "housenumber" in properties and "street" in properties:
        name = f"{properties['housenumber']} {properties['street']}"
    parts = [name, properties.get("city"), properties.get("state")]
    return ", ".join(dict.fromkeys(part for part in parts if part))
