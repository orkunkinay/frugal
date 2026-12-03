"""Use the same locked, optional local runtime for provider experiments."""

import json
import os
from pathlib import Path
import subprocess

LOCK = "benchmarks/d1_local/package-lock.json"


def run_lab(root, runner, version):
    location = os.environ.get("FRUGAL_D1_NODE_ROOT")
    if not location:
        raise ValueError("FRUGAL_D1_NODE_ROOT must point to the installed locked Miniflare dependencies")
    installed = Path(location).resolve()
    if (installed / "package-lock.json").read_bytes() != (root / LOCK).read_bytes():
        raise ValueError("install the locked Miniflare benchmark dependencies")
    package = json.loads((installed / "node_modules/miniflare/package.json").read_text())
    if package["version"] != version:
        raise ValueError("Miniflare version differs from the frozen protocol")
    settings = dict(os.environ, FRUGAL_D1_NODE_ROOT=str(installed))
    output = subprocess.check_output(["node", str(root / runner)], env=settings, timeout=30)
    return json.loads(output)
