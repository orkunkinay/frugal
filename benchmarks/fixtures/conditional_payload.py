"""Benchmark-only comparison of serving-time and publication-time digests."""


class ConditionalPayload:
    def __init__(self, mode, variants, render, fingerprint):
        self.early = mode == "early"
        self.variants = variants
        self.render = render
        self.fingerprint = fingerprint
        self.published = {}

    def publish(self, key, revision):
        if self.early:
            tags = {}
            for variant in self.variants:
                body = self.render(key, revision, variant, publish=True)
                tags[variant] = self.fingerprint(body, publish=True)
            self.published[key] = (revision, tags)

    def response(self, key, revision, variant, client_tag, metadata_available):
        # The fixture supplies one tag from its own client and authorizes
        # every request before entering this comparison.
        published = self.published.get(key) if metadata_available else None
        if published and published[0] == revision:
            tag = published[1][variant]
            if tag == client_tag:
                return "304 Not Modified", b"", tag
            return "200 OK", self.render(key, revision, variant), tag
        body = self.render(key, revision, variant)
        tag = self.fingerprint(body)
        if tag == client_tag:
            return "304 Not Modified", b"", tag
        return "200 OK", body, tag
