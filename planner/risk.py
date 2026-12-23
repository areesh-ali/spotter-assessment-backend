from bisect import bisect_right
from dataclasses import dataclass

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = range(5)

WIND_THRESHOLDS_MPH = (25, 35, 45, 55)
RAIN_THRESHOLDS_IN = (0.10, 0.25, 0.50)
RAIN_SEVERE_MAX_IN = 1.00
SNOW_THRESHOLDS_IN = (0.5, 1.0, 2.0)
SNOW_SEVERE_MAX_IN = 3.0

HIGH_WIND_LOAD_LIMIT_LB = 40000
SEVERE_WIND_LOAD_LIMIT_LB = 30000


@dataclass(frozen=True)
class Risk:
    level: int
    cause: str | None
    load_rule: bool


def wind_band(gust_mph: float) -> int:
    return bisect_right(WIND_THRESHOLDS_MPH, gust_mph)


def wind_level(gust_mph: float, load_lb: int) -> int:
    band = wind_band(gust_mph)
    if band == SEVERE and load_lb > SEVERE_WIND_LOAD_LIMIT_LB:
        return NO_TRAVEL
    if band == HIGH and load_lb > HIGH_WIND_LOAD_LIMIT_LB:
        return SEVERE
    return band


def rain_level(rain_in: float) -> int:
    if rain_in > RAIN_SEVERE_MAX_IN:
        return NO_TRAVEL
    return bisect_right(RAIN_THRESHOLDS_IN, rain_in)


def snow_level(snow_in: float) -> int:
    if snow_in > SNOW_SEVERE_MAX_IN:
        return NO_TRAVEL
    return bisect_right(SNOW_THRESHOLDS_IN, snow_in)


def classify(gust_mph: float, rain_in: float, snow_in: float, load_lb: int) -> Risk:
    levels = {
        "wind": wind_level(gust_mph, load_lb),
        "snow": snow_level(snow_in),
        "rain": rain_level(rain_in),
    }
    cause = max(levels, key=levels.get)
    level = levels[cause]
    return Risk(
        level=level,
        cause=cause if level > LOW else None,
        load_rule=levels["wind"] > wind_band(gust_mph),
    )
