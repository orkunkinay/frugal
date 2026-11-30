"""Standalone SQLite reference governor. Requires a reliable local disk."""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import re
import secrets
import sqlite3
import time


CONFIG = None  # Replaced by the generator in application-specific modules.
MAX_UNITS = 10**15


@dataclass(frozen=True)
class Decision:
    status: str
    action: str | None = None
    receipt: str | None = None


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
    def __init__(self, db, config=None, *, clock=time.time, timeout=2.0):
        if str(db) == ":memory:":
            raise ValueError("governor requires a persistent SQLite path")
        config = CONFIG if config is None else config
        if config is None:
            raise ValueError("governor configuration is required")
        self.config = validate(json.loads(compact(config)))
        self.db = str(db)
        self.clock = clock
        self.timeout = timeout
        self.start = self.config["start"]
        self.end = self.config["end"]
        self.dims = self.config["budget"]
        zeros = dict.fromkeys(self.dims, 0)
        with self.transaction() as sql:
            sql.execute("""CREATE TABLE IF NOT EXISTS cycles (
                start INTEGER PRIMARY KEY, end INTEGER NOT NULL, policy TEXT NOT NULL,
                total TEXT NOT NULL, external TEXT NOT NULL, frozen INTEGER NOT NULL)""")
            sql.execute("""CREATE TABLE IF NOT EXISTS admissions (
                key TEXT PRIMARY KEY, cycle INTEGER NOT NULL, operation TEXT NOT NULL,
                action TEXT NOT NULL, token TEXT NOT NULL UNIQUE, reserved TEXT NOT NULL, actual TEXT)""")
            sql.execute("""CREATE INDEX IF NOT EXISTS in_flight
                ON admissions(cycle, operation, action) WHERE actual IS NULL""")
            policy = digest(compact(self.config))
            row = sql.execute("SELECT policy FROM cycles WHERE start = ?", (self.start,)).fetchone()
            if row and row[0] != policy:
                raise ValueError("cycle configuration differs from the stored policy")
            if not row:
                if sql.execute("SELECT 1 FROM cycles WHERE start < ? AND end > ?",
                               (self.end, self.start)).fetchone():
                    raise ValueError("billing cycles may not overlap")
                sql.execute("INSERT INTO cycles VALUES (?, ?, ?, ?, ?, 0)",
                            (self.start, self.end, policy, compact(zeros),
                             compact(self.config.get("external", zeros))))

    @contextmanager
    def transaction(self):
        sql = sqlite3.connect(self.db, timeout=self.timeout, isolation_level=None)
        try:
            sql.execute("PRAGMA synchronous = FULL")
            sql.execute("BEGIN IMMEDIATE")
            try:
                yield sql
            except BaseException:
                sql.rollback()
                raise
            else:
                sql.commit()
        finally:
            sql.close()

    def state(self, sql):
        total, external, frozen = sql.execute(
            "SELECT total, external, frozen FROM cycles WHERE start = ?", (self.start,)).fetchone()
        return json.loads(total), json.loads(external), bool(frozen)

    def admit(self, operation, key):
        """Only status 'admitted' permits execution. The caller owns idempotent effects."""
        choices = self.config["operations"][operation]
        if not isinstance(key, str) or not 1 <= len(key) <= 256:
            raise ValueError("expected a bounded, opaque idempotency key")
        key_hash = digest(key)
        with self.transaction() as sql:
            previous = sql.execute("SELECT operation, action FROM admissions WHERE key = ?", (key_hash,)).fetchone()
            if previous:
                if previous[0] != operation:
                    raise ValueError("idempotency key belongs to a different operation")
                return Decision("duplicate", previous[1])
            now = int(self.clock())
            if not self.start <= now < self.end:
                return Decision("outside-cycle")
            total, external, frozen = self.state(sql)
            if frozen:
                return Decision("frozen")
            for action, rule in choices.items():
                cost = rule["cost"]
                limit = self.dims
                if rule["priority"] == "optional":
                    limit = self.optional_limit(now)
                if any(cost[key] > 0 and total[key] + external[key] + cost[key] > limit[key]
                       for key in self.dims):
                    continue
                if "max_in_flight" in rule:
                    in_flight = sql.execute("""SELECT COUNT(*) FROM admissions
                        WHERE cycle = ? AND operation = ? AND action = ? AND actual IS NULL""",
                        (self.start, operation, action)).fetchone()[0]
                    if in_flight >= rule["max_in_flight"]:
                        continue
                receipt = secrets.token_hex(32)
                sql.execute("INSERT INTO admissions VALUES (?, ?, ?, ?, ?, ?, NULL)",
                            (key_hash, self.start, operation, action, digest(receipt), compact(cost)))
                committed = {key: total[key] + cost[key] for key in self.dims}
                sql.execute("UPDATE cycles SET total = ? WHERE start = ?", (compact(committed), self.start))
                return Decision("admitted", action, receipt)
        return Decision("deferred")

    def optional_limit(self, now):
        limits = {}
        for key, maximum in self.dims.items():
            optional = maximum - self.config["reserve"][key]
            burst = self.config["burst"][key]
            limits[key] = burst + (optional - burst) * (now - self.start) // (self.end - self.start)
        return limits

    def settle(self, receipt, actual):
        """Settle once. Overshooting any reservation freezes further admissions."""
        usage = vector(actual, self.dims)
        with self.transaction() as sql:
            row = sql.execute("SELECT reserved, actual FROM admissions WHERE cycle = ? AND token = ?",
                              (self.start, digest(receipt))).fetchone()
            if row is None:
                raise ValueError("unknown receipt for this cycle")
            if row[1] is not None:
                if json.loads(row[1]) != usage:
                    raise ValueError("receipt already settled with different actual usage")
                return
            reserved = json.loads(row[0])
            total, _, frozen = self.state(sql)
            consumed = {key: total[key] - reserved[key] + usage[key] for key in self.dims}
            frozen = frozen or any(usage[key] > reserved[key] for key in self.dims)
            sql.execute("UPDATE admissions SET actual = ? WHERE token = ?", (compact(usage), digest(receipt)))
            sql.execute("UPDATE cycles SET total = ?, frozen = ? WHERE start = ?",
                        (compact(consumed), frozen, self.start))

    def update_external(self, actual):
        """Ingest monotone absolute usage from demonstrably disjoint operations."""
        usage = vector(actual, self.dims)
        with self.transaction() as sql:
            total, previous, frozen = self.state(sql)
            if any(usage[key] < previous[key] for key in self.dims):
                raise ValueError("external usage cannot decrease during a cycle")
            frozen = frozen or any(total[key] + usage[key] > self.dims[key] for key in self.dims)
            sql.execute("UPDATE cycles SET external = ?, frozen = ? WHERE start = ?",
                        (compact(usage), frozen, self.start))
