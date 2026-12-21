"""Arena geometry and collision queries.

GAME_DESIGN.md §7.1 (layout) and §10.4 (collision approach).
"""

import math
from dataclasses import dataclass, field

from . import config
from .mathx import Vec2, circles_overlap, clamp


@dataclass
class Door:
    """Right-wall gap (§7.1). Locked until the wave director opens it (§7.4)."""

    x0: float = config.PLAY_RIGHT
    x1: float = float(config.ARENA_WIDTH)
    y0: float = config.DOOR_Y0
    y1: float = config.DOOR_Y1
    open: bool = False
    anim: float = 0.0  # 0..1 slide-animation progress (§7.4: 1.2 s)


@dataclass
class Arena:
    door: Door = field(default_factory=Door)

    def clamp_to_play(self, pos: Vec2, radius: float) -> Vec2:
        """Clamp a circle center inside the wall faces.

        When the door is open, the gap on the right wall lets the center
        pass toward the window edge so the x ≥ DOOR_TRIGGER_X walk-through
        check (§7.4) can fire.
        """
        x, y = pos
        y = clamp(y, config.PLAY_TOP + radius, config.PLAY_BOTTOM - radius)
        right = config.PLAY_RIGHT - radius
        if self.door.open and self.door.y0 <= y <= self.door.y1:
            right = config.ARENA_WIDTH - radius
        x = clamp(x, config.PLAY_LEFT + radius, right)
        return (x, y)

    def push_out_pillars(self, pos: Vec2, radius: float) -> Vec2:
        """Circle-circle push-out against each pillar (§10.4)."""
        x, y = pos
        rr = radius + config.PILLAR_RADIUS
        for px, py in config.PILLARS:
            dx, dy = x - px, y - py
            d2 = dx * dx + dy * dy
            if d2 < rr * rr:
                if d2 == 0.0:
                    dx, dy = 1.0, 0.0
                else:
                    d = math.sqrt(d2)
                    dx, dy = dx / d, dy / d
                x, y = px + dx * rr, py + dy * rr
        return (x, y)

    def resolve(self, pos: Vec2, radius: float) -> Vec2:
        """Full resolution: pillar push-out first, then wall clamp."""
        return self.clamp_to_play(self.push_out_pillars(pos, radius), radius)

    def circle_blocked(self, pos: Vec2, radius: float) -> bool:
        """True when a circle overlaps any pillar (projectile blocking)."""
        return any(
            circles_overlap(pos, radius, (px, py), config.PILLAR_RADIUS)
            for px, py in config.PILLARS
        )