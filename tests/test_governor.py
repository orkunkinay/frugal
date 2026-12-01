from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import importlib.util
import sys
from tempfile import TemporaryDirectory
import unittest

from engine.generate import generate
from runtime.governor import Governor


def config():
    return {"version": 1, "start": 100, "end": 200, "budget": {"bytes": 100, "money": 10},
            "reserve": {"bytes": 20, "money": 2}, "burst": {"bytes": 40, "money": 4},
            "operations": {"page": {
                "fresh": {"priority": "optional", "cost": {"bytes": 20, "money": 2}, "max_in_flight": 2},
                "cached": {"priority": "essential", "cost": {"bytes": 2, "money": 1}}
            }}}


class GovernorTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.db = self.path / "gov.db"
        self.now = 100
        self.gov = Governor(self.db, config(), clock=lambda: self.now)

    def test_concurrent_process_connections_do_not_overshoot(self):
        with ThreadPoolExecutor(max_workers=12) as pool:
            decisions = list(pool.map(lambda i: self.gov.admit("page", f"event-{i}"), range(50)))
        actions = [item.action for item in decisions if item.status == "admitted"]
        self.assertEqual(actions.count("fresh"), 2)
        self.assertEqual(actions.count("cached"), 6)
        self.assertEqual(sum(2 if action == "fresh" else 1 for action in actions), 10)
        self.assertEqual(self.gov.admit("page", "event-0").status in {"duplicate", "deferred"}, True)

    def test_crash_resume_duplicate_settlement_and_overshoot_freeze(self):
        decision = self.gov.admit("page", "job-1")
        restarted = Governor(self.db, config(), clock=lambda: self.now)
        self.assertEqual(restarted.admit("page", "job-1").status, "duplicate")
        usage = {"bytes": 21, "money": 2}
        restarted.settle(decision.receipt, usage)
        restarted.settle(decision.receipt, usage)
        self.assertEqual(self.gov.admit("page", "another").status, "frozen")
        with self.assertRaises(ValueError):
            restarted.settle(decision.receipt, {"bytes": 0, "money": 0})

    def test_pacing_releases_optional_allowance_and_external_usage_is_monotone(self):
        for i in range(2):
            decision = self.gov.admit("page", str(i))
            self.gov.settle(decision.receipt, {"bytes": 20, "money": 2})
        self.now = 170
        self.assertEqual(self.gov.admit("page", "more").action, "fresh")
        self.gov.update_external({"bytes": 80, "money": 0})
        self.assertEqual(self.gov.admit("page", "later").status, "frozen")
        with self.assertRaises(ValueError):
            self.gov.update_external({"bytes": 79, "money": 0})

    def test_retry_hint_uses_first_eligible_optional_alternative_with_rounding(self):
        policy = config()
        policy["operations"]["page"] = {
            "fresh": {"priority": "optional", "cost": {"bytes": 70, "money": 6}},
            "cached": {"priority": "optional", "cost": {"bytes": 63, "money": 6}},
        }
        governor = Governor(self.path / "paced.db", policy, clock=lambda: self.now)
        self.assertEqual(governor.admit("page", "job").retry_at, None)
        self.assertEqual(governor.admit("page", "job", retry_hint=True).retry_at, 158)
        self.now = 157
        self.assertEqual(governor.admit("page", "job").status, "deferred")
        self.now = 158
        self.assertEqual(governor.admit("page", "job").action, "cached")

    def test_cycles_do_not_overlap_or_replay_keys(self):
        self.gov.admit("page", "persisted")
        later = deepcopy(config())
        later.update(start=150, end=250)
        with self.assertRaises(ValueError):
            Governor(self.db, later)
        later["start"] = 200
        self.now = 200
        next_cycle = Governor(self.db, later, clock=lambda: self.now)
        self.assertEqual(self.gov.admit("page", "new").status, "outside-cycle")
        self.assertEqual(next_cycle.admit("page", "persisted").status, "duplicate")
        self.assertEqual(next_cycle.admit("page", "new").status, "admitted")

    def test_generated_module_standalone_and_no_overwrite(self):
        file = self.path / "sample_guard.py"
        generate(config(), file)
        spec = importlib.util.spec_from_file_location("sample_guard", file)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        self.addCleanup(sys.modules.pop, spec.name)
        spec.loader.exec_module(module)
        guard = module.Governor(self.path / "compiled.db", clock=lambda: self.now)
        self.assertEqual(guard.admit("page", "one").action, "fresh")
        batch = guard.admit_batch([("page", "one"), ("page", "two")])
        self.assertEqual([(item.status, item.action) for item in batch],
                         [("duplicate", "fresh"), ("admitted", "fresh")])
        with self.assertRaises(FileExistsError):
            generate(config(), file)


if __name__ == "__main__":
    unittest.main()
