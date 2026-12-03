"""Local ordered-source prototype for one body and durable per-sink progress."""

import sqlite3


class SharedSpool:
    def __init__(self, path, limit):
        self.db = sqlite3.connect(path)
        self.limit = limit
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS position (stream TEXT PRIMARY KEY, seq INTEGER NOT NULL);
            INSERT OR IGNORE INTO position VALUES ('source', 0), ('a', 0), ('b', 0);
            CREATE TABLE IF NOT EXISTS payload (seq INTEGER PRIMARY KEY, body BLOB NOT NULL);
        """)

    def accept(self, seq, payload):
        positions = dict(self.db.execute("SELECT stream, seq FROM position"))
        last = positions["source"]
        if seq <= last:
            return True
        if seq != last + 1:
            raise ValueError("source sequence has a gap")
        if last - min(positions["a"], positions["b"]) >= self.limit:
            return False
        with self.db:
            self.db.execute("INSERT INTO payload VALUES (?, ?)", (seq, payload))
            self.db.execute("UPDATE position SET seq = ? WHERE stream = 'source'", (seq,))
        return True

    def next(self, sink):
        return self.db.execute("""
            SELECT payload.seq, payload.body FROM payload
            JOIN position ON position.stream = ? AND payload.seq = position.seq + 1
        """, (sink,)).fetchone()

    def settle(self, sink, seq):
        with self.db:
            cursor = self.db.execute("""
                UPDATE position SET seq = ? WHERE stream = ? AND seq = ?
                  AND EXISTS (SELECT 1 FROM payload WHERE seq = ?)
            """, (seq, sink, seq - 1, seq))
            if cursor.rowcount != 1:
                raise ValueError("sink acknowledgement is out of order")
            self.db.execute("DELETE FROM payload WHERE seq <= (SELECT MIN(seq) FROM position WHERE stream <> 'source')")

    def payload_bytes(self):
        return self.db.execute("SELECT COALESCE(SUM(length(body)), 0) FROM payload").fetchone()[0]

    def close(self):
        self.db.close()
