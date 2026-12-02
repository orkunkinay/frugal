"""Local prototype for validating an expired entry through a version authority."""

from dataclasses import dataclass


@dataclass
class Entry:
    version: int
    body: bytes | None
    deadline: int


class VersionVerifiedCache:
    def __init__(self, freshness_seconds):
        self.freshness_seconds = freshness_seconds
        self.entries = {}

    def notify(self, key, version):
        entry = self.entries.get(key)
        if entry is None or entry.version >= version:
            return False
        del self.entries[key]
        return True

    def read(self, key, elapsed, load_body, authoritative_version):
        entry = self.entries.get(key)
        if entry is not None:
            if elapsed < entry.deadline:
                return entry.version, entry.body
            if authoritative_version(key) == entry.version:
                entry.deadline = elapsed + self.freshness_seconds
                return entry.version, entry.body
        version, body = load_body(key)
        self.entries[key] = Entry(version, body, elapsed + self.freshness_seconds)
        return version, body
