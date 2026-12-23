from itertools import accumulate
from math import cos, radians

import polyline

from planner.routing import METERS_PER_MILE, Route

MILES_PER_DEGREE = 69.0


def make_route(moves, start=(40.0, -100.0), mph=60):
    points = [start]
    lengths = []
    for north, east in moves:
        steps = max(1, round((abs(north) + abs(east)) * 2))
        for _ in range(steps):
            lat, lon = points[-1]
            points.append(
                (
                    lat + north / steps / MILES_PER_DEGREE,
                    lon + east / steps / MILES_PER_DEGREE / cos(radians(start[0])),
                )
            )
            lengths.append((north**2 + east**2) ** 0.5 / steps)
    miles = list(accumulate(lengths, initial=0.0))
    return Route(
        geometry=polyline.encode(points),
        points=points,
        cum_m=[mile * METERS_PER_MILE for mile in miles],
        cum_s=[mile / mph * 3600 for mile in miles],
    )
