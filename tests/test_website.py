"""Check published file paths and the site's archived-data fallback."""

from datetime import date
from decimal import Decimal
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unittest
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.duplicate_ids = set()
        self.anchors = []
        self.assets = []
        self.document_links = []

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "a" and "href" in data:
            ref = data["href"]
            if ref.startswith("#"):
                self.anchors.append(ref[1:])
            repo_link = "https://github.com/orkunkinay/frugal/blob/main/"
            if ref.startswith(repo_link):
                self.document_links.append(urlparse(ref.removeprefix(repo_link)).path)
        if tag in {"img", "script", "link", "use"}:
            path = data.get("src") or data.get("href")
            if path and data.get("rel") != "canonical":
                self.assets.append(path)
        if "id" in data:
            key = data["id"]
            if key in self.ids:
                self.duplicate_ids.add(key)
            self.ids.add(key)


class WebsiteTests(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.page = Page()
        self.page.feed(self.html)
        self.results = json.loads((ROOT / "benchmarks/results.json").read_text(encoding="utf-8"))

    def test_local_assets_and_links_resolve(self):
        for path in self.page.assets:
            with self.subTest(path=path):
                self.assertTrue(path.startswith("./assets/"))
                self.assertTrue((ROOT / urlparse(path).path).is_file())
        for path in self.page.document_links:
            self.assertTrue((ROOT / path).is_file(), path)
        self.assertFalse(self.page.duplicate_ids)
        self.assertFalse(set(self.page.anchors) - self.page.ids)
        self.assertTrue((ROOT / "assets/frugal/social.png").is_file())
        self.assertTrue((ROOT / ".nojekyll").is_file())

    def test_default_replay_matches_recorded_human_workload(self):
        case = self.results["ambleout"]["replay"]["human visitors (40 sessions)"]
        for variant in ("before", "after"):
            result = case[variant]
            values = {
                "mb": f'{result["fotBytes"] / 1_000_000:.2f} MB',
                "runs": f'{result["invocations"]:,}',
                "hit": f'{100 * result["cdnHits"] / result["requests"]:.1f}%',
            }
            for metric, value in values.items():
                self.assertIn(f'id="case-{metric}-{variant}">{value}<', self.html)

    def test_default_benchmark_values_exist_without_javascript(self):
        detector = self.results["detection"]["by_fixture"].values()
        found = sum(row["tp"] for row in detector)
        known = found + sum(row["fn"] for row in detector)
        ledger = self.results["runtime"]
        error = float(self.results["simulation"]["reused_estimate_cold_percent_error"])
        for metric, value in {
            "detector": f"{found} / {known}",
            "overshoot": f'{ledger["overshoot_units"]} units',
            "admitted": str(ledger["admitted"]),
            "attempts": str(ledger["attempt_count"]),
            "forecast": f"~{error:.0f}%",
        }.items():
            self.assertIn(f'data-bench="{metric}">{value}<', self.html)
        context = json.loads((ROOT / "rsi/evidence/compact-context-cli-json.json").read_text(encoding="utf-8"))
        brief = context["rows"]["brief-scan"]
        before, after = (brief[mode]["tokens"]["o200k_base"] for mode in ("default", "compact"))
        self.assertIn(f"short audit report from {before} to {after} tokens", self.html)

    def test_pricing_example_matches_the_catalog_snapshot(self):
        book = json.loads((ROOT / "pricing/catalog.json").read_text(encoding="utf-8"))
        profile = "cloudflare-workers-paid"
        worker = book["profiles"][profile]
        script = (ROOT / "assets/frugal/site.js").read_text(encoding="utf-8")
        retrieved = worker["retrieved"]
        calendar_date = date.fromisoformat(retrieved)
        visible_date = f"{calendar_date.day} {calendar_date:%B %Y}"
        self.assertIn(f"{profile} retrieved {retrieved}", script)
        self.assertIn(f'<time id="sim-price-date" datetime="{retrieved}">{visible_date}</time>', self.html)
        keys = [("requests", "requestsIncluded", "requestRate"), ("cpu_ms", "millisecondsIncluded", "millisecondRate")]
        self.assertEqual(Decimal(re.search(r"fixed: (\d+(?:\.\d+)?),", script)[1]), Decimal(str(worker["fixed"])))
        for meter, included, rate in keys:
            entry = worker["meters"][meter]
            value = int(re.search(rf"{included}: ([\d_]+)", script)[1].replace("_", ""))
            match = re.search(rf"{rate}: ([\d.]+) / ([\d_]+)", script)
            tier = entry["tiers"][0]
            self.assertEqual(value, entry["included"])
            self.assertEqual(Decimal(match[1]), Decimal(str(tier["price"])))
            self.assertEqual(int(match[2].replace("_", "")), tier["per"])
