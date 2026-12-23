from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from itertools import accumulate
from math import atan2, cos, degrees, floor, radians

import polyline
from django.conf import settings

from .client import get_json
from .errors import PlannerError

METERS_PER_MILE = 1609.344
ROUTE_COUNT = 3
MIN_TRIP_MILES = 1

VIA_OFFSETS = (0.10, -0.10, 0.20, -0.20, 0.35, -0.35)
WORKERS = 6
ANCHOR_SPEED_RATIO = 0.95
ANCHOR_RUN_MILES = 3

CORRIDOR_CELL_DEG = 0.05
MAX_DETOUR = 1.5
MAX_OVERLAP = 0.90

FOLD_STEP_MILES = 0.25
FOLD_CELL_DEG = 0.004
FOLD_MIN_GAP = 8
FOLD_ANGLE_DEG = 150
MAX_FOLD_MILES = 1.0


@dataclass(frozen=True)
class Route:
    geometry: str
    points: list[tuple[float, float]]
    cum_m: list[float]
    cum_s: list[float]
    via_index: int | None = None

    @property
    def distance_m(self):
        return self.cum_m[-1]

    @property
    def duration_s(self):
        return self.cum_s[-1]

    def locate(self, meters):
        end = min(max(bisect_right(self.cum_m, meters), 1), len(self.cum_m) - 1)
        start = end - 1
        length = self.cum_m[end] - self.cum_m[start]
        share = (meters - self.cum_m[start]) / length if length else 1
        (lat1, lon1), (lat2, lon2) = self.points[start], self.points[end]
        seconds = self.cum_s[start] + share * (self.cum_s[end] - self.cum_s[start])
        return lat1 + share * (lat2 - lat1), lon1 + share * (lon2 - lon1), seconds


def fetch_routes(points: list[tuple[float, float]], alternatives: bool = False) -> list[Route]:
    coordinates = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    payload = get_json(
        "Routing",
        f"{settings.OSRM_URL}/route/v1/driving/{coordinates}",
        {
            "overview": "full",
            "geometries": "polyline",
            "annotations": "duration,distance",
            "alternatives": ROUTE_COUNT if alternatives else "false",
        },
        accepted=(200, 400),
    )
    if payload["code"] in ("NoRoute", "NoSegment"):
        raise PlannerError("No drivable route between these places.", status=422)
    if payload["code"] != "Ok":
        raise PlannerError("Routing service is unavailable.")
    return [parse_route(route) for route in payload["routes"]]


def parse_route(data: dict) -> Route:
    legs = [leg["annotation"] for leg in data["legs"]]
    cum_m = list(accumulate((d for leg in legs for d in leg["distance"]), initial=0.0))
    cum_s = list(accumulate((s for leg in legs for s in leg["duration"]), initial=0.0))
    scale = data["duration"] / cum_s[-1] if cum_s[-1] else 1
    return Route(
        geometry=data["geometry"],
        points=polyline.decode(data["geometry"]),
        cum_m=cum_m,
        cum_s=[seconds * scale for seconds in cum_s],
        via_index=len(legs[0]["distance"]) if len(legs) > 1 else None,
    )


def via_points(origin, destination, base: Route) -> list[tuple[float, float]]:
    mid_lat, mid_lon = base.points[len(base.points) // 2]
    lon_scale = cos(radians(mid_lat))
    north = destination[0] - origin[0]
    east = (destination[1] - origin[1]) * lon_scale
    return [
        (mid_lat + offset * east, mid_lon - offset * north / lon_scale) for offset in VIA_OFFSETS
    ]


def median_speed(route: Route) -> float:
    segments = sorted(
        ((m2 - m1) / (s2 - s1), m2 - m1)
        for m1, m2, s1, s2 in zip(route.cum_m, route.cum_m[1:], route.cum_s, route.cum_s[1:])
        if s2 > s1
    )
    half = sum(length for _, length in segments) / 2
    covered = 0
    for speed, length in segments:
        covered += length
        if covered >= half:
            return speed


def fast_runs(route: Route, min_speed: float) -> list[tuple[int, int]]:
    runs = []
    start = 0
    last = len(route.points) - 1
    for i in range(last):
        meters = route.cum_m[i + 1] - route.cum_m[i]
        seconds = route.cum_s[i + 1] - route.cum_s[i]
        if meters < min_speed * seconds:
            runs.append((start, i))
            start = i + 1
    runs.append((start, last))
    min_length = ANCHOR_RUN_MILES * METERS_PER_MILE
    return [(a, b) for a, b in runs if route.cum_m[b] - route.cum_m[a] >= min_length]


def anchor(route: Route, min_speed: float, avoid: set) -> tuple[float, float] | None:
    via_m = route.cum_m[route.via_index]
    nodes = [
        i
        for start, end in fast_runs(route, min_speed)
        for i in range(start, end + 1)
        if cell(route.points[i], CORRIDOR_CELL_DEG) not in avoid
    ]
    if not nodes:
        return None
    return route.points[min(nodes, key=lambda i: abs(route.cum_m[i] - via_m))]


def cell(point: tuple[float, float], size: float) -> tuple[int, int]:
    return floor(point[0] / size), floor(point[1] / size)


def sample(route: Route, step_m: float) -> list[tuple[float, float]]:
    return [route.locate(i * step_m)[:2] for i in range(int(route.distance_m / step_m) + 1)]


def corridor(route: Route) -> list[tuple[int, int]]:
    return [cell(point, CORRIDOR_CELL_DEG) for point in sample(route, METERS_PER_MILE)]


def overlap(a: Route, b: Route) -> float:
    covered = set(corridor(a))
    cells = corridor(b)
    return sum(c in covered for c in cells) / len(cells)


def heading(a: tuple[float, float], b: tuple[float, float]) -> float:
    return degrees(atan2((b[1] - a[1]) * cos(radians(a[0])), b[0] - a[0]))


def fold_miles(route: Route) -> float:
    points = sample(route, FOLD_STEP_MILES * METERS_PER_MILE)
    visited = {}
    folded = 0
    for i, (point, following) in enumerate(zip(points, points[1:])):
        direction = heading(point, following)
        row, column = cell(point, FOLD_CELL_DEG)
        nearby = (
            earlier
            for r in range(row - 1, row + 2)
            for c in range(column - 1, column + 2)
            for earlier in visited.get((r, c), ())
        )
        folded += any(
            i - j >= FOLD_MIN_GAP and abs((direction - d + 180) % 360 - 180) > FOLD_ANGLE_DEG
            for j, d in nearby
        )
        visited.setdefault((row, column), []).append((i, direction))
    return folded * FOLD_STEP_MILES


def is_duplicate(route: Route, chosen: list[Route]) -> bool:
    return any(
        overlap(route, other) >= MAX_OVERLAP or overlap(other, route) >= MAX_OVERLAP
        for other in chosen
    )


def select(candidates: list[Route], limit: int = ROUTE_COUNT) -> list[Route]:
    primary = candidates[0]
    chosen = []
    for route in sorted(candidates, key=lambda route: route.duration_s):
        if len(chosen) == limit or route.duration_s > MAX_DETOUR * primary.duration_s:
            break
        if is_duplicate(route, chosen):
            continue
        if route is primary or fold_miles(route) <= MAX_FOLD_MILES:
            chosen.append(route)
    return chosen


def fetch_via_routes(origin, destination, vias) -> tuple[list[Route], bool]:
    def fetch(via):
        try:
            return fetch_routes([origin, via, destination])
        except PlannerError as error:
            return [] if error.status == 422 else None

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(fetch, vias))
    return [route for routes in results if routes for route in routes], None not in results


@lru_cache(maxsize=8)
def find_routes(
    origin: tuple[float, float], destination: tuple[float, float]
) -> tuple[list[Route], bool]:
    base = fetch_routes([origin, destination], alternatives=True)
    if base[0].distance_m < MIN_TRIP_MILES * METERS_PER_MILE:
        raise PlannerError("Origin and destination are less than a mile apart.", status=422)
    vias = via_points(origin, destination, base[0])
    detours, detours_complete = fetch_via_routes(origin, destination, vias)
    min_speed = ANCHOR_SPEED_RATIO * median_speed(base[0])
    avoid = set(corridor(base[0]))
    anchors = [anchor(route, min_speed, avoid) for route in detours]
    anchored, anchored_complete = fetch_via_routes(origin, destination, [a for a in anchors if a])
    return select(base + detours + anchored), detours_complete and anchored_complete
