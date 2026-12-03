"""Standalone budget governor with SQLite or an existing PostgreSQL store."""

from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
import hashlib
import json
import re
import secrets
import sqlite3
import time


CONFIG = None  # Replaced by the generator in application-specific modules.
MAX_UNITS = 10**15
MAX_BATCH = 32


@dataclass(frozen=True)
class Decision:
    status: str
    action: str | None = None
    receipt: str | None = None
    retry_at: int | None = None


def unsigned_int(value):
    if type(value) is not int or not 0 <= value <= MAX_UNITS:
        raise ValueError("governor values require bounded unsigned integers")
    return value


def vector(data, dimensions):
    if not isinstance(data, dict) or set(data) != set(dimensions):
        raise ValueError("operation must explicitly budget all dimensions")
    return {key: unsigned_int(data[key]) for key in dimensions}


def names(mapping):
    if not isinstance(mapping, dict) or any(not isinstance(key, str) or
            not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,63}", key) for key in mapping):
        raise ValueError("invalid governor keys")
    return mapping


def validate(config):
    keys = {"version", "start", "end", "budget", "reserve", "burst", "external", "operations"}
    if not isinstance(config, dict) or set(config) - keys:
        raise ValueError("unexpected governor configuration keys")
    if type(config.get("version")) is not int or config["version"] != 1:
        raise ValueError("expected governor config version 1")
    start, end = unsigned_int(config["start"]), unsigned_int(config["end"])
    if start >= end:
        raise ValueError("expected a valid exclusive-end Unix time window")
    budget = names(config["budget"])
    if not 1 <= len(budget) <= 16:
        raise ValueError("expected 1–16 budget dimensions")
    vector(budget, budget)
    reserve = vector(config["reserve"], budget)
    burst = vector(config["burst"], budget)
    external = vector(config.get("external", dict.fromkeys(budget, 0)), budget)
    if any(reserve[key] > budget[key] or burst[key] > budget[key] - reserve[key] or
           external[key] > budget[key] for key in budget):
        raise ValueError("reserve, burst, and known external usage must fit in the budget")
    operations = names(config["operations"])
    if not 1 <= len(operations) <= 64:
        raise ValueError("expected 1–64 operations")
    for choices in operations.values():
        names(choices)
        if not 1 <= len(choices) <= 8:
            raise ValueError("expected 1–8 ordered alternatives")
        for rule in choices.values():
            if not isinstance(rule, dict) or set(rule) - {"cost", "priority", "max_in_flight"}:
                raise ValueError("unexpected operation configuration keys")
            vector(rule["cost"], budget)
            if rule["priority"] not in {"optional", "essential"}:
                raise ValueError("invalid operation priority")
            if "max_in_flight" in rule and not 1 <= unsigned_int(rule["max_in_flight"]) <= 100000:
                raise ValueError("invalid in-flight limit")
    return config


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def compact(value):
    # The order of alternatives is an intentional part of the configuration.
    return json.dumps(value, separators=(",", ":"))


class Governor:
    def __init__(self, db=None, config=None, *, connect=None, clock=None, timeout=2.0, initialize=True):
        if (db is None) == (connect is None) or str(db) == ":memory:":
            raise ValueError("choose a persistent SQLite path or a PostgreSQL connection factory")
        config = CONFIG if config is None else config
        if config is None:
            raise ValueError("governor configuration is required")
        self.config = validate(json.loads(compact(config)))
        self.db = str(db)
        self.connect = connect
        self.clock = clock
        if isinstance(timeout, bool) or not 0 < timeout <= 30:
            raise ValueError("database timeout must be between zero and 30 seconds")
        self.timeout = timeout
        self.start = self.config["start"]
        self.end = self.config["end"]
        self.dims = self.config["budget"]
        zeros = dict.fromkeys(self.dims, 0)
        with self.transaction() as execute:
            if initialize:
                execute("""CREATE TABLE IF NOT EXISTS frugal_cycles (
                    start BIGINT PRIMARY KEY, cycle_end BIGINT NOT NULL, policy TEXT NOT NULL,
                    total TEXT NOT NULL, external TEXT NOT NULL, frozen INTEGER NOT NULL)""")
                execute("""CREATE TABLE IF NOT EXISTS frugal_admissions (
                    key TEXT PRIMARY KEY, cycle BIGINT NOT NULL, operation TEXT NOT NULL,
                    action TEXT NOT NULL, token TEXT NOT NULL UNIQUE, reserved TEXT NOT NULL, actual TEXT)""")
                execute("""CREATE INDEX IF NOT EXISTS frugal_in_flight
                    ON frugal_admissions(cycle, operation, action) WHERE actual IS NULL""")
            policy = digest(compact(self.config))
            row = execute("SELECT policy FROM frugal_cycles WHERE start = ?", (self.start,)).fetchone()
            if row and row[0] != policy:
                raise ValueError("cycle configuration differs from the stored policy")
            if not row:
                if execute("SELECT 1 FROM frugal_cycles WHERE start < ? AND cycle_end > ?",
                               (self.end, self.start)).fetchone():
                    raise ValueError("billing cycles may not overlap")
                execute("INSERT INTO frugal_cycles VALUES (?, ?, ?, ?, ?, 0)",
                            (self.start, self.end, policy, compact(zeros),
                             compact(self.config.get("external", zeros))))

    @contextmanager
    def transaction(self):
        if self.connect is not None:
            # psycopg-style connection factory with autocommit off and tuple rows.
            with self.connect() as sql:
                sql.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                sql.execute("SELECT set_config('lock_timeout', %s, true)", (str(max(1, int(self.timeout * 1000))),))
                sql.execute("SELECT set_config('statement_timeout', %s, true)", (str(max(1, int(self.timeout * 1000))),))
                sql.execute("SET LOCAL synchronous_commit = on")
                # One lock for the ledger, covering cycle initialization and cross-cycle replay.
                sql.execute("SELECT pg_advisory_xact_lock(704189603207944011)")
                yield lambda statement, params=(): sql.execute(statement.replace("?", "%s"), params)
            return
        sql = sqlite3.connect(self.db, timeout=self.timeout, isolation_level=None)
        try:
            sql.execute("PRAGMA synchronous = FULL")
            sql.execute("BEGIN IMMEDIATE")
            try:
                yield sql.execute
            except BaseException:
                sql.rollback()
                raise
            else:
                sql.commit()
        finally:
            sql.close()

    def state(self, execute):
        total, external, frozen = execute(
            "SELECT total, external, frozen FROM frugal_cycles WHERE start = ?", (self.start,)).fetchone()
        return json.loads(total), json.loads(external), bool(frozen)

    def now(self, execute):
        if self.clock is not None:
            return int(self.clock())
        if self.connect is not None:
            return execute("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint").fetchone()[0]
        return int(time.time())

    def admit(self, operation, key, *, retry_hint=False):
        """Only status 'admitted' permits execution. The caller owns idempotent effects."""
        request = self._admission_input(operation, key)
        return self._admit_prepared((request,), retry_hint)[0]

    def admit_batch(self, requests, *, retry_hint=False):
        """Reserve an ordered group atomically and return decisions after commit."""
        if not isinstance(requests, (list, tuple)) or not 1 <= len(requests) <= MAX_BATCH:
            raise ValueError("admission batch must contain 1–32 requests")
        prepared = []
        for item in requests:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise ValueError("each admission request needs an operation and an idempotency key")
            prepared.append(self._admission_input(*item))
        return self._admit_prepared(prepared, retry_hint)

    def _admission_input(self, operation, key):
        choices = self.config["operations"][operation]
        if not isinstance(key, str) or not 1 <= len(key) <= 256:
            raise ValueError("expected a bounded, opaque idempotency key")
        return operation, choices, digest(key)

    def _admit_prepared(self, requests, retry_hint):
        with self.transaction() as execute:
            # The ledger lock holds through commit. Each admission can update this
            # transaction's total without rereading or writing the shared row.
            @cache
            def budget_state():
                return self.state(execute)

            active = {}
            optional_limits = {}
            retry_times = {} if retry_hint else None
            history = None
            if len(requests) > 1:
                keys = tuple(dict.fromkeys(item[2] for item in requests))
                placeholders = ", ".join("?" for _ in keys)
                existing = execute(
                    f"SELECT key, operation, action FROM frugal_admissions WHERE key IN ({placeholders})", keys)
                history = {key: (operation, action) for key, operation, action in existing.fetchall()}
            reservations = []
            decisions = [self._admit_in_transaction(execute, budget_state, active, history, reservations,
                                                    optional_limits, retry_times, *item) for item in requests]
            if reservations:
                placeholders = ", ".join("(?, ?, ?, ?, ?, ?, NULL)" for _ in reservations)
                values = tuple(value for row in reservations for value in row)
                execute(f"INSERT INTO frugal_admissions VALUES {placeholders}", values)
                # Zero-unit work still needs a durable idempotency record.
                if any(any(self.config["operations"][operation][action]["cost"].values())
                       for _, _, operation, action, _, _ in reservations):
                    total, _, _ = budget_state()
                    execute("UPDATE frugal_cycles SET total = ? WHERE start = ?", (compact(total), self.start))
            return decisions

    def _admit_in_transaction(self, execute, budget_state, active, history, reservations, optional_limits, retry_times,
                              operation, choices, key_hash):
        retry_at = None
        previous = (history.get(key_hash) if history is not None else
                    execute("SELECT operation, action FROM frugal_admissions WHERE key = ?", (key_hash,)).fetchone())
        if previous:
            if previous[0] != operation:
                raise ValueError("idempotency key belongs to a different operation")
            return Decision("duplicate", previous[1])
        now = self.now(execute)
        if not self.start <= now < self.end:
            return Decision("outside-cycle")
        total, external, frozen = budget_state()
        if frozen:
            return Decision("frozen")
        can_hint = retry_times is not None and all(rule["priority"] == "optional" and "max_in_flight" not in rule
                                                    for rule in choices.values())
        for action, rule in choices.items():
            cost = rule["cost"]
            limit = self.dims
            if rule["priority"] == "optional":
                limit = optional_limits.get(now)
                if limit is None:
                    limit = self.optional_limit(now)
                    optional_limits[now] = limit
            if any(cost[key] > 0 and total[key] + external[key] + cost[key] > limit[key]
                   for key in self.dims):
                if can_hint:
                    slot = (operation, action)
                    if slot not in retry_times:
                        retry_times[slot] = self.paced_retry_at(cost, total, external)
                    earliest = retry_times[slot]
                    if earliest is not None and (retry_at is None or earliest < retry_at):
                        retry_at = earliest
                continue
            max_in_flight = rule.get("max_in_flight")
            if max_in_flight is not None:
                slot = (operation, action)
                # Settlement and admission share the transaction lock.
                if slot not in active:
                    active[slot] = execute("""SELECT COUNT(*) FROM frugal_admissions
                        WHERE cycle = ? AND operation = ? AND action = ? AND actual IS NULL""",
                        (self.start, operation, action)).fetchone()[0]
                if active[slot] >= max_in_flight:
                    continue
            receipt = secrets.token_hex(32)
            reservations.append((key_hash, self.start, operation, action, digest(receipt), compact(cost)))
            if history is not None:
                # Later requests in the same group must see this reservation.
                history[key_hash] = (operation, action)
            if max_in_flight is not None:
                active[slot] += 1
            for key, units in cost.items():
                total[key] += units
            if retry_times and any(cost.values()):
                # A positive reservation changes the totals used in every retry hint.
                retry_times.clear()
            return Decision("admitted", action, receipt)
        return Decision("deferred", retry_at=retry_at)

    def optional_limit(self, now):
        limits = {}
        for key, maximum in self.dims.items():
            optional = maximum - self.config["reserve"][key]
            burst = self.config["burst"][key]
            limits[key] = burst + (optional - burst) * (now - self.start) // (self.end - self.start)
        return limits

    def paced_retry_at(self, cost, total, external):
        """Return the earliest in-cycle pacing threshold with unchanged ledger totals."""
        time = self.start
        for key, units in cost.items():
            if not units:
                continue
            burst = self.config["burst"][key]
            ceiling = self.dims[key] - self.config["reserve"][key]
            required = total[key] + external[key] + units
            if required > ceiling:
                return None
            if required > burst:
                ramp = ceiling - burst
                needed = (required - burst) * (self.end - self.start)
                time = max(time, self.start + (needed + ramp - 1) // ramp)
        return time if time < self.end else None

    def settle(self, receipt, actual):
        """Settle once. Overshooting any reservation freezes further admissions."""
        self._settle_prepared((self._settlement_input(receipt, actual),))

    def settle_batch(self, settlements):
        """Settle 1–32 completed operations together, or leave the ledger unchanged."""
        if not isinstance(settlements, (list, tuple)) or not 1 <= len(settlements) <= MAX_BATCH:
            raise ValueError("settlement batch must contain 1–32 receipts")
        prepared = []
        for item in settlements:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise ValueError("each settlement needs a receipt and actual usage")
            prepared.append(self._settlement_input(*item))
        self._settle_prepared(prepared)

    def _settlement_input(self, receipt, actual):
        if not isinstance(receipt, str) or not re.fullmatch(r"[0-9a-f]{64}", receipt):
            raise ValueError("invalid reservation receipt")
        return digest(receipt), vector(actual, self.dims)

    def _settle_prepared(self, settlements):
        with self.transaction() as execute:
            receipts = None
            if len(settlements) > 1:
                tokens = tuple(dict.fromkeys(token for token, _ in settlements))
                placeholders = ", ".join("?" for _ in tokens)
                existing = execute(
                    f"SELECT token, reserved, actual FROM frugal_admissions WHERE cycle = ? AND token IN ({placeholders})",
                    (self.start, *tokens))
                receipts = {token: (reserved, actual) for token, reserved, actual in existing.fetchall()}
            total = None
            frozen = False
            pending = {}
            for token, usage in settlements:
                row = (receipts.get(token) if receipts is not None else
                       execute("SELECT reserved, actual FROM frugal_admissions WHERE cycle = ? AND token = ?",
                               (self.start, token)).fetchone())
                if row is None:
                    raise ValueError("unknown receipt for this cycle")
                if row[1] is not None:
                    if json.loads(row[1]) != usage:
                        raise ValueError("receipt already settled with different actual usage")
                    continue
                reserved = json.loads(row[0])
                if usage != reserved:
                    if total is None:
                        total, _, frozen = self.state(execute)
                        original_total, originally_frozen = total.copy(), frozen
                    for key, used in usage.items():
                        total[key] += used - reserved[key]
                        frozen = frozen or used > reserved[key]
                actual = compact(usage)
                pending[token] = actual
                if receipts is not None:
                    receipts[token] = (row[0], actual)
            if pending:
                if len(pending) == 1:
                    token, actual = next(iter(pending.items()))
                    execute("UPDATE frugal_admissions SET actual = ? WHERE token = ?", (actual, token))
                else:
                    cases = " ".join("WHEN ? THEN ?" for _ in pending)
                    placeholders = ", ".join("?" for _ in pending)
                    values = tuple(value for pair in pending.items() for value in pair)
                    execute(f"""UPDATE frugal_admissions SET actual = CASE token {cases} ELSE actual END
                              WHERE cycle = ? AND token IN ({placeholders})""",
                            (*values, self.start, *pending))
            if total is not None and (total != original_total or frozen != originally_frozen):
                execute("UPDATE frugal_cycles SET total = ?, frozen = ? WHERE start = ?",
                        (compact(total), int(frozen), self.start))

    def update_external(self, actual):
        """Ingest monotone absolute usage from demonstrably disjoint operations."""
        usage = vector(actual, self.dims)
        with self.transaction() as execute:
            total, previous, frozen = self.state(execute)
            if any(usage[key] < previous[key] for key in self.dims):
                raise ValueError("external usage cannot decrease during a cycle")
            should_freeze = frozen or any(total[key] + usage[key] > self.dims[key] for key in self.dims)
            if usage != previous or should_freeze != frozen:
                execute("UPDATE frugal_cycles SET external = ?, frozen = ? WHERE start = ?",
                        (compact(usage), int(should_freeze), self.start))
