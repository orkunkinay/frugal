import unittest

from benchmarks.rsi_round4 import late_fixture
from engine.measurement import forecast


class MeasurementCompletenessTests(unittest.TestCase):
    def test_provisional_values_do_not_advance_the_cutoff(self):
        series = late_fixture("provisional-zero")
        result = forecast(series, as_of="2026-11-08")
        self.assertEqual(str(result["cycle"]["complete_through"]), "2026-11-04")
        self.assertEqual(str(result["cycle"]["latest_report_through"]), "2026-11-08")
        self.assertEqual(result["cycle"]["provisional_points"], 4)
        self.assertEqual(result["cycle"]["unreported_days"], 4)
        self.assertEqual(result["meters"]["transfer"]["rate_per_day"]["expected"], 100)

    def test_finalized_zeroes_remain_valid_evidence(self):
        result = forecast(late_fixture("verified-zero"))
        self.assertNotIn("provisional_points", result["cycle"])
        self.assertEqual(result["meters"]["transfer"]["rate_per_day"]["expected"], 0)

    def test_requires_complete_evidence_and_rejects_ambiguous_status(self):
        with self.assertRaisesRegex(ValueError, "at least one complete snapshot"):
            forecast(late_fixture("no-complete-points"))
        series = late_fixture("verified-zero")
        series["points"][0]["complete"] = "false"
        with self.assertRaisesRegex(ValueError, "must be a boolean"):
            forecast(series)
