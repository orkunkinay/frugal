"""Measure local SQLite file lengths without changing the delivery workload."""

from contextlib import closing
import sqlite3


def length(path):
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def observe_files(spool, replay, workload, checkpoint_pages):
    if type(checkpoint_pages) is not int or checkpoint_pages not in (0, 8, 1000):
        raise ValueError("expected a declared checkpoint setting from the experiment")
    details = dict(checkpoint_pages=checkpoint_pages, page_bytes=None, samples=0,
                   combined_peak=0, database_peak=0, wal_peak=0, database_after_close=0)

    class Observed(spool):
        def __init__(self, path, limit):
            if not path.exists():
                with closing(sqlite3.connect(path)) as initial:
                    initial.execute("PRAGMA page_size = 4096")
                    initial.execute("VACUUM")
            super().__init__(path, limit)
            self.database_path = path
            self.wal_path = path.with_name(path.name + "-wal")
            self.db.execute(f"PRAGMA wal_autocheckpoint = {checkpoint_pages}")
            details["page_bytes"] = self.db.execute("PRAGMA page_size").fetchone()[0]
            self.sample_lengths()

        def sample_lengths(self):
            main = length(self.database_path)
            wal = length(self.wal_path)
            details["combined_peak"] = max(details["combined_peak"], main + wal)
            details["database_peak"] = max(details["database_peak"], main)
            details["wal_peak"] = max(details["wal_peak"], wal)
            details["samples"] += 1

        def accept(self, seq, payload):
            result = super().accept(seq, payload)
            self.sample_lengths()
            return result

        def settle(self, sink, seq):
            super().settle(sink, seq)
            self.sample_lengths()

        def close(self):
            self.sample_lengths()
            super().close()
            self.sample_lengths()
            details["database_after_close"] = length(self.database_path)

    return replay(Observed, workload), details
