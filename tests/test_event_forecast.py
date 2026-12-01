import unittest

from benchmarks.rsi_round3 import event_fixture
from engine.measurement import forecast


class EventForecastTests(unittest.TestCase):
    def test_adds_an_explicit_projection_and_preserves_the_default(self):
        series, events, _, _ = event_fixture("staged-recovery")
        original = forecast(series)
        scenario = forecast(dict(series, events=list(reversed(events))))
        expected = scenario.pop("conditional")
        self.assertEqual(scenario, original)
        self.assertEqual(expected["usage"]["transfer"]["value"], 2520)
        self.assertEqual(expected["events"][0]["rate_per_day"], 220)

    def test_pricing_uses_the_conditioned_usage(self):
        series, events, _, _ = event_fixture("scheduled-burst")
        for point in series["points"]:
            point["usage"]["app/transfer"] = point["usage"].pop("transfer")
        events[0]["meter"] = "app/transfer"
        series.update(events=events, accounts={"app": "unit-test"}, currency="USD",
                      billable_meters={"app/transfer": "MB"}, coverage="complete")
        profiles = {"unit-test": {"currency": "USD", "retrieved": "2026-11-30", "fixed": 0,
                                  "sources": ["Synthetic"], "meters": {"transfer": {"unit": "MB",
                                      "tiers": [{"up_to": None, "price": 1}]}}}}
        result = forecast(series, profiles, "2026-11-30")
        self.assertEqual(result["pricing"]["expected"]["modeled_total"], 2100)
        self.assertEqual(result["conditional"]["pricing"]["modeled_total"], 2500)

    def test_rejects_unsupported_dates_units_and_overlap(self):
        series, events, _, _ = event_fixture("scheduled-burst")
        with self.assertRaisesRegex(ValueError, "overlap"):
            forecast(dict(series, events=events * 2))
        with self.assertRaisesRegex(ValueError, "match a meter"):
            forecast(dict(series, events=[dict(events[0], unit="GB")]))
        with self.assertRaisesRegex(ValueError, "within the cycle"):
            forecast(dict(series, events=[dict(events[0], start=series["start"])]))
