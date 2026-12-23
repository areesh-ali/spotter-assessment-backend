from django.test import SimpleTestCase

from planner.risk import (
    HIGH,
    LOW,
    MODERATE,
    NO_TRAVEL,
    SEVERE,
    Risk,
    classify,
    rain_level,
    snow_level,
    wind_level,
)


class RiskTests(SimpleTestCase):
    def assert_levels(self, function, expected):
        for value, level in expected.items():
            with self.subTest(value=value):
                self.assertEqual(function(value), level)

    def test_wind_bands(self):
        self.assert_levels(
            lambda wind: wind_level(wind, 20000),
            {
                24.9: LOW,
                25.0: MODERATE,
                34.5: MODERATE,
                35.0: HIGH,
                44.9: HIGH,
                45.0: SEVERE,
                54.9: SEVERE,
                55.0: NO_TRAVEL,
            },
        )

    def test_rain_bands(self):
        self.assert_levels(
            rain_level,
            {
                0.099: LOW,
                0.10: MODERATE,
                0.25: HIGH,
                0.50: SEVERE,
                1.00: SEVERE,
                1.001: NO_TRAVEL,
            },
        )

    def test_snow_bands(self):
        self.assert_levels(
            snow_level,
            {0.49: LOW, 0.5: MODERATE, 1.0: HIGH, 2.0: SEVERE, 3.0: SEVERE, 3.01: NO_TRAVEL},
        )

    def test_load_rules(self):
        cases = [
            (40, 40000, HIGH, False),
            (40, 40001, SEVERE, True),
            (34.9, 80000, MODERATE, False),
            (50, 30000, SEVERE, False),
            (50, 30001, NO_TRAVEL, True),
            (44.9, 45000, SEVERE, True),
            (55, 0, NO_TRAVEL, False),
        ]
        for wind, load, level, load_rule in cases:
            with self.subTest(wind=wind, load=load):
                self.assertEqual(classify(wind, 0, 0, load), Risk(level, "wind", load_rule))

    def test_worst_condition_sets_level_and_cause(self):
        self.assertEqual(classify(30, 0.6, 0.2, 20000), Risk(SEVERE, "rain", False))
        self.assertEqual(classify(40, 0, 1.5, 20000), Risk(HIGH, "wind", False))
        self.assertEqual(classify(0, 0.3, 1.5, 20000), Risk(HIGH, "snow", False))
        self.assertEqual(classify(5, 0, 0, 20000), Risk(LOW, None, False))
