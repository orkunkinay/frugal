"""Measure provider reference paths and verify every existing topic remains reachable."""

import hashlib
from importlib.metadata import version
from pathlib import Path
import re
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "provider-reference-progressive-paths"
PROTOCOL = "rsi/provider-reference-path-protocol-v1.json"
HARNESS = "benchmarks/rsi_provider_reference_paths.py"
HEADINGS = re.compile(r"^(#{1,3}) (.+)$", re.MULTILINE)
INDEX_LINK = re.compile(r"^\[([^\]]+)\]\(([a-z0-9-]+\.md)#([a-z0-9-]+)\)$")


def slug(heading):
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


def sections(text):
    positions = list(HEADINGS.finditer(text))
    return {match[2]: text[match.end():positions[index + 1].start() if index + 1 < len(positions) else len(text)].strip()
            for index, match in enumerate(positions)}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def measure(contract):
    import tiktoken

    if version("tiktoken") != contract["tokenizer_version"]:
        raise ValueError("install the pinned tokenizer for the optional replay")
    with patch("tiktoken.load.read_file", side_effect=ValueError("cache the pinned vocabulary first")):
        tokenizer = tiktoken.get_encoding(contract["encoding"])
    count = lambda text: len(tokenizer.encode_ordinary(text))
    base = ROOT / "references"
    index = (base / "providers.md").read_text(encoding="utf-8")
    index_tokens = count(index)
    lookups = {}
    loaded = {}
    overview = "Providers and evidence collection"
    for heading, body in sections(index).items():
        match = INDEX_LINK.fullmatch(heading)
        if heading == overview:
            lookups["overview"] = dict(digest=digest(body), tokens=index_tokens, external=None, body_retained=True)
        elif match:
            title, filename, anchor = match.groups()
            path = base / filename
            if path not in loaded:
                leaf = path.read_text(encoding="utf-8")
                loaded[path] = (sections(leaf), count(leaf))
            leaf_sections, tokens = loaded[path]
            lookups[slug(title)] = dict(digest=digest(leaf_sections[title]), tokens=index_tokens + tokens, external=filename,
                                       body_retained=not body and anchor == slug(title))
        else:
            lookups[slug(heading)] = dict(digest=digest(body), tokens=index_tokens, external=None, body_retained=True)
    return {name: lookups[name] for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (rows["overview"]["digest"] == baseline["overview"]["digest"]
            and all(row["digest"] == baseline[name]["digest"] and baseline[name]["external"] is None
                    and row["body_retained"] and row["tokens"] * 100 <= baseline[name]["tokens"] * contract["max_percent"]
                    and (name == "overview" or row["external"] == contract["paths"][name])
                    for name, row in rows.items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
