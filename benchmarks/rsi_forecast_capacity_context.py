"""Measure the text cost of separate forecast and peak capacity references."""

from importlib.metadata import version
from pathlib import Path
import re
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_model_reference_paths import destination_exists
from benchmarks.rsi_provider_reference_paths import digest, sections, slug

SUITE = "forecast-and-peak-reference-context"
PROTOCOL = "rsi/forecast-capacity-context-protocol-v1.json"
HARNESS = "benchmarks/rsi_forecast_capacity_context.py"
INPUTS = ("benchmarks/rsi_model_reference_paths.py", "benchmarks/rsi_provider_reference_paths.py")
LINKS = re.compile(r"\]\(([^)]+)\)")
ROUTING = ("   Use [forecasts](references/forecasting.md) for dated counters and "
           "[peak capacity](references/peak-capacity.md) for overlapping work.\n")


def measure(contract):
    import tiktoken

    if version("tiktoken") != contract["tokenizer_version"]:
        raise ValueError("install the pinned tokenizer for the optional replay")
    core = ROOT / "references/model.md"
    skill = ROOT / "SKILL.md"
    model, skill_text = (path.read_text(encoding="utf-8") for path in (core, skill))
    guide_paths = [core.parent / key for key in dict.fromkeys(contract["moves"].values())]
    guides = {key.name: key.read_text(encoding="utf-8") for key in guide_paths if key.is_file()}
    guide_sections = {key: sections(value) for key, value in guides.items()}
    headings, stubs = {}, {}
    for heading, body in sections(model).items():
        guide = contract["moves"].get(heading)
        if guide not in guide_sections:
            headings[heading] = digest(body)
            continue
        headings[heading] = digest(guide_sections[guide][heading])
        stubs[heading] = LINKS.findall(body) == [guide + "#" + slug(heading)]
    links = {core: model, skill: skill_text, **{core.parent / name: text for name,text in guides.items()}}
    result = dict(content=dict(headings=headings, stubs=stubs,
                               links=all(destination_exists(path, target) for path, value in links.items()
                                         for target in LINKS.findall(value)),
                               direct=all(f"(references/{name})" in skill_text for name in guides),
                               skill_without_routing=digest(skill_text.removesuffix("\n") + "\n"
                                                            if not guides else skill_text.replace(ROUTING, ""))),
                  tokens={})
    for encoding in contract["encodings"]:
        with patch("tiktoken.load.read_file", side_effect=ValueError("cache the pinned vocabulary first")):
            tokenizer = tiktoken.get_encoding(encoding)
        initial = len(tokenizer.encode_ordinary(skill_text))
        result["tokens"][encoding] = dict(skill=initial, core=initial + len(tokenizer.encode_ordinary(model)),
                                         **{key: initial + len(tokenizer.encode_ordinary(
                                               guides.get(key + ".md", model)))
                                            for key in ("forecasting", "peak-capacity")})
    return result


def compare(rows, baseline, contract):
    current, previous = rows["content"], baseline["content"]
    if (current["headings"] != previous["headings"] or current["skill_without_routing"] != previous["skill_without_routing"]
            or current["stubs"] != dict.fromkeys(contract["moves"], True) or previous["stubs"]
            or not current["direct"] or not current["links"]):
        return False
    for encoding, new in rows["tokens"].items():
        old = baseline["tokens"][encoding]
        if new["skill"] - old["skill"] > contract["max_added_skill_tokens"]:
            return False
        if any(new[path]*100 > old[path]*limit for path,limit in contract["max_percent"].items()):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
