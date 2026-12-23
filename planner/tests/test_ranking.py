from django.test import SimpleTestCase

from planner.ranking import average_risk, miles_by_level, rank, recommendation


def summary(no_travel, severe, high, avg_risk, hours):
    return {
        "miles": [100.0, 0.0, high, severe, no_travel],
        "avg_risk": avg_risk,
        "duration_s": hours * 3600,
    }


class RankingTests(SimpleTestCase):
    def assert_winner(self, winner, loser, reason):
        for order in ([winner, loser], [loser, winner]):
            ranked = rank(order)
            self.assertEqual(ranked[0], winner)
            self.assertEqual(recommendation(ranked)["reason"], reason)

    def test_severe_miles_come_before_high_miles(self):
        self.assert_winner(
            summary(0, 0, 80, 0.9, 14),
            summary(0, 10, 0, 0.5, 10),
            "Fewest Severe miles (0 vs 10)",
        )

    def test_high_miles_come_before_average_risk(self):
        self.assert_winner(
            summary(0, 0, 25, 0.4, 10),
            summary(0, 0, 50, 0.3, 9),
            "Fewest High miles (25 vs 50)",
        )

    def test_average_risk_comes_before_time(self):
        self.assert_winner(
            summary(0, 0, 0, 0.18, 12),
            summary(0, 0, 0, 0.42, 10),
            "Lowest average risk (0.2 vs 0.4)",
        )

    def test_time_decides_when_average_risk_rounds_equal(self):
        self.assert_winner(
            summary(0, 0, 0, 0.24, 10),
            summary(0, 0, 0, 0.21, 15),
            "Equal weather risk, shortest travel time",
        )

    def test_miles_are_compared_as_whole_miles(self):
        self.assert_winner(
            summary(0, 12.4, 0, 1.0, 12),
            summary(0, 12.6, 0, 1.0, 10),
            "Fewest Severe miles (12 vs 13)",
        )
        self.assert_winner(
            summary(0, 12.4, 0, 1.0, 10),
            summary(0, 12.2, 0, 1.0, 12),
            "Equal weather risk, shortest travel time",
        )

    def test_no_travel_miles_come_first(self):
        self.assert_winner(
            summary(0, 40, 60, 1.5, 12),
            summary(5, 0, 0, 0.1, 8),
            "Fewest No Travel miles (0 vs 5)",
        )

    def test_unsafe_when_every_route_has_no_travel_miles(self):
        ranked = rank([summary(20, 0, 0, 0.9, 7), summary(5, 0, 0, 0.3, 8)])
        self.assertEqual(
            recommendation(ranked),
            {"safe": False, "reason": "Fewest No Travel miles (5 vs 20)"},
        )

    def test_single_route(self):
        self.assertEqual(
            recommendation([summary(0, 0, 0, 0, 1)]),
            {"safe": True, "reason": "Only route available"},
        )
        self.assertFalse(recommendation([summary(5, 0, 0, 0.2, 1)])["safe"])

    def test_summaries_are_weighted_by_miles(self):
        self.assertEqual(miles_by_level([0, 2, 0], [12.5, 25, 12.5]), [25, 0, 25, 0, 0])
        self.assertEqual(average_risk([0, 2, 0], [12.5, 25, 12.5]), 1.0)
