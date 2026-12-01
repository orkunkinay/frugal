"""Experimental read-before-write check for local admission replays."""

from contextlib import closing
from pathlib import Path
import sqlite3

from runtime.governor import Decision, digest


def admit(governor, operation, key):
    if operation not in governor.config["operations"] or not isinstance(key, str) or not 1 <= len(key) <= 256:
        return governor.admit(operation, key)
    governor.count("read_probes")
    try:
        uri = Path(governor.db).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=governor.timeout)) as db:
            previous = db.execute("SELECT operation, action FROM frugal_admissions WHERE key = ?",
                                  (digest(key),)).fetchone()
    except sqlite3.OperationalError:
        previous = None
    if previous is None:
        return governor.admit(operation, key)
    if previous[0] != operation:
        raise ValueError("idempotency key belongs to a different operation")
    return Decision("duplicate", previous[1])
