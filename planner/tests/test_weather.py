from datetime import datetime, timezone
from unittest.mock import Mock, patch

import requests
from django.core.cache import cache
from django.test import SimpleTestCase

from planner.errors import PlannerError
from planner.weather import Sample, choose_grid, fetch_forecasts

START = datetime(2026, 12, 24, 14, tzinfo=timezone.utc)
CHICAGO = (41.9, -87.6)
DENVER = (39.7, -105.0)


def location(gust=20.0, wind=10.0, rain=0.0, showers=0.0, snow=0.0):
    return {
        "hourly": {
            "wind_gusts_10m": [gust] * 2,
            "wind_speed_10m": [wind] * 2,
            "rain": [rain] * 2,
            "showers": [showers] * 2,
            "snowfall": [snow] * 2,
        }
    }


def respond(payload=None, status=200):
    return patch(
        "planner.client.requests.get",
        return_value=Mock(status_code=status, json=Mock(return_value=payload)),
    )


class WeatherTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def assert_fails_with(self, status):
        with self.assertRaises(PlannerError) as caught:
            fetch_forecasts([CHICAGO], START, 2)
        self.assertEqual(caught.exception.status, status)

    def test_grid_coarsens_when_there_are_too_many_cells(self):
        self.assertEqual(choose_grid([(40, i / 10) for i in range(400)]), 0.1)
        self.assertEqual(choose_grid([(40, i / 10) for i in range(401)]), 0.25)
        self.assertEqual(choose_grid([(40, i / 10) for i in range(1500)]), 0.5)

    def test_single_location_response(self):
        with respond(location(rain=0.07, showers=0.03)):
            forecasts = fetch_forecasts([CHICAGO], START, 2)
        self.assertEqual(forecasts, {CHICAGO: [Sample(20.0, 10.0, 0.1, 0.0)] * 2})

    def test_cached_cells_are_not_requested_again(self):
        with respond(location(gust=30.0)):
            fetch_forecasts([CHICAGO], START, 2)
        with respond(location(gust=50.0)) as get:
            forecasts = fetch_forecasts([CHICAGO, DENVER], START, 2)
        self.assertEqual(get.call_args.kwargs["params"]["latitude"], "39.7")
        self.assertEqual(forecasts[CHICAGO][0].gust_mph, 30.0)
        self.assertEqual(forecasts[DENVER][0].gust_mph, 50.0)

    def test_missing_gust_falls_back_to_wind(self):
        with respond(location(gust=None, wind=12.0)):
            forecasts = fetch_forecasts([CHICAGO], START, 2)
        self.assertEqual(forecasts[CHICAGO][0].gust_mph, 12.0)

    def test_other_missing_values_fail(self):
        with respond(location(snow=None)):
            self.assert_fails_with(502)

    def test_provider_failures(self):
        with respond(status=429):
            self.assert_fails_with(503)
        with respond(status=500):
            self.assert_fails_with(502)
        with patch("planner.client.requests.get", side_effect=requests.Timeout):
            self.assert_fails_with(502)
