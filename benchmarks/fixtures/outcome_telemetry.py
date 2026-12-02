"""Prototype keeping required diagnostics while avoiding unsampled optional work."""


def optional_detail(render, *, status, elapsed, retried, audited, sample, threshold):
    protected = audited or retried or status is None or elapsed is None
    if protected or status >= 500 or elapsed >= threshold or sample:
        return render()
    return None
