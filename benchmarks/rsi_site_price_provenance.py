"""Check relevant website price fixture drift at the profile boundary."""

from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "site-relevant-price-provenance"
PROTOCOL = "rsi/site-price-provenance-protocol-v1.json"
HARNESS = "benchmarks/rsi_site_price_provenance.py"
PROFILE = "cloudflare-workers-paid"
SCRIPT = "assets/frugal/site.js"


def test_module():
    specification = importlib.util.spec_from_file_location("site_price_test", ROOT / "tests/test_website.py")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def sample(name, module, folder):
    catalog = json.loads((ROOT / "pricing/catalog.json").read_text(encoding="utf-8"))
    script = (ROOT / SCRIPT).read_text(encoding="utf-8")
    page = (ROOT / "index.html").read_text(encoding="utf-8")
    worker = catalog["profiles"][PROFILE]
    if name in {"global-revision", "new-profile", "other-worker-meter"}:
        catalog["revision"] = "2199-12-31.1"
    if name == "new-profile":
        catalog["profiles"]["unused-product"] = dict(currency="USD", fixed=0, meters={})
    elif name == "other-worker-meter":
        worker["meters"]["d1_rows_read"]["tiers"][0]["price"] = ".0123"
    elif name == "rate":
        worker["meters"]["requests"]["tiers"][0]["price"] = "0.31"
    elif name == "denominator":
        worker["meters"]["cpu_ms"]["tiers"][0]["per"] = 2000000
    elif name == "fine-rate":
        worker["meters"]["requests"]["tiers"][0]["price"] = "0.300000000000000000000000000001"
    elif name == "included":
        worker["meters"]["requests"]["included"] -= 1
    elif name == "fixed":
        worker["fixed"] = 6
    elif name == "retrieval":
        worker["retrieved"] = "2026-12-01"
    elif name == "public-date":
        page = page.replace("30 November 2026", "29 November 2026").replace('datetime="2026-11-30"',
                                                                             'datetime="2026-11-29"')
    (folder / "pricing/catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    (folder / SCRIPT).write_text(script, encoding="utf-8")
    with patch.object(module, "ROOT", folder):
        test = module.WebsiteTests("test_pricing_example_matches_the_catalog_snapshot")
        test.html = page
        try:
            test.test_pricing_example_matches_the_catalog_snapshot()
        except AssertionError:
            accepted = False
        else:
            accepted = True
    # Audit that the mutation changes no simulator calculation or network resource.
    functions = re.sub(r"(?m)^// Workers Paid snapshot[^\n]*\n", "", script)
    return dict(accepted=accepted, runnable=sha256(functions.encode()).hexdigest())


def measure(contract):
    module = test_module()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "pricing").mkdir()
        (root / SCRIPT).parent.mkdir(parents=True)
        return {name: sample(name, module, root) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (all(rows[name]["accepted"] is expected and baseline[name]["accepted"] is contract["baseline"][name]
                and rows[name]["runnable"] == baseline[name]["runnable"]
                for name, expected in contract["expected"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
