from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest

from scripts.rsi import ROOT, load_state, net_value, plan, record, report_bytes, retrieve, verdict
from engine.data import as_json, load


class RSITests(unittest.TestCase):
    def setUp(self):
        self.state = load_state(Path(__file__).with_name("fixtures") / "rsi-state.json")

    def test_scheduler_respects_budgets_and_skips_completed_work(self):
        result = plan(self.state, 12, 1200, 3)
        self.assertEqual([choice["id"] for choice in result["choices"]], ["local-probe"])
        self.assertLessEqual(sum(choice["seconds"] for choice in result["choices"]), 12)
        self.assertLessEqual(sum(choice["tokens"] for choice in result["choices"]), 1200)
        self.assertTrue(all(self.state["hypotheses"][choice["id"]]["status"] == "queued"
                            for choice in result["choices"]))
        self.assertTrue(plan(self.state, 0, 0, 3)["stop"])

    def test_uneconomic_or_paid_options_are_deferred(self):
        state = deepcopy(self.state)
        entry = state["hypotheses"]["meter-coupling"]
        entry["status"] = "queued"
        entry["estimate"]["experiment_usd"] = 1
        result = plan(state, 90, 18000, 10)
        self.assertEqual(result["deferred"]["meter-coupling"], "needs-review-or-paid-authorization")
        self.assertEqual(result["deferred"]["long-lived-index"], "estimated-value-does-not-cover-cost")

    def test_retrieval_ranks_overlap_and_is_bounded(self):
        knowledge = dict(version=1, entries={
            "a-forecast": dict(tags=["forecast"]),
            "b-diff-scan": dict(tags=["analysis", "git"]),
            "c-provider": dict(tags=["vercel"]),
        })
        entries = retrieve(knowledge, ["analysis", "git", "forecast"], 1)
        self.assertEqual([entry["id"] for entry in entries], ["b-diff-scan"])

    def test_net_value_distinguishes_uncertainty_and_missing_cost(self):
        bounded = {"low": 1, "high": 3}
        experiment = {"version": 1, "kind": "projected", "scope": "test", "period": "month",
                      "currency": "USD", "baseline": {"low": 18, "high": 25},
                      "candidate": {"low": 6, "high": 8},
                      "overhead": {x: bounded for x in ("operating", "experiment", "implementation", "maintenance")}}
        self.assertEqual(net_value(experiment)["net"], {"low": -2, "high": 15})
        self.assertEqual(net_value(experiment)["decision"], "measure")
        experiment["overhead"]["experiment"] = None
        self.assertIsNone(net_value(experiment)["net"])

    def test_pinned_gate_rejects_malformed_or_cherry_picked_evidence(self):
        report = load(ROOT / "rsi/evidence/diff-scan-focused.json")
        self.assertTrue(verdict(self.state, report))
        report["rows"].pop("python-services")
        with self.assertRaises(ValueError):
            verdict(self.state, report)
        rejected = load(ROOT / "rsi/evidence/forecast-short-window.json")
        self.assertFalse(verdict(self.state, rejected))
        rejected["passed"] = True
        with self.assertRaises(ValueError):
            verdict(self.state, rejected)

    def test_context_acceptance_is_anchored_separately(self):
        entry = self.state["hypotheses"]["context-handoff"]
        report = load(ROOT / "rsi/evidence/context-brief.json")
        self.assertTrue(verdict(self.state, report, entry))
        with self.assertRaises(ValueError):
            verdict(self.state, report)

    def test_round_two_decisions_check_frozen_evidence(self):
        hypotheses = self.state["hypotheses"]
        report = load(ROOT / "rsi/evidence/meter-coupling.json")
        self.assertTrue(verdict(self.state, report, hypotheses["meter-coupling"]))
        report["rows"]["expected"]["observed_delta"] = "-1.20"
        with self.assertRaises(ValueError):
            verdict(self.state, report, hypotheses["meter-coupling"])
        forecast = load(ROOT / "rsi/evidence/regime-confirmation.json")
        self.assertFalse(verdict(self.state, forecast, hypotheses["confirmed-regime-switch"]))

    def test_record_is_explicit_and_cannot_repeat_a_decision(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            self.state["hypotheses"]["focus-scan"]["status"] = "queued"
            path.write_text(as_json(self.state))
            report = ROOT / "rsi/evidence/diff-scan-focused.json"
            self.assertEqual(record(path, "focus-scan", report)["status"], "accepted")
            with self.assertRaises(ValueError):
                record(path, "focus-scan", report)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires named pipes")
    def test_report_reader_rejects_a_named_pipe(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.json"
            os.mkfifo(path)
            with self.assertRaises(OSError):
                report_bytes(path)
