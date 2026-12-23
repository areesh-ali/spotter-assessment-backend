from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from functools import lru_cache
from typing import NamedTuple

from django.conf import settings
from django.core.cache import cache

from .client import get_json
from .errors import PlannerError

GRID_SIZES_DEG = (0.1, 0.25, 0.5)
MAX_CELLS = 400
CHUNK_SIZE = 50
WORKERS = 4
CACHE_TTL_S = 30 * 60
HOURLY_FIELDS = ("wind_gusts_10m", "wind_speed_10m", "rain", "showers", "snowfall")


class Sample(NamedTuple):
    gust_mph: float
    wind_mph: float
    rain_in: float
    snow_in: float


def fetch(params: dict):
    return get_json("Weather", f"{settings.OPEN_METEO_URL}/v1/forecast", params)


@lru_cache(maxsize=1024)
def timezone_at(lat: float, lon: float) -> str:
    return fetch({"latitude": lat, "longitude": lon, "timezone": "auto"})["timezone"]


def cell_of(lat: float, lon: float, grid: float) -> tuple[float, float]:
    return round(round(lat / grid) * grid, 2), round(round(lon / grid) * grid, 2)


def choose_grid(points: list[tuple[float, float]]) -> float:
    for grid in GRID_SIZES_DEG:
        if len({cell_of(lat, lon, grid) for lat, lon in points}) <= MAX_CELLS:
            break
    return grid


def fetch_forecasts(
    cells: list[tuple[float, float]], start: datetime, hours: int
) -> dict[tuple[float, float], list[Sample]]:
    keys = {f"wx:{lat}:{lon}:{start:%Y%m%d%H}:{hours}": (lat, lon) for lat, lon in cells}
    cached = cache.get_many(keys)
    missing = [key for key in keys if key not in cached]
    chunks = [missing[i : i + CHUNK_SIZE] for i in range(0, len(missing), CHUNK_SIZE)]

    def fetch_keys(chunk):
        return zip(chunk, fetch_chunk([keys[key] for key in chunk], start, hours))

    with ThreadPoolExecutor(WORKERS) as pool:
        fetched = dict(pair for pairs in pool.map(fetch_keys, chunks) for pair in pairs)
    cache.set_many(fetched, CACHE_TTL_S)
    return {keys[key]: samples for key, samples in {**cached, **fetched}.items()}


def fetch_chunk(
    cells: list[tuple[float, float]], start: datetime, hours: int
) -> list[list[Sample]]:
    end = start + timedelta(hours=hours - 1)
    payload = fetch(
        {
            "latitude": ",".join(str(lat) for lat, _ in cells),
            "longitude": ",".join(str(lon) for _, lon in cells),
            "hourly": ",".join(HOURLY_FIELDS),
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "start_hour": f"{start:%Y-%m-%dT%H:%M}",
            "end_hour": f"{end:%Y-%m-%dT%H:%M}",
        }
    )
    locations = payload if isinstance(payload, list) else [payload]
    return [parse_hourly(location["hourly"]) for location in locations]


def parse_hourly(hourly: dict) -> list[Sample]:
    return [parse_hour(*values) for values in zip(*(hourly[field] for field in HOURLY_FIELDS))]


def parse_hour(gust, wind, rain, showers, snow) -> Sample:
    if None in (wind, rain, showers, snow):
        raise PlannerError("Weather service returned an incomplete forecast.")
    return Sample(wind if gust is None else gust, wind, round(rain + showers, 3), snow)
