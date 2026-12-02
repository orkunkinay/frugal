"""Prototype scoped queue references with a reviewed lifetime."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Envelope:
    owner: str
    key: str
    deadline: int
    version: str | None
    inline: bytes | None


def prepare(owner, key, existing, deadline):
    if existing.immutable and existing.expires is not None and existing.expires >= deadline:
        return Envelope(owner, key, deadline, existing.digest, None)
    return Envelope(owner, key, deadline, None, existing.payload)


def resolve(reference, owner, now, store):
    if reference.owner != owner:
        return "denied"
    if now >= reference.deadline:
        return "expired"
    if reference.version is None:
        return reference.inline
    payload = store.fetch(owner, reference.key, now, version=reference.version)
    if payload is None or not store.verify(payload, reference.version):
        return "unavailable"
    return payload
