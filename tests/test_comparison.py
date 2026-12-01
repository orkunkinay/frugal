import unittest

from benchmarks.rsi_round2 import meter_fixture
from engine.comparison import compare_workloads


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.before, self.profiles = meter_fixture(False)
        self.after, _ = meter_fixture(True)

    def compare(self, as_of="2026-11-30"):
        return compare_workloads(self.before, self.after, self.profiles, ["requests"], as_of)["scenarios"]

    def test_shift_in_meter_use_can_increase_total_bill(self):
        result = self.compare()
        row = result["expected"]
        self.assertEqual(row["direction"], "higher")
        self.assertLess(row["meters"]["app/origin"]["candidate"]["value"],
                        row["meters"]["app/origin"]["baseline"]["value"])
        self.assertEqual(result["warm"]["direction"], "lower")
        self.assertEqual(result["missing-cache"]["direction"], "unknown")

    def test_stale_or_incomplete_bills_leave_delta_unknown(self):
        self.assertIsNone(self.compare("2027-12-01")["expected"]["delta"])
        self.after["coverage"] = "partial"
        self.assertIsNone(self.compare()["expected"]["delta"])

    def test_mismatched_demand_is_rejected_in_any_scenario(self):
        self.after["scenarios"]["warm"]["requests"] = 1200
        with self.assertRaisesRegex(ValueError, "demand differs"):
            self.compare()

    def test_missing_coverage_and_different_scenarios_are_distinct(self):
        self.after["scenarios"].pop("warm")
        with self.assertRaisesRegex(ValueError, "same named scenarios"):
            self.compare()
