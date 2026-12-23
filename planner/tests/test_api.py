from datetime import datetime, time, timedelta, timezone
from unittest.mock import patch

from django.test import SimpleTestCase

from planner.weather import Sample

from .factories import make_route

ROUTES = [
    make_route([(0, 103)]),
    make_route([(20, 0), (0, 103), (-20, 0)]),
    make_route([(-15, 0), (0, 103), (15, 0)]),
]


def local_time(**offset):
    return f"{datetime.now(timezone.utc) + timedelta(**offset):%Y-%m-%dT%H:%M}"


def windy_north(cells, start, hours):
    return {
        cell: [Sample(50.0 if cell[0] > 40.2 else 10.0, 8.0, 0.0, 0.0)] * hours for cell in cells
    }


def rising_wind(cells, start, hours):
    return {cell: [Sample(hour, 0.0, 0.0, 0.0) for hour in range(hours)] for cell in cells}


class PlanTests(SimpleTestCase):
    def setUp(self):
        for name, options in {
            "timezone_at": {"return_value": "UTC"},
            "find_routes": {"return_value": (ROUTES, True)},
            "fetch_forecasts": {"side_effect": windy_north},
        }.items():
            patcher = patch(f"planner.plan.{name}", **options)
            patcher.start()
            self.addCleanup(patcher.stop)

    def post(self, **changes):
        trip = {
            "origin_lat": 40.0,
            "origin_lon": -100.0,
            "dest_lat": 40.0,
            "dest_lon": -98.0,
            "departure": local_time(hours=2),
            "load_lb": 42000,
            "interval_mi": 25,
        }
        return self.client.post("/api/plan", trip | changes, content_type="application/json")

    def test_plan(self):
        response = self.post()
        self.assertEqual(response.status_code, 200)
        plan = response.json()
        cells = plan["forecast"]["cells"]
        self.assertEqual([route["distance_mi"] for route in plan["routes"]], [103, 133, 143])
        self.assertEqual(
            plan["recommendation"],
            {"safe": True, "reason": "Equal weather risk, shortest travel time"},
        )
        self.assertGreater(plan["routes"][2]["miles"][4], 0)
        self.assertTrue(all(len(levels) == 49 for levels in cells))
        for route in plan["routes"]:
            self.assertAlmostEqual(sum(route["miles"]), route["distance_mi"])
            self.assertEqual(route["checkpoints"][0]["eta"], plan["departure"])
            self.assertEqual(route["checkpoints"][-1]["eta"], route["arrival"])
            for checkpoint in route["checkpoints"]:
                self.assertEqual(cells[checkpoint["cell"]][0], str(checkpoint["level"]))

    def test_departure_is_read_in_the_origin_time_zone(self):
        tomorrow = datetime.now(timezone.utc).date() + timedelta(days=1)
        with patch("planner.plan.timezone_at", return_value="America/Phoenix"):
            plan = self.post(departure=f"{tomorrow}T08:00").json()
        self.assertEqual(plan["departure"], f"{tomorrow}T15:00:00Z")

    def test_checkpoint_uses_the_forecast_hour_that_contains_its_eta(self):
        tomorrow = datetime.now(timezone.utc).date() + timedelta(days=1)
        with patch("planner.plan.fetch_forecasts", side_effect=rising_wind):
            plan = self.post(departure=f"{tomorrow}T08:20", interval_mi=50).json()
        gusts = [checkpoint["gust_mph"] for checkpoint in plan["routes"][0]["checkpoints"]]
        self.assertEqual(gusts, [1, 2, 2, 3])
        self.assertEqual(plan["forecast"]["start"], f"{tomorrow}T08:00:00Z")

    def test_heatmap_covers_the_first_48_hours_of_a_long_trip(self):
        slow = make_route([(0, 103)], mph=1.5)
        with (
            patch("planner.plan.find_routes", return_value=([slow], True)),
            patch("planner.plan.fetch_forecasts", side_effect=rising_wind),
        ):
            plan = self.post().json()
        self.assertEqual(plan["forecast"]["cells"][0], "0" * 25 + "1" * 10 + "3" * 10 + "4" * 4)

    def test_fewer_routes_sets_a_notice(self):
        with patch("planner.plan.find_routes", return_value=(ROUTES[:2], True)) as find_routes:
            plan = self.post().json()
        self.assertEqual(plan["notice"], "Only 2 distinct routes exist for this trip.")
        find_routes.cache_clear.assert_not_called()

    def test_failed_route_search_is_reported_and_not_cached(self):
        with patch("planner.plan.find_routes", return_value=(ROUTES[:2], False)) as find_routes:
            plan = self.post().json()
        self.assertEqual(
            plan["notice"],
            "Some route searches failed, so only 2 routes are shown. Try again shortly.",
        )
        find_routes.cache_clear.assert_called_once()

    def test_three_routes_are_cached_despite_a_failed_search(self):
        with patch("planner.plan.find_routes", return_value=(ROUTES, False)) as find_routes:
            plan = self.post().json()
        self.assertIsNone(plan["notice"])
        find_routes.cache_clear.assert_not_called()

    def test_invalid_fields(self):
        response = self.post(load_lb=90000, interval_mi=30, departure=5)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()["fields"]), {"load_lb", "interval_mi", "departure"})

    def test_same_origin_and_destination(self):
        response = self.post(dest_lon=-100.0)
        self.assertEqual(response.status_code, 400)
        self.assertIn("dest_lat", response.json()["fields"])

    def test_places_on_the_same_meridian(self):
        self.assertEqual(self.post(dest_lat=41.0, dest_lon=-100.0).status_code, 200)

    def test_extreme_departure_years(self):
        for departure in ("0001-01-01T00:00", "9999-12-31T23:00"):
            with self.subTest(departure=departure):
                response = self.post(departure=departure)
                self.assertEqual(response.status_code, 400)
                self.assertIn("departure", response.json()["fields"])
        self.assertEqual(self.post(departure="2100-12-31T23:59").status_code, 422)

    def test_malformed_body(self):
        response = self.client.post("/api/plan", "{", content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_past_departure(self):
        response = self.post(departure=local_time(hours=-3))
        self.assertEqual(response.status_code, 400)
        self.assertIn("departure", response.json()["fields"])

    def test_departure_past_the_forecast(self):
        slow = make_route([(0, 103)], mph=1.5)
        forecast_end = datetime.combine(
            datetime.now(timezone.utc).date() + timedelta(days=14), time()
        )
        for routes, hours in ((ROUTES, 48), ([slow], 103 / 1.5)):
            latest = forecast_end - timedelta(hours=hours)
            with (
                self.subTest(hours=hours),
                patch("planner.plan.find_routes", return_value=(routes, True)),
            ):
                accepted = self.post(departure=f"{latest:%Y-%m-%dT%H:%M}")
                rejected = self.post(departure=f"{latest + timedelta(minutes=1):%Y-%m-%dT%H:%M}")
                self.assertEqual(accepted.status_code, 200)
                self.assertEqual(rejected.status_code, 422)
                self.assertIn(
                    f"{latest:%B} {latest.day}, {latest:%H:%M}", rejected.json()["error"]
                )

    def test_unexpected_error_is_json(self):
        self.client.raise_request_exception = False
        with patch("planner.plan.rank", side_effect=RuntimeError):
            response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"error": "Something went wrong."})


class GeocodeTests(SimpleTestCase):
    def test_keeps_us_places(self):
        payload = {
            "features": [
                feature("US", name="Springfield", state="Illinois"),
                feature("US", housenumber="10", street="Main Street", city="Boston"),
                feature("CA", name="Springfield"),
            ]
        }
        with patch("planner.geocoding.get_json", return_value=payload):
            results = self.client.get("/api/geocode", {"q": "spring"}).json()["results"]
        self.assertEqual(
            results,
            [
                {"label": "Springfield, Illinois", "lat": 40.0, "lon": -90.0},
                {"label": "10 Main Street, Boston", "lat": 40.0, "lon": -90.0},
            ],
        )

    def test_short_query(self):
        self.assertEqual(self.client.get("/api/geocode?q=sp").json(), {"results": []})


def feature(country, **properties):
    return {
        "geometry": {"coordinates": [-90.0, 40.0]},
        "properties": {"countrycode": country, **properties},
    }
