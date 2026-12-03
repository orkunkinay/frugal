import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from engine.discovery import brief_scan, scan
from engine.trace import trace

ROOT = Path(__file__).resolve().parents[1]


class DiscoveryTests(unittest.TestCase):
    def test_graph_and_fixture_catalogue(self):
        data = scan(ROOT / "benchmarks/fixtures/node")
        self.assertEqual(set(data["providers"]), {"vercel", "supabase", "ai-api"})
        self.assertEqual({item["rule"] for item in data["findings"]},
                         {"dynamic-page", "wildcard-select", "network-timer", "unbounded-loop",
                          "provider-call", "image-transform"})
        self.assertIn({"source": "file:app/catalog/page.tsx", "target": "file:queries.ts",
                       "relationship": "imports"}, data["graph"]["edges"])
        self.assertIn({"source": "entry:app/catalog/page.tsx", "target": "service:vercel",
                       "relationship": "possible-host"}, data["graph"]["edges"])
        self.assertIn({"source": "service:vercel", "target": "meter:vercel/origin_gb",
                       "relationship": "possible-meter"}, data["graph"]["edges"])

    def test_brief_keeps_ranked_coverage_and_marks_omissions(self):
        full = scan(ROOT / "benchmarks/fixtures/node")
        brief = brief_scan(full, 2)
        self.assertEqual(brief["scope"], full["scope"])
        self.assertEqual(brief["omitted"], len(full["findings"]) - 2)
        self.assertEqual([item["path"] for item in brief["findings"]],
                         [item["path"] for item in full["findings"][:2]])
        self.assertNotIn("graph", brief)
        with self.assertRaises(ValueError):
            brief_scan(full, 0)

    def test_javascript_loop_markers_and_callback_spacing(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "worker.js").write_text(
                "const forawait = (callback) => {};"
                "\nforawait(() => { db.query('once'); });"
                "\nitems.map(async(item) => db.query(item));\n"
            )
            data = scan(root)
        self.assertEqual([(item["rule"], item["line"]) for item in data["findings"]], [("loop-query", 3)])

    def test_javascript_iteration_limit_surfaces_as_truncation(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "worker.js").write_text("items.map(String);\n" * 257)
            data = scan(root)
        self.assertTrue(data["truncated"])
        self.assertEqual(data["findings"], [])

    def test_durable_gate_ignores_an_uninvoked_expression_callback(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "worker.ts").write_text(
                'import { DurableObject } from "cloudflare:workers";\n'
                'class Worker extends DurableObject {\n'
                '  async fetch() {\n'
                '    const deferred = async () =>\n'
                '      await this.ctx.blockConcurrencyWhile(async () => { await fetch("https://example.invalid"); });\n'
                '    return new Response(null);\n'
                '  }\n'
                '}\n',
                encoding="utf-8",
            )
            self.assertFalse(any(row["rule"] == "durable-object-external-gate" for row in scan(root)["findings"]))

    def test_null_package_manifest_does_not_interrupt_discovery(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "package.json").write_text("null", encoding="utf-8")
            (root / "worker.ts").write_text('setInterval(() => fetch("/status"), 1000);', encoding="utf-8")
            report = scan(root)
        self.assertEqual(report["skipped"], 1)
        self.assertEqual([row["rule"] for row in report["findings"]], ["network-timer"])

    def test_supabase_default_projection_requires_a_direct_factory_initializer(self):
        cases = {
            "direct": "const client = createClient('example', 'test');",
            "semicolon-insertion": "const client = createClient('example', 'test')",
            "fallback": "const client = createClient('example', 'test') || unrelated();",
            "chained": "const client = createClient('example', 'test')\n .unrelated();",
        }
        with TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "query.ts"
            for name, initializer in cases.items():
                with self.subTest(name=name):
                    path.write_text("import { createClient } from '@supabase/supabase-js';\n" + initializer +
                                    "\nclient.from('fixture').select();\n")
                    flags = [row for row in scan(root)["findings"] if row["rule"] == "wildcard-select"]
                    self.assertEqual(bool(flags), name in {"direct", "semicolon-insertion"})

    def test_scan_does_not_follow_symlinks_or_emit_literals(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            other = root / ".hidden"
            other.mkdir()
            (other / "external.js").write_text("setInterval(() => fetch('x'),1)")
            (root / "outside.js").symlink_to(other / "external.js")
            (root / ".env").write_text("DIFFERENT_SECRET")
            (root / "read.ts").write_text("setInterval(() => fetch('KNOWN_SECRET'),1000)")
            (root / ".vercel").mkdir()
            (root / ".vercel/project.json").write_text('{"token":"LINK_SECRET"}')
            data = scan(root)
        self.assertEqual(len(data["findings"]), 1)
        self.assertEqual(set(data["providers"]), {"vercel"})
        self.assertNotIn("SECRET", json.dumps(data))

    def test_diff_includes_worktree_and_untracked_and_scopes_subdirectory(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)

            def git(*args):
                subprocess.run(["git", *args], cwd=temp, check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            git("init")
            sub = root / "package"
            sub.mkdir()
            (sub / "keep.js").write_text("setInterval(() => fetch('x'),1)")
            (sub / "update.js").write_text("returnValue()")
            git("add", ".")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "init")
            (sub / "update.js").write_text("setInterval(() => fetch('x'),1)")
            (sub / "new.js").write_text("setInterval(() => fetch('x'),1)")
            (root / "outside.js").write_text("setInterval(() => fetch('x'),1)")
            data = scan(sub, "HEAD")
            focused = scan(sub, "HEAD", focus=True)
            self.assertEqual(focused["scope"], "changed-files")
            self.assertEqual(focused["files"], 2)
            self.assertEqual(focused["findings"], data["findings"])
            self.assertEqual(data["changed_paths"], ["new.js", "update.js"])
            self.assertEqual({row["path"] for row in data["findings"]}, {"new.js", "update.js"})


    def test_focus_skips_deleted_and_symlinked_paths(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises(ValueError):
                scan(root, focus=True)
            (root / "nested").symlink_to(root, target_is_directory=True)
            (root / "worker.py").write_text("while True:\n    client.query()\n")
            with patch("engine.discovery.changed_paths", return_value={
                    "deleted.py", "nested/worker.py", ".env.py", "../outside.py", "README.md"}):
                report = scan(root, "HEAD", focus=True)
            self.assertEqual(report["files"], 0)
            self.assertEqual(report["findings"], [])

    def test_focused_cron_scan_keeps_incomplete_route_attribution_unknown(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            route = root / "app/api/refresh/route.ts"
            route.parent.mkdir(parents=True)
            route.write_text("export function GET() {}")
            config = root / "vercel.json"
            config.write_text('{"crons":[{"path":"/api/refresh","schedule":"0 * * * *"}]}')
            with patch("engine.discovery.changed_paths", return_value={"app/api/refresh/route.ts", "vercel.json"}):
                focused = scan(root, "HEAD", focus=True)
            full = scan(root)
        self.assertEqual(focused["cron_jobs"][0]["unresolved"], 1)
        self.assertEqual(full["cron_jobs"][0]["linked"], 1)

    def test_private_schedule_adds_a_separate_entrypoint_trace(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            function = root / "api/work.ts"
            function.parent.mkdir()
            function.write_text("import postgres from 'postgres';")
            (root / "vercel.json").write_text(json.dumps({
                "schedules": {"nightly": {"schedule": "0 0 * * *", "function": "api/work"}},
                "functions": {"api/work.ts": {"experimentalTriggers": [{"type": "schedule/v1beta"}]}},
            }))
            report = trace(scan(root), "api/work.ts")
        self.assertEqual(report["vercel_scheduled_by"], ["vercel.json"])
        self.assertNotIn("scheduled_by", report)
        self.assertEqual(set(report["services"]), {"postgres", "vercel"})

if __name__ == "__main__":
    unittest.main()
