"""Check bounded discovery of direct Next.js image imports."""

import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import discovery
from engine.data import as_json

SUITE = "next-image-import-evidence"
PROTOCOL = "rsi/next-image-import-protocol-v1.json"
HARNESS = "benchmarks/rsi_next_image_imports.py"
FIELD = "next_image_imports"

CODE = {
    "default": 'import SecretPortrait from "next/image";\nexport default () => <SecretPortrait src="secret-source" />;',
    "named": "import { type ImageProps, getImageProps as secretProps }\n  from 'next/image';",
    "mixed": "import Portrait, { type ImageProps } from 'next/image';",
    "style": "const layout = 'something';\nimport {\n  getImageProps,\n} from 'next/image';",
    "non-runtime": "import type Image from 'next/image';\nimport { type getImageProps } from 'next/image';",
    "irrelevant": "import { ImageProps } from 'next/image';\nimport Photo from 'next/image-loader';",
    "lookalikes": '''// import Image from 'next/image';
/* import Image from 'next/image'; */
const sample = "import Image from 'next/image'";
const template = `import Image from 'next/image';`;
const text = "next/image";
export { getImageProps } from 'next/image';''',
    "unsupported": "const Photo = require('next/image');\nconst dyn = import('next/image');",
    "unoptimized": "import Image from 'next/image';\nexport default () => <Image unoptimized src=\"secret-source\" />;",
}


def case(name):
    source = CODE.get(name, CODE["default"])
    with TemporaryDirectory(prefix="frugal-next-images-") as folder:
        root = Path(folder).resolve()
        if name == "cap":
            for index in range(67):
                (root / f"src{index:03d}.tsx").write_text(source)
        else:
            (root / "entry.tsx").write_text(source)
        (root / "package.json").write_text('{"dependencies":{"next":"16.0.0"}}')
        if name == "focused":
            (root / "unchanged.tsx").write_text(source)
        base = "baseline" if name == "focused" else None
        reader = discovery.read_source
        with patch.object(discovery, "read_source", wraps=reader) as observed, patch.object(
            discovery, "changed_paths", return_value={"entry.tsx"}
        ):
            full = discovery.scan(root, base, focus=bool(base))
            reads = [args[0].name for args, _ in observed.call_args_list]
            observed.reset_mock()
            brief = discovery.scan(root, base, focus=bool(base), brief=3)
            brief_reads = [args[0].name for args, _ in observed.call_args_list]
        private = all(value not in as_json(full) for value in ("SecretPortrait", "secretProps", "secret-source"))
        result = full.pop(FIELD, None)
        omitted = full.pop(FIELD + "_omitted", 0)
        fingerprint = hashlib.sha256(as_json([full, brief]).encode()).hexdigest()
    return dict(imports=result, omitted=omitted, reads=reads, brief_reads=brief_reads, private=private,
                unchanged=fingerprint)


def measure(contract):
    return {name: case(name) for name in (*contract["expected"], "cap")}


def compare(rows, baseline, contract):
    for name, lines in contract["expected"].items():
        expected = [dict(path="entry.tsx", line=line) for line in lines] or None
        if rows[name]["imports"] != expected or rows[name]["omitted"] != 0:
            return False
    capped = rows["cap"]
    return (capped["imports"] == [dict(path=f"src{index:03d}.tsx", line=1) for index in range(64)]
            and capped["omitted"] == 3 and all(
                dict(row, imports=None, omitted=0) == baseline[name] and row["private"]
                for name, row in rows.items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
