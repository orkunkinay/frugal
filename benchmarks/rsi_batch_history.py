"""Check admission idempotency round trips on SQLite and local PostgreSQL."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_supabase_exact_count import disposable_postgres
from runtime.governor import Governor

SUITE = "batched-admission-history-lookup"
PROTOCOL = "rsi/batch-history-protocol-v1.json"
HARNESS = "benchmarks/rsi_batch_history.py"
INPUTS = ("benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py")


class ObservedGovernor(Governor):
    def __init__(self, **settings):
        self.stats = Counter()
        super().__init__(**settings)

    @contextmanager
    def transaction(self):
        with super().transaction() as execute:
            self.stats["transactions"] += 1

            def recorded(statement, params=()):
                if statement.startswith("SELECT ") and "FROM frugal_admissions WHERE key " in statement:
                    self.stats["lookups"] += 1
                    self.stats["max_parameters"] = max(self.stats["max_parameters"], len(params))
                if statement.startswith("INSERT INTO frugal_admissions"):
                    self.stats["writes"] += 1
                if statement.startswith("SELECT total, external, frozen"):
                    self.stats["reads"] += 1
                return execute(statement, params)

            yield recorded


@contextmanager
def stores(backend, directory):
    if backend == "sqlite":
        yield lambda name: dict(db=directory / f"{name}.sqlite")
        return
    import psycopg
    from psycopg import sql

    with disposable_postgres() as query:
        socket = query("SHOW unix_socket_directories;").strip()
        port = int(query("SHOW port;"))
        settings = dict(host=socket, port=port, dbname="postgres", user="frugal", connect_timeout=3)

        def set_up(name):
            schema = "trial_" + name.replace("-", "_")
            with psycopg.connect(**settings) as connection:
                connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            return dict(connect=lambda: psycopg.connect(**settings, options=f"-c search_path={schema}"))

        yield set_up


def exercise(name, stores_for_case):
    clock = [150]
    config = dict(version=1, start=100, end=200, budget={"units": 320}, reserve={"units": 0},
                  burst={"units": 320} if name != "retry-within" else {"units": 0},
                  operations={op: {"run": {"cost": {"units": 10}, "priority": "optional"}} for op in ("job", "other")})
    if name == "retry-within":
        times = iter([100, 150])
        now = lambda: next(times)
    else:
        now = lambda: clock[0]
    settings = dict(stores_for_case(name), config=config, clock=now)
    workers = [ObservedGovernor(**settings)]
    worker = workers[0]
    requests = [("job", str(i)) for i in range(32)]
    if name == "existing":
        worker.admit_batch(requests)
    elif name == "same-batch":
        requests = [("job", str(i // 2)) for i in range(10)]
    elif name == "conflict":
        requests = [("job", "new"), ("other", "new"), ("job", "untouched")]
    elif name == "stored-conflict":
        worker.admit("job", "old")
        requests = [("job", "new"), ("other", "old")]
    elif name == "outside":
        worker.admit("job", "old")
        clock[0] = 200
        requests = [("job", "old"), ("job", "late")]
    elif name == "retry-within":
        requests = [("job", "retry")] * 3
    elif name == "concurrent":
        workers += [ObservedGovernor(**settings) for _ in range(2)]
        requests = requests[:8]
    for service in workers:
        service.stats.clear()

    start = perf_counter_ns()
    error = None
    try:
        if name == "single":
            decisions = [worker.admit("job", "one"), worker.admit("job", "one")]
        elif name == "concurrent":
            with ThreadPoolExecutor(max_workers=4) as pool:
                batches = pool.map(lambda i: workers[i % 3].admit_batch(requests), range(4))
                decisions = [item for batch in batches for item in batch]
        else:
            decisions = worker.admit_batch(requests, retry_hint=name == "retry-within")
    except ValueError as problem:
        decisions, error = [], str(problem)
    elapsed = perf_counter_ns() - start
    stats = {key: sum(service.stats[key] for service in workers) for key in ("lookups", "transactions", "writes", "reads")}
    stats["max_parameters"] = max(service.stats["max_parameters"] for service in workers)
    with worker.transaction() as execute:
        total, external, frozen = worker.state(execute)
        count = execute("SELECT COUNT(*) FROM frugal_admissions").fetchone()[0]
    receipts = [item.receipt for item in decisions if item.receipt is not None]
    outcomes = Counter(item.status for item in decisions)
    valid = (len(receipts) == len(set(receipts)) == outcomes["admitted"]
             and all((item.action, bool(item.receipt)) == ("run", item.status == "admitted")
                     for item in decisions if item.status in {"admitted", "duplicate"}))
    order = None if name == "concurrent" else [[item.status, item.action, item.retry_at] for item in decisions]
    return dict(stats=stats, outcomes=dict(outcomes), order=order, error=error, elapsed_ns=elapsed,
                receipt_shape=valid, contents=[total, external, frozen, count])


def measure(contract):
    rows = {}
    with TemporaryDirectory() as directory:
        for backend in ("sqlite", "postgres"):
            with stores(backend, Path(directory)) as factory:
                for key in contract["cases"]:
                    rows[f"{backend}-{key}"] = exercise(key, factory)
    return rows


def compare(rows, baseline, contract):
    for key, row in rows.items():
        name = key.split("-", 1)[1]
        prior = baseline[key]
        rules = contract["cases"][name]
        if not (row["contents"] == prior["contents"] == [{"units": rules["total"]}, {"units": 0}, False, rules["stored"]]
                and row["outcomes"] == prior["outcomes"] == rules["outcomes"]
                and row["order"] == prior["order"] and row["error"] == prior["error"] == contract["errors"].get(name)
                and row["receipt_shape"] is True and prior["stats"]["lookups"] == rules["before"]
                and row["stats"]["lookups"] == rules["after"] and row["stats"]["max_parameters"] == rules["parameters"]
                and all(row["stats"][metric] == prior["stats"][metric] for metric in ("transactions", "writes", "reads"))):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
