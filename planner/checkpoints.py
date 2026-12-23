from dataclasses import dataclass
from datetime import datetime, timedelta

from .routing import METERS_PER_MILE, Route

MIN_LAST_GAP_MILES = 1


@dataclass
class Checkpoint:
    mile: float
    lat: float
    lon: float
    eta: datetime
    miles: float


def build_checkpoints(route: Route, interval_mi: int, departure: datetime) -> list[Checkpoint]:
    total = round(route.distance_m / METERS_PER_MILE, 1)
    marks = [0]
    while total - marks[-1] - interval_mi > MIN_LAST_GAP_MILES:
        marks.append(marks[-1] + interval_mi)
    positions = [mark * METERS_PER_MILE for mark in marks] + [route.distance_m]
    marks.append(total)

    checkpoints = []
    for i, (mark, position) in enumerate(zip(marks, positions)):
        previous = marks[max(i - 1, 0)]
        following = marks[min(i + 1, len(marks) - 1)]
        lat, lon, seconds = route.locate(position)
        checkpoints.append(
            Checkpoint(
                mile=mark,
                lat=round(lat, 5),
                lon=round(lon, 5),
                eta=departure + timedelta(seconds=round(seconds)),
                miles=round((following - previous) / 2, 2),
            )
        )
    return checkpoints
