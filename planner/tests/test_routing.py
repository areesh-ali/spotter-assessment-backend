from dataclasses import replace
from unittest.mock import patch

import polyline
from django.test import SimpleTestCase

from planner.errors import PlannerError
from planner.routing import anchor, fetch_routes, find_routes, fold_miles, overlap, select

from .factories import make_route

STRAIGHT = make_route([(0, 100)])
SPUR = make_route([(0, 50), (10, 0), (-10, 0), (0, 50)])
NORTHERN = make_route([(20, 0), (0, 100), (-20, 0)])
SOUTHERN = make_route([(-15, 0), (0, 100), (15, 0)])

NODES = [(41.0, -87.0), (41.1, -87.0), (41.2, -87.0), (41.3, -87.0)]
TWO_LEG_RESPONSE = {
    "code": "Ok",
    "routes": [
        {
            "geometry": polyline.encode(NODES),
            "duration": 1320.0,
            "legs": [
                {"annotation": {"distance": [11000.0, 11100.0], "duration": [400.0, 400.0]}},
                {"annotation": {"distance": [11200.0], "duration": [400.0]}},
            ],
        }
    ],
}


class RouteSelectionTests(SimpleTestCase):
    def test_overlap(self):
        self.assertEqual(overlap(STRAIGHT, STRAIGHT), 1.0)
        self.assertLess(overlap(STRAIGHT, NORTHERN), 0.2)

    def test_fold_miles(self):
        self.assertEqual(fold_miles(STRAIGHT), 0)
        self.assertAlmostEqual(fold_miles(SPUR), 10, delta=2)

    def test_select_keeps_distinct_routes_by_duration(self):
        duplicate = make_route([(0, 100)], mph=59)
        detour = make_route([(30, 0), (0, 100), (-30, 0)])
        candidates = [STRAIGHT, detour, NORTHERN, SPUR, duplicate, SOUTHERN]
        self.assertEqual(select(candidates), [STRAIGHT, SOUTHERN, NORTHERN])

    def test_select_drops_long_detours(self):
        detour = make_route([(30, 0), (0, 100), (-30, 0)])
        self.assertEqual(select([STRAIGHT, detour]), [STRAIGHT])

    def test_select_drops_a_route_contained_in_another(self):
        longer = make_route([(0, 100), (20, 0)])
        faster = make_route([(0, 100), (20, 0)], mph=90)
        self.assertEqual(select([STRAIGHT, longer]), [STRAIGHT])
        self.assertEqual(select([faster, STRAIGHT]), [faster])

    def test_select_keeps_a_primary_route_that_folds_back(self):
        self.assertEqual(select([SPUR]), [SPUR])

    def test_anchor_skips_nodes_near_the_base_route(self):
        route = fetch_two_leg_route()
        self.assertEqual(anchor(route, 20, avoid=set()), NODES[2])
        self.assertEqual(anchor(route, 20, avoid={(824, -1740)}), NODES[1])
        self.assertIsNone(anchor(route, 100, avoid=set()))


def fetch_two_leg_route():
    with patch("planner.routing.get_json", return_value=TWO_LEG_RESPONSE):
        return fetch_routes([NODES[0], NODES[2], NODES[3]])[0]


class FetchRoutesTests(SimpleTestCase):
    def test_legs_are_joined_and_scaled_to_route_duration(self):
        route = fetch_two_leg_route()
        self.assertEqual(route.points, NODES)
        self.assertEqual(route.cum_m, [0, 11000, 22100, 33300])
        for actual, expected in zip(route.cum_s, [0, 440, 880, 1320], strict=True):
            self.assertAlmostEqual(actual, expected)
        self.assertEqual(route.via_index, 2)

    def test_no_route_is_422(self):
        with patch("planner.routing.get_json", return_value={"code": "NoRoute"}):
            with self.assertRaises(PlannerError) as caught:
                fetch_routes(NODES[:2])
        self.assertEqual(caught.exception.status, 422)


class FindRoutesTests(SimpleTestCase):
    def setUp(self):
        find_routes.cache_clear()

    def find(self, southern_error=None):
        def respond(points, alternatives=False):
            if alternatives:
                return [STRAIGHT]
            if points[1][0] > STRAIGHT.points[0][0]:
                return [replace(NORTHERN, via_index=100)]
            if southern_error:
                raise southern_error
            return [replace(SOUTHERN, via_index=100)]

        with patch("planner.routing.fetch_routes", side_effect=respond):
            routes, complete = find_routes(STRAIGHT.points[0], STRAIGHT.points[-1])
        return [route.geometry for route in routes], complete

    def test_via_routes_join_the_base_route(self):
        geometries = [route.geometry for route in (STRAIGHT, SOUTHERN, NORTHERN)]
        self.assertEqual(self.find(), (geometries, True))

    def test_failed_via_requests_mark_the_search_incomplete(self):
        geometries = [STRAIGHT.geometry, NORTHERN.geometry]
        self.assertEqual(self.find(PlannerError("Unavailable")), (geometries, False))

    def test_unroutable_via_points_are_not_failures(self):
        geometries = [STRAIGHT.geometry, NORTHERN.geometry]
        self.assertEqual(self.find(PlannerError("No route", status=422)), (geometries, True))
