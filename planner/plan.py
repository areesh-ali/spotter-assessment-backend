from datetime import datetime, time, timedelta, timezone
from math import ceil
from zoneinfo import ZoneInfo

from .checkpoints import Checkpoint, build_checkpoints
from .errors import PlannerError
from .ranking import average_risk, miles_by_level, rank, recommendation
from .risk import classify
from .routing import ROUTE_COUNT, Route, find_routes
from .weather import Sample, cell_of, choose_grid, fetch_forecasts, timezone_at

HOUR = timedelta(hours=1)
PAST_TOLERANCE = HOUR
SLIDER_HOURS = 49
FORECAST_DAYS = 14


def build_plan(
    origin_lat, origin_lon, dest_lat, dest_lon, departure, load_lb, interval_mi
) -> dict:
    zone = timezone_at(round(origin_lat, 2), round(origin_lon, 2))
    departure = departure.replace(tzinfo=ZoneInfo(zone)).astimezone(timezone.utc)
    reject_past(departure)

    routes, complete = find_routes(
        (round(origin_lat, 4), round(origin_lon, 4)), (round(dest_lat, 4), round(dest_lon, 4))
    )
    if len(routes) < ROUTE_COUNT and not complete:
        find_routes.cache_clear()

    longest = timedelta(seconds=max(route.duration_s for route in routes))
    reject_beyond_forecast(departure, longest, ZoneInfo(zone))
    start = departure.replace(minute=0)
    hours = max(SLIDER_HOURS, ceil((departure + longest - start) / HOUR) + 1)

    route_checkpoints = [build_checkpoints(route, interval_mi, departure) for route in routes]
    points = [(c.lat, c.lon) for checkpoints in route_checkpoints for c in checkpoints]
    grid = choose_grid(points)
    cells = list(dict.fromkeys(cell_of(lat, lon, grid) for lat, lon in points))
    cell_index = {cell: i for i, cell in enumerate(cells)}
    forecasts = fetch_forecasts(cells, start, hours)

    def assess(checkpoint):
        cell = cell_of(checkpoint.lat, checkpoint.lon, grid)
        sample = forecasts[cell][ceil((checkpoint.eta - start) / HOUR)]
        return describe_checkpoint(checkpoint, cell_index[cell], sample, load_lb)

    ranked = rank(
        [
            summarize(route, [assess(checkpoint) for checkpoint in checkpoints])
            for route, checkpoints in zip(routes, route_checkpoints)
        ]
    )
    return {
        "timezone": zone,
        "departure": iso(departure),
        "load_lb": load_lb,
        "interval_mi": interval_mi,
        "grid_deg": grid,
        "notice": route_notice(len(routes), complete),
        "recommendation": recommendation(ranked),
        "forecast": {
            "start": iso(start),
            "hours": SLIDER_HOURS,
            "cells": [level_digits(forecasts[cell], load_lb) for cell in cells],
        },
        "routes": ranked,
    }


def reject_past(departure: datetime):
    if departure < datetime.now(timezone.utc) - PAST_TOLERANCE:
        message = "Departure is in the past."
        raise PlannerError(message, status=400, fields={"departure": message})


def reject_beyond_forecast(departure: datetime, longest: timedelta, zone: ZoneInfo):
    last_day = datetime.now(timezone.utc).date() + timedelta(days=FORECAST_DAYS)
    forecast_end = datetime.combine(last_day, time(), timezone.utc)
    latest = forecast_end - max(longest, (SLIDER_HOURS - 1) * HOUR)
    latest = latest.replace(second=0, microsecond=0)
    if departure > latest:
        local = latest.astimezone(zone)
        raise PlannerError(
            "The forecast does not reach far enough. The latest departure for this trip is "
            f"{local:%B} {local.day}, {local:%H:%M} origin time.",
            status=422,
        )


def route_notice(count: int, complete: bool) -> str | None:
    if count == ROUTE_COUNT:
        return None
    if not complete:
        shown = "1 route is" if count == 1 else f"{count} routes are"
        return f"Some route searches failed, so only {shown} shown. Try again shortly."
    if count == 1:
        return "Only 1 distinct route exists for this trip."
    return f"Only {count} distinct routes exist for this trip."


def describe_checkpoint(checkpoint: Checkpoint, cell: int, sample: Sample, load_lb: int) -> dict:
    risk = classify(sample.gust_mph, sample.rain_in, sample.snow_in, load_lb)
    return {
        "mile": checkpoint.mile,
        "lat": checkpoint.lat,
        "lon": checkpoint.lon,
        "eta": iso(checkpoint.eta),
        "miles": checkpoint.miles,
        "cell": cell,
        "level": risk.level,
        "cause": risk.cause,
        "load_rule": risk.load_rule,
        **sample._asdict(),
    }


def summarize(route: Route, checkpoints: list[dict]) -> dict:
    levels = [checkpoint["level"] for checkpoint in checkpoints]
    miles = [checkpoint["miles"] for checkpoint in checkpoints]
    return {
        "distance_mi": checkpoints[-1]["mile"],
        "duration_s": round(route.duration_s),
        "arrival": checkpoints[-1]["eta"],
        "geometry": route.geometry,
        "level": max(levels),
        "avg_risk": average_risk(levels, miles),
        "miles": miles_by_level(levels, miles),
        "checkpoints": checkpoints,
    }


def level_digits(samples: list[Sample], load_lb: int) -> str:
    return "".join(
        str(classify(sample.gust_mph, sample.rain_in, sample.snow_in, load_lb).level)
        for sample in samples[:SLIDER_HOURS]
    )


def iso(moment: datetime) -> str:
    return f"{moment:%Y-%m-%dT%H:%M:%SZ}"
