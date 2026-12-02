"""Prototype a bounded polling delay for a dedicated pull consumer."""


class PollPace:
    def __init__(self, minimum, maximum):
        if type(minimum) is not int or type(maximum) is not int or not 1 <= minimum <= maximum:
            raise ValueError("poll delays require ordered positive whole seconds")
        self.minimum = minimum
        self.maximum = maximum
        self.delay = minimum

    def after_poll(self, completed):
        self.delay = self.minimum if completed else min(self.maximum, self.delay * 2)
        return self.delay
