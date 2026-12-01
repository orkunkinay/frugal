#!/usr/bin/env python3
"""Opt-in test using a throwaway PostgreSQL cluster listening only on a private Unix socket."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json
from runtime.governor import Governor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", action="store_true", help="reserve groups of five jobs")
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--settle-batch", action="store_true", help="settle concurrent groups and test atomic rollback")
    checks.add_argument("--in-flight", action="store_true", help="apply a concurrency limit below the budget cap")
    args = parser.parse_args()
    for executable in ("initdb", "pg_ctl"):
        if not shutil.which(executable):
            raise SystemExit("initdb and pg_ctl must be on PATH")
    # The Unix domain path has a short limit on macOS.
    with TemporaryDirectory(prefix="frugal-pg-", dir="/tmp") as path:
        root = Path(path)
        data = root / "db"
        subprocess.run(["initdb", "-D", str(data), "--no-locale", "--encoding=UTF8", "-A", "trust", "-U", "frugal"],
                       check=True, stdout=subprocess.DEVNULL, timeout=60)
        with (data / "postgresql.conf").open("a") as conf:
            conf.write(f"\nlisten_addresses = ''\nunix_socket_directories = '{root}'\n")
        ctl = ["pg_ctl", "-D", str(data), "-w"]
        subprocess.run(ctl + ["-l", str(root / "server.log"), "start"], check=True,
                       timeout=30, stdout=subprocess.DEVNULL)
        try:
            def connect():
                return psycopg.connect(host=path, dbname="postgres", user="frugal", connect_timeout=3)

            config = dict(version=1, start=100, end=200, budget={"units": 100},
                          reserve={"units": 0}, burst={"units": 100}, operations={"job": {
                              "run": {"priority": "optional", "cost": {"units": 10}}
                          }})
            if args.in_flight:
                config["operations"]["job"]["run"]["max_in_flight"] = 7
            services = [Governor(config=config, connect=connect, clock=lambda: 100) for _ in range(3)]
            with ThreadPoolExecutor(max_workers=12) as pool:
                if args.batch:
                    def apply_group(start):
                        worker = services[start // 5 % len(services)]
                        return worker.admit_batch([("job", str(i)) for i in range(start, start + 5)])

                    results = [decision for group in pool.map(apply_group, range(0, 50, 5)) for decision in group]
                else:
                    results = list(pool.map(lambda i: services[i % 3].admit("job", str(i)), range(50)))
            admitted = [i for i, result in enumerate(results) if result.status == "admitted"]
            assert len(admitted) == (7 if args.in_flight else 10)
            assert services[1].admit("job", str(admitted[0])).status == "duplicate"
            assert services[2].admit("job", "after").status == "deferred"
            result = dict(backend="postgresql", attempts=50, admitted_before_settlement=len(admitted),
                          max_configured_units=100, overshoot_units=0, service_instances=3)
            if args.in_flight:
                result["in_flight_limit"] = 7
            if args.settle_batch:
                receipts = [results[index].receipt for index in admitted]
                result["settlement"] = check_settlements(services, receipts, connect)
            else:
                services[2].settle(results[admitted[0]].receipt, {"units": 0})
                assert services[1].admit("job", "after").status == "admitted"
            if args.batch:
                result["batch_size"] = 5
            print(as_json(result))
        finally:
            subprocess.run(ctl + ["-m", "fast", "stop"], check=True, timeout=30, stdout=subprocess.DEVNULL)


def check_settlements(workers, receipts, connect):
    def settle(start):
        workers[start // 3].settle_batch([(receipt, {"units": 0}) for receipt in
                                          [*receipts[start:start + 3], receipts[0]]])

    def state():
        with connect() as sql:
            total, frozen = sql.execute("SELECT total, frozen FROM frugal_cycles").fetchone()
            settled, = sql.execute("SELECT count(*) FROM frugal_admissions WHERE actual IS NOT NULL").fetchone()
        return settled, json.loads(total)["units"], bool(frozen)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(settle, (0, 3)))
    assert state() == (6, 40, False)
    try:
        workers[2].settle_batch([(receipts[6], {"units": 0}), (receipts[0], {"units": 1})])
    except ValueError as error:
        assert str(error) == "receipt already settled with different actual usage"
    else:
        raise AssertionError("conflicting usage did not abort the group")
    assert state() == (6, 40, False)
    workers[2].settle_batch([(receipts[6], {"units": 11}), (receipts[7], {"units": 0})])
    assert state() == (8, 31, True)
    assert workers[1].admit("job", "after").status == "frozen"
    return dict(concurrent_receipts=6, units_after_concurrent=40, rollback_preserved=True,
                final_receipts=8, final_units=31, overrun_freeze=True)


if __name__ == "__main__":
    main()
