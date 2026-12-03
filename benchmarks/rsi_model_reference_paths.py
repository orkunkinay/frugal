"""Check stable model topics and measure the cost of loading a narrower guide."""

from importlib.metadata import version
from pathlib import Path
import re
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_provider_reference_paths import digest, sections, slug

SUITE = "model-reference-progressive-paths"
PROTOCOL = "rsi/model-reference-path-protocol-v1.json"
HARNESS = "benchmarks/rsi_model_reference_paths.py"
INPUTS = ("benchmarks/rsi_provider_reference_paths.py",)
REPLAY = "Test whether overlapping requests can share work"
FRONTIER = "Compare uncertain alternatives"
LINKS = re.compile(r"\]\(([^)]+)\)")


def destination_exists(source, target):
    if target.startswith(("https://", "http://")):
        return True
    filename, _, anchor = target.partition("#")
    path = source.parent / filename if filename else source
    if not path.exists():
        return False
    if not anchor or path.suffix != ".md":
        return True
    return any(slug(heading) == anchor for heading in sections(path.read_text(encoding="utf-8")))


def measure(contract):
    import tiktoken

    if version("tiktoken") != contract["tokenizer_version"]:
        raise ValueError("install the pinned tokenizer for the optional replay")
    with patch("tiktoken.load.read_file", side_effect=ValueError("cache the pinned vocabulary first")):
        tokenizer = tiktoken.get_encoding(contract["encoding"])

    def count(text):
        return len(tokenizer.encode_ordinary(text))

    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    model_path = ROOT / "references/model.md"
    model = model_path.read_text(encoding="utf-8")
    model_topics = sections(model)
    moved = {}
    guides = {}
    for filename in set(contract["moves"].values()):
        path = model_path.parent / filename
        if path.is_file():
            contents = path.read_text(encoding="utf-8")
            guides[filename] = contents
            moved[filename] = sections(contents)
    topics, valid_stubs = {}, True
    for heading, text in model_topics.items():
        leaf = contract["moves"].get(heading)
        if leaf in moved:
            expected = f"{leaf}#{slug(heading)}"
            valid_stubs &= LINKS.findall(text) == [expected]
            body = moved[leaf][heading]
            if heading == REPLAY:
                body += "\n\n" + moved["compare-workloads.md"][FRONTIER]
            topics[heading] = digest(body)
        else:
            topics[heading] = digest(text)
    linked = all(f"(references/{filename})" in skill for filename in guides)
    local_links = all(destination_exists(model_path.parent / source, target)
                      for source, body in {"model.md": model, **guides}.items() for target in LINKS.findall(body))
    initial = count(skill)
    return {
        "content": dict(topics=topics, stubs=valid_stubs, local_links=local_links, directs=linked),
        "skill": dict(tokens=initial, guides=sorted(guides)),
        "core": initial + count(model),
        "comparison": initial + count(guides.get("compare-workloads.md", model)),
        "replays": initial + count(guides.get("delivery-replays.md", model)),
        "legacy-comparison": initial + count(model) + (count(guides["compare-workloads.md"])
                                                       if "compare-workloads.md" in guides else 0),
    }


def compare(rows, baseline, contract):
    return (rows["content"]["topics"] == baseline["content"]["topics"]
            and all(rows["content"][key] for key in ("stubs", "local_links", "directs"))
            and baseline["skill"]["guides"] == [] and rows["skill"]["guides"] == contract["guides"]
            and rows["skill"]["tokens"] <= baseline["skill"]["tokens"] + contract["max_added_skill_tokens"]
            and all(rows[name] * 100 <= baseline[name] * maximum for name, maximum in contract["max_percent"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
