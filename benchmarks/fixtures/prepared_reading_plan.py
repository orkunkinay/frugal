"""Reuse exact billing inputs during the local reading-order trials."""

from benchmarks.fixtures.robust_reading_order import choose_first


def choose_prepared(document, profiles, candidates, scenarios, as_of):
    return choose_first(document, profiles, candidates, scenarios, as_of, prepared=True)
