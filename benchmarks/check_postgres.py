#!/usr/bin/env python3
"""Opt-in test using a throwaway PostgreSQL cluster listening only on a private Unix socket."""

from concurrent.futures import ThreadPoolExecutor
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
            services = [Governor(config=config, connect=connect, clock=lambda: 100) for _ in range(3)]
            with ThreadPoolExecutor(max_workers=12) as pool:
                results = list(pool.map(lambda i: services[i % 3].admit("job", str(i)), range(50)))
            admitted = [i for i, result in enumerate(results) if result.status == "admitted"]
            assert len(admitted) == 10
            assert services[1].admit("job", str(admitted[0])).status == "duplicate"
            assert services[2].admit("job", "after").status == "deferred"
            services[2].settle(results[admitted[0]].receipt, {"units": 0})
            assert services[1].admit("job", "after").status == "admitted"
            print(as_json(dict(backend="postgresql", attempts=50, admitted_before_settlement=10,
                               max_configured_units=100, overshoot_units=0, service_instances=3)))
        finally:
            subprocess.run(ctl + ["-m", "fast", "stop"], check=True, timeout=30, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
