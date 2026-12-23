from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from planner.checkpoints import build_checkpoints
from planner.routing import METERS_PER_MILE, Route

from .factories import make_route

DEPARTURE = datetime(2026, 12, 24, 14, tzinfo=timezone.utc)


def marks_and_miles(distance_mi, interval_mi):
    checkpoints = build_checkpoints(make_route([(0, distance_mi)]), interval_mi, DEPARTURE)
    return [c.mile for c in checkpoints], [c.miles for c in checkpoints]


class CheckpointTests(SimpleTestCase):
    def test_even_marks(self):
        marks, miles = marks_and_miles(100, 25)
        self.assertEqual(marks, [0, 25, 50, 75, 100])
        self.assertEqual(miles, [12.5, 25, 25, 25, 12.5])

    def test_destination_is_added_after_last_mark(self):
        marks, miles = marks_and_miles(103, 50)
        self.assertEqual(marks, [0, 50, 100, 103])
        self.assertAlmostEqual(sum(miles), 103)

    def test_mark_next_to_destination_is_dropped(self):
        self.assertEqual(marks_and_miles(100.4, 50)[0], [0, 50, 100.4])

    def test_trip_shorter_than_interval(self):
        self.assertEqual(marks_and_miles(8, 50), ([0, 8], [4, 4]))

    def test_position_and_eta_interpolate_between_nodes(self):
        route = Route(
            geometry="",
            points=[(40.0, -100.0), (40.0, -99.0), (40.0, -98.0)],
            cum_m=[0, 40 * METERS_PER_MILE, 100 * METERS_PER_MILE],
            cum_s=[0, 2400, 9600],
        )
        first, middle, last = build_checkpoints(route, 50, DEPARTURE)
        self.assertEqual(first.eta, DEPARTURE)
        self.assertEqual(middle.eta, DEPARTURE + timedelta(seconds=3600))
        self.assertAlmostEqual(middle.lon, -98.83333)
        self.assertEqual(last.eta, DEPARTURE + timedelta(seconds=9600))
        self.assertEqual((last.lat, last.lon), (40.0, -98.0))
