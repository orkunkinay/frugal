"""Check conservative discovery of explicitly enabled background query polling."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import discovery
from engine.data import as_json

SUITE = "tanstack-background-polling-signal"
PROTOCOL = "rsi/tanstack-background-detection-protocol-v1.json"
HARNESS = "benchmarks/rsi_tanstack_background_detection.py"
IMPORT = 'import { useQuery } from "@tanstack/react-query";\n'
CONFIG = '{queryKey: ["PRIVATE_QUERY_FIXTURE"], refetchInterval: 3000, refetchIntervalInBackground: true}'


def source(name):
    cases = {
        "direct": IMPORT + f"function Component() {{ return useQuery({CONFIG}); }}",
        "aliased": 'import { useQuery as read } from "@tanstack/react-query";\n'
                   'const response = read({ queryFn: () => fetch("/PRIVATE_QUERY_FIXTURE"), '
                   '"refetchInterval": 5 * 1000, \'refetchIntervalInBackground\': /* reviewed */ true, enabled:true });',
        "two-sites": IMPORT + f"useQuery({CONFIG});\nuseQuery({CONFIG});",
        "foreground-default": IMPORT + "useQuery({refetchInterval: 1000});",
        "foreground-explicit": IMPORT + "useQuery({refetchInterval: 1000, refetchIntervalInBackground: false});",
        "no-interval": IMPORT + "useQuery({refetchIntervalInBackground: true});",
        "disabled": IMPORT + f"useQuery({CONFIG[:-1]}, enabled: false}});",
        "unknown-enabled": IMPORT + f"useQuery({CONFIG[:-1]}, enabled: canRead}});",
        "dynamic": IMPORT + "useQuery({refetchInterval: () => 1000, refetchIntervalInBackground: true});",
        "zero": IMPORT + "useQuery({refetchInterval: 0, refetchIntervalInBackground: true});",
        "timer-overflow": IMPORT + "useQuery({refetchInterval: 3000000 * 1000, refetchIntervalInBackground: true});",
        "spread": IMPORT + f"useQuery({CONFIG[:-1]}, ...otherOptions}});",
        "computed": IMPORT + f'useQuery({CONFIG[:-1]}, ["refetchIntervalInBackground"]: false}});',
        "duplicate": IMPORT + f"useQuery({CONFIG[:-1]}, refetchIntervalInBackground: false}});",
        "nested-only": IMPORT + f"useQuery({{meta: {CONFIG}, refetchInterval: 1000}});",
        "comment-only": IMPORT + f"// useQuery({CONFIG})\nconst message = 'PRIVATE_QUERY_FIXTURE';",
        "string-only": IMPORT + f"const example = {chr(96)}useQuery({CONFIG}){chr(96)};",
        "wrong-package": IMPORT.replace("@tanstack/react-query", "./other") + f"useQuery({CONFIG});",
        "different-hook": IMPORT.replace("useQuery", "useSuspenseQuery") + f"useSuspenseQuery({CONFIG});",
        "shadow-argument": IMPORT + f"function local(useQuery) {{ return useQuery({CONFIG}); }}",
        "shadow-after-limit": IMPORT + f"useQuery({CONFIG});\n" * 257 + "function nested(useQuery) {}",
        "qualified": IMPORT + f"helpers.useQuery({CONFIG});",
        "called-factory": IMPORT + f"useQuery(configure({CONFIG}));",
        "manual-poll": 'setInterval(() => fetch("/PRIVATE_QUERY_FIXTURE"), 1000);',
        "bounded-nesting": IMPORT + 'useQuery({ queryKey: ["PRIVATE_QUERY_FIXTURE"],'
                           ' queryFn: async () => ({result: await fetch("/PRIVATE_QUERY_FIXTURE"), other: true}),'
                           'refetchInterval: 4000, refetchIntervalInBackground: true, });',
    }
    return cases[name]


def measure(contract):
    rows = {}
    with TemporaryDirectory() as folder:
        parent = Path(folder).resolve()
        for name in contract["scenarios"]:
            root = parent / name
            root.mkdir()
            path = root / "component.ts"
            path.write_text(source(name), encoding="utf-8")
            with patch.object(discovery, "read_source", wraps=discovery.read_source) as read:
                result, brief = discovery.scan(root), discovery.scan(root, brief=3)
                reads = read.call_count
            findings = result["findings"]
            rows[name] = dict(lines=[item["line"] for item in findings if item["rule"] == "background-query-polling"],
                              rest=[item["rule"] for item in findings if item["rule"] != "background-query-polling"],
                              brief_lines=[item["line"] for item in brief["findings"] if item["rule"] == "background-query-polling"],
                              reads=reads, private="PRIVATE_QUERY_FIXTURE" in as_json([result, brief]))
    return rows


def compare(rows, baseline, contract):
    for name, row in rows.items():
        prior = baseline[name]
        if (prior["lines"] or row["lines"] != contract["expected"].get(name, [])
                or row["brief_lines"] != row["lines"] or row["reads"] != prior["reads"] or row["reads"] != 2 or row["private"] or row["rest"] != prior["rest"]):
            return False
    return rows["manual-poll"]["rest"] == ["network-timer"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
