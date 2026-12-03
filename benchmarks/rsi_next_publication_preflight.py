"""Measure an early publication gate and exact snapshot handoff in a local Next.js export."""

from hashlib import sha256
import json
from os import environ
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json
from engine.route_publication import review_route_publication

SUITE = "next-publication-preflight"
PROTOCOL = "rsi/next-publication-preflight-protocol-v1.json"
HARNESS = "benchmarks/rsi_next_publication_preflight.py"
DIR = "benchmarks/next_build_local"
LOCK = f"{DIR}/package-lock.json"
INPUTS = (LOCK, f"{DIR}/package.json")
ROOT_LAYOUT = 'export default function Root({ children }) {return <html lang="en"><body>{children}</body></html>;}'
PAGE = """
import snapshot from "../../../snapshot.json";
export const dynamicParams = false;
export function generateStaticParams() {
  const paths = %s;
  return paths.map((path) => ({ slug: path.split("/").pop() }));
}
export default async function Page({ params }) {
  const {slug} = await params;
  return <main data-catalog-entry={slug}><h1>{slug}</h1></main>;
}
"""


def gate(reference, actual):
    return review_route_publication(dict(version=1, scope="local-static-build", reference=reference,
                                         publication=actual))


def payload(reference, keys):
    return as_json(dict(coverage="complete", generation=reference["generation"], route_keys=keys),
                   compact=True).encode("utf-8")


def export(project, dependency_root, contents, drop):
    page = project / "app/catalog/[slug]/page.js"
    page.parent.mkdir(parents=True)
    (project / "node_modules").symlink_to(dependency_root / "node_modules", target_is_directory=True)
    shutil.copyfile(dependency_root / "package.json", project / "package.json")
    (project / "app/layout.js").write_text(ROOT_LAYOUT)
    (project / "next.config.mjs").write_text("export default {output: 'export', experimental: {cpus: 2}};")
    page.write_text(PAGE % ("snapshot.route_keys.slice(0, -1)" if drop else "snapshot.route_keys"))
    stage = project / "snapshot.json"
    stage.write_bytes(contents)
    next_cli = dependency_root / "node_modules/next/dist/bin/next"
    env = dict(environ, NEXT_TELEMETRY_DISABLED="1")
    result = subprocess.run(["node", next_cli, "build", "--webpack"], cwd=project, env=env,
                            capture_output=True, text=True, timeout=45)
    if result.returncode != 0:
        raise ValueError("locked local static export failed: " + result.stderr[-800:])
    manifest = json.loads((project / ".next/prerender-manifest.json").read_text())
    paths = sorted(path for path in manifest["routes"] if path.startswith("/catalog/"))
    matched_html = True
    for path in paths:
        slug = path.rsplit("/", 1)[1]
        body = (project / "out" / (path[1:] + ".html")).read_text()
        matched_html &= f'data-catalog-entry="{slug}"' in body
    return paths, matched_html, stage.read_bytes() == contents


def exercise(root, dependencies, reference, settings, early):
    root.mkdir()
    before = payload(reference, settings["initial"])
    authority = root / "upstream.json"
    authority.write_bytes(before)
    selected = authority.read_bytes()
    review = gate(reference, json.loads(selected))["status"] if early else None
    if early and review != "pass":
        return dict(verdict=review, check_before_build=review, compiler_runs=0, exported=None,
                    html=None, staged_same_bytes=None, upstream_replaced=False, verified_digest=None,
                    source_matches_compiled=None, after_build=None)
    if "replacement" in settings:
        authority.write_bytes(payload(reference, settings["replacement"]))
    current = authority.read_bytes()
    if not early:
        selected = current
    compiled = json.loads(selected)
    routes, html, kept_bytes = export(root / "app-build", dependencies, selected, settings.get("renderer_drops", False))
    observed = dict(compiled, route_keys=routes)
    verdict = gate(reference, observed)["status"]
    return dict(verdict=verdict, check_before_build=review, compiler_runs=1, exported=len(routes),
                html=html, staged_same_bytes=kept_bytes, upstream_replaced=current != before,
                verified_digest=sha256(selected).hexdigest(), source_matches_compiled=current == selected,
                after_build=verdict)


def measure(contract):
    location = environ.get("FRUGAL_NEXT_BUILD_ROOT")
    if not location:
        raise ValueError("FRUGAL_NEXT_BUILD_ROOT must point to the locked Next.js fixture installation")
    installed = Path(location).resolve()
    if (installed / "package-lock.json").read_bytes() != (ROOT / LOCK).read_bytes():
        raise ValueError("install the matching locked Next.js fixture dependencies")
    version = json.loads((installed / "node_modules/next/package.json").read_text())["version"]
    if version != contract["next"]:
        raise ValueError("Next.js fixture version differs from the frozen protocol")
    early = "--baseline-only" not in sys.argv
    with TemporaryDirectory() as directory:
        root = Path(directory)
        return {name: exercise(root / name, installed, contract["reference"], settings, early)
                for name, settings in contract["cases"].items()}


def compare(rows, baseline, contract):
    fields = ("verdict", "compiler_runs", "exported", "check_before_build", "after_build",
              "upstream_replaced", "source_matches_compiled")
    for name, expected in contract["expected"].items():
        for arm, row in enumerate((baseline[name], rows[name])):
            if [row[key] for key in fields] != expected[arm]:
                return False
            if row["compiler_runs"] and not (row["html"] and row["staged_same_bytes"]):
                return False
    return (rows["complete"]["verified_digest"] == baseline["complete"]["verified_digest"]
            == rows["changed-upstream"]["verified_digest"]
            and baseline["changed-upstream"]["verified_digest"] == baseline["truncated"]["verified_digest"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
