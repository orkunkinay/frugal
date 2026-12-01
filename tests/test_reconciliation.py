import unittest

from benchmarks.rsi_coverage import ARCHIVE, ROOT, fixture
from engine.data import load
from engine.reconciliation import reconcile


class CoverageTests(unittest.TestCase):
    def manifest(self, name):
        return fixture(name, load(ROOT / ARCHIVE))

    def test_observability_does_not_resolve_billed_transfer(self):
        result = reconcile(self.manifest("archived-observability"))
        self.assertEqual(result["coverage"], "partial")
        self.assertEqual(result["meters"]["web/invocations"]["value"], 586959)
        self.assertIsNone(result["meters"]["web/origin_gb"]["value"])
        self.assertEqual(result["meters"]["web/origin_gb"]["excluded"]["vercel-observability"], "kind")

    def test_no_implicit_merge_or_window_conversion(self):
        duplicate = reconcile(self.manifest("duplicate"))
        self.assertEqual(duplicate["meters"]["web/origin_gb"]["status"], "conflict")
        wrong_window = reconcile(self.manifest("wrong-window"))
        self.assertEqual(wrong_window["meters"]["db/egress_gb"]["excluded"]["synthetic-bill"], "window")
        self.assertEqual(reconcile(self.manifest("wrong-unit"))["meters"]["web/origin_gb"]["status"],
                         "incompatible-unit")

    def test_requires_valid_utc_windows_and_unique_ids(self):
        manifest = self.manifest("matched-bill")
        self.assertEqual(reconcile(manifest)["coverage"], "complete")
        manifest["snapshots"].append(manifest["snapshots"][0])
        with self.assertRaisesRegex(ValueError, "unique identifier"):
            reconcile(manifest)
        manifest["window"]["start"] = "2026-11-24"
        with self.assertRaisesRegex(ValueError, "UTC timestamps"):
            reconcile(manifest)
