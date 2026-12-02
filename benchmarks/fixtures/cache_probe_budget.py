"""Local budget for optional version checks using conservative marginal prices."""


class ProbeBudget:
    def __init__(self, reserve, probe_cap, avoided_body_floor):
        self.reserve = reserve
        self.probe_cap = probe_cap
        self.avoided_body_floor = avoided_body_floor
        self.window = None
        self.available = reserve

    def observe(self, window, cached_version, read_version):
        if window != self.window:
            self.window = window
            self.available = self.reserve
        if self.probe_cap >= self.avoided_body_floor or self.probe_cap > self.available:
            return None
        self.available -= self.probe_cap
        version = read_version()
        if version == cached_version:
            self.available += self.avoided_body_floor
        return version
