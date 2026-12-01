import unittest

from benchmarks.fixtures.batch_revision import read_batch
from benchmarks.fixtures.revision_cache import RevisionCache


class BatchRevisionTests(unittest.TestCase):
    def test_missing_authority_does_not_admit_stale_cache_data(self):
        cache = RevisionCache(2)
        cache.get("x", 1, lambda: "old")
        choices = [None, (3, {"x": 1}), (0, {}), (-1, {"x": 1})]
        for snapshot in choices:
            with self.subTest(snapshot=snapshot):
                actual = read_batch(["x"], cache, lambda _: snapshot,
                                    lambda key, version: ("fresh", version), max_age=2)
                self.assertEqual(actual, [("fresh", None)])
                self.assertEqual(cache.entries["x"], (1, "old"))

    def test_keeps_order_and_deduplicates_only_the_authority_request(self):
        keys = []
        cache = RevisionCache(2)

        def authority(requested):
            keys.extend(requested)
            return 0, {"a": 2, "b": 1}

        self.assertEqual(read_batch(["a", "b", "a"], cache, authority,
                                    lambda key, version: (key, version), max_age=0),
                         [("a", 2), ("b", 1), ("a", 2)])
        self.assertEqual(keys, ["a", "b"])
