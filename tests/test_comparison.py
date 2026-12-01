import unittest

from benchmarks.rsi_round2 import meter_fixture
from benchmarks.rsi_round3 import reuse_fixture
from engine.comparison import compare_workloads, sweep_workloads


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

    def test_identical_baseline_scenarios_return_independent_reports(self):
        self.before["scenarios"] = {key: {} for key in self.after["scenarios"]}
        rows = self.compare("2027-12-01")
        rows["warm"]["baseline"]["stale"].clear()
        rows["warm"]["demand"]["requests"]["value"] = 0
        self.assertTrue(rows["expected"]["baseline"]["stale"])
        self.assertEqual(rows["expected"]["demand"]["requests"]["value"], 1000)


class SweepTests(unittest.TestCase):
    def setUp(self):
        self.before, self.after, self.profiles = reuse_fixture()

    def sweep(self, values, as_of="2026-11-30"):
        return sweep_workloads(self.before, self.after, self.profiles, "requests", "reuse", values, as_of)

    def test_nonmonotonic_result_and_exact_tie(self):
        result = self.sweep([0, ".2", ".4", ".5", ".6", 1])
        self.assertEqual([point["direction"] for point in result["points"]],
                         ["higher", "higher", "lower", "same", "higher", "higher"])
        self.assertEqual([[str(value) for value in pair] for pair in result["brackets"]], [["0.2", "0.4"]])
        self.assertEqual([str(value) for value in result["ties"]], ["0.5"])

    def test_unknown_pricing_never_creates_a_crossing(self):
        result = self.sweep([0, ".4", 1], "2027-12-01")
        self.assertTrue(all(point["delta"] is None for point in result["points"]))
        self.assertEqual(result["ties"], [])
        self.assertEqual(result["brackets"], [])

    def test_rejects_conflicting_or_unordered_axes(self):
        with self.assertRaises(ValueError):
            self.sweep([0, 1, ".5"])
        self.after["scenarios"] = {"burst": {"reuse": 1}}
        with self.assertRaises(ValueError):
            self.sweep([0, 1])
