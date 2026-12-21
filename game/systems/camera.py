"""Screen shake.

GAME_DESIGN.md §8.2: offset = magnitude × random unit vector, exponential
decay with τ = 0.06. A weaker event during an active shake is ignored so
the strongest feedback wins.
"""

import math

from .. import config
from ..mathx import Vec2


class Shake:
    def __init__(self, rng):
        self.rng = rng
        self.offset: Vec2 = (0.0, 0.0)
        self._mag = 0.0
        self._dur = 0.0
        self._age = 0.0

    def add(self, mag: float, dur: float) -> None:
        if self._age < self._dur:
            current = self._mag * math.exp(-self._age / config.SHAKE_TAU)
            if mag < current:
                return
        self._mag = mag
        self._dur = dur
        self._age = 0.0

    def update(self, dt: float) -> None:
        if self._age < self._dur:
            self._age += dt
            k = math.exp(-self._age / config.SHAKE_TAU)
            ang = self.rng.uniform(0.0, 2.0 * math.pi)
            m = self._mag * k
            if self._age >= self._dur:
                self.offset = (0.0, 0.0)
                self._mag = 0.0
            else:
                self.offset = (m * math.cos(ang), m * math.sin(ang))
        else:
            self.offset = (0.0, 0.0)