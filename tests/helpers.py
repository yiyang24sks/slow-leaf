"""Shared test helpers: a thread-free fake detector, an Engine on a given state file,
and a fake-clock driver for Engine.tick."""
from engine import FACTORS, Engine


class FakeDetector:
    """Stands in for detect.Detector without starting threads or reading the real clock.

    `last` holds the last activity time per factor. Tests set it directly, or call
    `touch(now)` to mark every factor as active at `now`.
    """

    def __init__(self):
        self.last = {k: 0.0 for k in FACTORS}
        self.available = {k: True for k in FACTORS}

    def touch(self, now):
        for k in FACTORS:
            self.last[k] = now

    def start(self):
        pass

    def stop(self):
        pass


def make_engine(path, speed=1.0):
    """Build an Engine that reads and writes the state file at `path` (may not exist yet)."""
    return Engine(FakeDetector(), speed=speed, path=path)


def drive(engine, steps, start, active=True):
    """Call engine.tick(dt, now) for each dt in `steps` on a fake clock.

    The clock starts at `start` and advances by each dt before its tick. When `active`
    is True, the detector is touched at each new time, so the engine stays in
    Growing_Mode unless a break is set. Returns the final fake time.
    """
    now = float(start)
    for dt in steps:
        now += dt
        if active:
            engine.det.touch(now)
        engine.tick(dt, now)
    return now
