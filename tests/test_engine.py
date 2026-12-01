from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from engine.cache_replay import replay_cache
from engine.cost import meter_charge, prices, quote
from engine.data import as_json, decode_json, load
from engine.imports import vercel_snapshot
from engine.measurement import forecast, measurement
from engine.model import simulate
from engine.policy import check, frontier

ROOT = Path(__file__).resolve().parents[1]
AS_OF = "2026-11-30"
PROFILES = prices(load(ROOT / "pricing/catalog.json"))
EXAMPLES = ROOT / "examples"


class CostTests(unittest.TestCase):
    def test_marginal_tiers_and_allowance(self):
        rate = {"included": 5, "tiers": [{"up_to": 10, "price": 2}, {"up_to": None, "price": 1}]}
        self.assertEqual(meter_charge(rate, Decimal(20)), (25, 0, 15))
        self.assertEqual(meter_charge(rate, Decimal(3)), (0, 2, 0))

    def test_allowance_is_distinct_from_free_and_unknown(self):
        self.assertEqual(meter_charge({"included": 10}, Decimal(0)), (0, 10, 0))
        self.assertEqual(meter_charge({"included": 10}, Decimal(11)), (None, 0, 1))
        self.assertEqual(meter_charge({}, Decimal(0)), (None, None, 0))
        self.assertEqual(meter_charge({"tiers": [{"up_to": None, "price": 0}]}, Decimal(11))[0], 0)

    def test_fee_credit_and_multi_provider(self):
        values = {"web/origin_gb": {"unit": "GB", "value": 1000},
                  "db/egress_gb": {"unit": "GB", "value": 300}}
        result = quote(PROFILES, {"web": "vercel-pro-iad1", "db": "supabase-pro"}, values, "USD", AS_OF)
        self.assertEqual(result["modeled_total"], Decimal("89.50"))
        self.assertEqual(result["accounts"]["web"]["credit_applied"], 20)

    def test_quote_keeps_unknown_and_rejects_unit_mismatch(self):
        sample = {"db/egress_gb": {"unit": "GB", "value": None}}
        result = quote(PROFILES, {"db": "supabase-pro"}, sample, "USD", "2027-12-01")
        self.assertIsNone(result["modeled_total"])
        self.assertEqual(result["known_subtotal"], 25)
        self.assertEqual(result["stale"], ["db"])
        sample["db/egress_gb"]["unit"] = "MiB"
        with self.assertRaises(ValueError):
            quote(PROFILES, {"db": "supabase-pro"}, sample, "USD", AS_OF)

    def test_official_example_and_sensitivity(self):
        model = load(EXAMPLES / "workload.json")
        result = simulate(model, PROFILES, AS_OF)
        self.assertEqual(result["scenarios"]["expected"]["pricing"]["modeled_total"], Decimal("6.5"))
        self.assertEqual(result["scenarios"]["best"]["pricing"]["modeled_total"], 5)
        self.assertEqual(result["scenarios"]["tenfold"]["usage"]["edge/requests"]["value"], 150_000_000)
        self.assertGreater(result["sensitivity"][0]["cost_delta"], 0)

    def test_unpriced_sensitivity_preserves_usage_deltas(self):
        model = load(EXAMPLES / "workload.json")
        priced = simulate(model, PROFILES, AS_OF)
        unpriced = simulate(model, None)
        for name, sample in unpriced["scenarios"].items():
            self.assertEqual(sample, dict(priced["scenarios"][name], pricing={}))
        expected = {row["variable"]: dict(row, cost_delta=None) for row in priced["sensitivity"]}
        self.assertEqual({row["variable"]: row for row in unpriced["sensitivity"]}, expected)

    def test_cache_replay_cli_preserves_unknown_missing_response_sizes(self):
        output = subprocess.check_output(
            [sys.executable, str(ROOT / "scripts/frugal.py"), "replay-cache", str(EXAMPLES / "cache-trace.json")])
        report = decode_json(output)
        self.assertEqual(report, replay_cache(load(EXAMPLES / "cache-trace.json")))
        self.assertIsNone(report["capacities"][0]["origin_bytes"])
        self.assertEqual(report["capacities"][-1]["origin_bytes"], 2250)

    def test_route_comparison_cli_keeps_native_units(self):
        before = load(EXAMPLES / "vercel-attribution.json")
        after = deepcopy(before)
        for key in ("ungrouped", "grouped"):
            after[key]["window"] = {"start": "2026-11-26T00:00:00Z", "end": "2026-11-27T00:00:00Z"}
        field = "vercel_function_invocation_fot_out_bytes_sum"
        after["ungrouped"]["summary"][0][field] += 1
        after["grouped"]["summary"][0][field] += 1
        with TemporaryDirectory() as directory:
            pair = Path(directory) / "comparison.json"
            pair.write_text(as_json(dict(version=1, baseline=before, candidate=after)))
            output = subprocess.check_output([sys.executable, str(ROOT / "scripts/frugal.py"),
                                              "compare-vercel-attribution", str(pair)])
        report = decode_json(output)
        self.assertEqual(report["unit"], "bytes")
        self.assertEqual(report["total_delta"], "1")
        self.assertEqual(report["routes"][0]["delta"], {"low": "1", "high": "1"})

    def test_missing_required_meter_blocks_total(self):
        model = load(EXAMPLES / "workload.json")
        model["terms"].pop()
        result = simulate(model, PROFILES, AS_OF)["scenarios"]["expected"]
        self.assertEqual(result["pricing"]["unknown"], ["edge/cpu_ms"])
        self.assertIsNone(result["pricing"]["modeled_total"])

    def test_disallows_non_arithmetic_and_retains_missing_assumptions(self):
        model = load(EXAMPLES / "workload.json")
        model["variables"]["sessions"]["value"] = None
        self.assertIsNone(simulate(model, PROFILES, AS_OF)["scenarios"]["expected"]["pricing"]["modeled_total"])
        for expression in ("open('private')", "4 ** 40000", "sessions.__class__", "10/0"):
            model["terms"][0]["expression"] = expression
            with self.subTest(expression=expression), self.assertRaises(ValueError):
                simulate(model, PROFILES, AS_OF)


class MeasurementsAndPolicy(unittest.TestCase):
    def setUp(self):
        self.model = load(EXAMPLES / "workload.json")
        self.policy = load(EXAMPLES / "frugal.json")

    def test_policies_pass_and_fail(self):
        result = simulate(self.model, PROFILES, AS_OF)["scenarios"]
        self.assertTrue(check(self.policy, result["expected"])["pass_"])
        self.assertFalse(check(self.policy, result["worst"])["pass_"])

    def test_cost_gate_does_not_accept_partial_or_stale_value(self):
        self.model["coverage"] = "partial"
        result = simulate(self.model, PROFILES, "2027-12-01")["scenarios"]["expected"]
        statuses = [c["status"] for c in check(self.policy, result)["checks"]]
        self.assertEqual(statuses, ["unknown", "unknown", "pass"])

    def test_exception_is_bounded_and_dated(self):
        sample = simulate(self.model, PROFILES, AS_OF)["scenarios"]["expected"]
        self.policy["constraints"][0]["limit"] = 8
        self.policy["exceptions"] = {"budget": {"bound": 7, "reason": "test", "approval": "PR 42",
                                                  "expires": AS_OF}}
        self.assertTrue(check(self.policy, sample, as_of=AS_OF)["pass_"])
        self.assertFalse(check(self.policy, sample, as_of="2026-12-01")["pass_"])

    def test_regression_requires_comparable_workload_and_missing_fails(self):
        self.policy["constraints"] = [{"id": "growth", "metric": "edge/requests", "unit": "count",
                                       "op": "max_growth_percent", "limit": 10}]
        candidate = simulate(self.model, PROFILES, AS_OF)["scenarios"]["expected"]
        self.assertFalse(check(self.policy, candidate)["pass_"])
        baseline = deepcopy(candidate)
        baseline["usage"]["edge/requests"]["value"] = 0
        self.assertEqual(check(self.policy, candidate, baseline)["checks"][0]["status"], "growth-from-zero")
        baseline["kind"] = "measured"
        with self.assertRaises(ValueError):
            check(self.policy, candidate, baseline)

    def test_vercel_import_normalizes_only_ungrouped_summary(self):
        document = {"version": 1, "scope": "window", "source": "CLI", "account": "web",
                    "exports": {"origin_gb": {"summary": [{"vercel_function_invocation_fot_out_bytes_sum": 2500000000}]},
                                "invocations": {"summary": []}}}
        sample = measurement(vercel_snapshot(document))
        self.assertEqual(sample["usage"]["web/origin_gb"]["value"], Decimal("2.5"))
        self.assertIsNone(sample["usage"]["web/invocations"]["value"])
        document["exports"]["origin_gb"]["summary"][0]["route"] = "/"
        with self.assertRaises(ValueError):
            vercel_snapshot(document)

    def test_forecast_anomaly_allowance_budget_and_missing(self):
        data = load(EXAMPLES / "series.json")
        result = forecast(data, PROFILES, AS_OF)
        self.assertTrue(result["meters"]["edge/requests"]["upward_anomaly"])
        self.assertEqual(result["meters"]["edge/requests"]["remaining"], 7_000_000)
        self.assertIsNone(result["budget"]["days_to_limit"]["expected"])
        self.assertEqual(result["budget"]["status"]["expected"], "beyond_cycle")
        self.assertGreater(result["budget"]["days_to_limit"]["high"], 0)
        data["points"][-1]["usage"]["edge/cpu_ms"]["value"] = None
        result = forecast(data, PROFILES, AS_OF)
        self.assertIsNone(result["pricing"]["high"]["modeled_total"])
        self.assertEqual(result["budget"]["status"]["high"], "unknown")

    def test_frontier(self):
        result = frontier(load(EXAMPLES / "frontier.json"))
        self.assertEqual(result["efficient"], ["cache", "dynamic", "publish-on-change"])
        self.assertEqual(result["excluded"]["nightly-snapshot"], ["max_staleness_min"])

    def test_cli_exit_codes(self):
        base = [sys.executable, str(ROOT / "scripts/frugal.py"), "check",
                str(EXAMPLES / "frugal.json"), str(EXAMPLES / "workload.json"), "--kind", "projected",
                "--as-of", AS_OF]
        for scenario, code in (("expected", 0), ("worst", 1), ("not-a-scenario", 2)):
            with self.subTest(scenario=scenario):
                run = subprocess.run(base + ["--scenario", scenario], capture_output=True, timeout=5)
                self.assertEqual(run.returncode, code, run.stderr)


if __name__ == "__main__":
    unittest.main()
