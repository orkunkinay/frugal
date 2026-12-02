"""Benchmark-only probe using one prefix before full compression."""


def choose_prefix(body, gzip_allowed, gzip, contract):
    if not gzip_allowed:
        return body, False
    sample_size = contract["sample_bytes"]
    if len(body) > sample_size:
        sample = gzip(body[:sample_size])
        if 100 * len(sample) > contract["sample_ratio_percent"] * sample_size:
            return body, False
    encoded = gzip(body)
    return (encoded, True) if len(encoded) < len(body) else (body, False)
