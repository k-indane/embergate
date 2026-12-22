"""Arena geometry and collision queries — procedural-room capable.

An Arena is built from a RoomSpec (play rect, wall thickness, doors,
obstacles). Doors sit on any of the four walls (Cult-of-the-Lamb-ish
room graphs connect rooms through matching wall gaps); when a door is
open its gap lets the player pass and arms the room-transition trigger.
Obstacles are circles (pillars) and axis-aligned rects (cover blocks);
both block movement (push-out) and projectiles (circle_blocked).

Collision order matches the demo contract (§10.4): obstacle push-out
first, then the wall clamp. The wall clamp honours open-door gaps only
when the caller asks for door passage (the player does; enemies and
projectiles never leave the play rect through a door).
"""

import math
from dataclasses import dataclass

from . import config
from .mathx import Vec2, circles_overlap, clamp

SIDES = ("top", "right", "bottom", "left")
# How far past the play boundary the centre must travel inside an open
# gap before the walk-through trigger fires (demo value: 1244 vs 1240).
DOOR_TRIGGER_DIST = 4.0


@dataclass
class Door:
    """One wall gap. `side` picks the wall; `gap0`/`gap1` span the gap
    along that wall in absolute px (a y-range for left/right doors, an
    x-range for top/bottom doors). Locked until the room director opens
    it; `anim` 0..1 drives the slide-out animation."""

    side: str
    gap0: float
    gap1: float
    open: bool = False
    anim: float = 0.0

    @property
    def center(self) -> float:
        return (self.gap0 + self.gap1) / 2.0

    @property
    def span(self) -> float:
        return self.gap1 - self.gap0

    def contains_along(self, along: float) -> bool:
        """True when a coordinate along the wall axis is inside the gap."""
        return self.gap0 <= along <= self.gap1


class Arena:
    """Play-rect bounds, doors, and obstacle collision for one room."""

    def __init__(self, spec=None):
        if spec is None:
            # Demo default (tests/tools construct Arena() bare). Lazy
            # import keeps world.py import-free of the scene module.
            from .systems.scene import spec_from_config
            spec = spec_from_config(config.SEED)
        self.spec = spec
        self.play = tuple(float(v) for v in spec.play)
        self.doors = list(spec.doors)
        self.circles = tuple(spec.obstacle_circles)
        self.rects = tuple(spec.obstacle_rects)

    # --- queries ----------------------------------------------------------

    @property
    def center(self) -> Vec2:
        l, t, r, b = self.play
        return ((l + r) / 2.0, (t + b) / 2.0)

    def _door_open_on(self, side: str, along: float) -> bool:
        """True when an open door on `side` has `along` inside its gap."""
        for d in self.doors:
            if d.side == side and d.open and d.contains_along(along):
                return True
        return False

    def door_through(self, pos: Vec2):
        """The open door whose walk-through trigger `pos` has fired, or
        None. The centre must be DOOR_TRIGGER_DIST past the play
        boundary inside the gap (demo: x >= 1244 for the right door)."""
        x, y = pos
        l, t, r, b = self.play
        d = DOOR_TRIGGER_DIST
        for door in self.doors:
            if not door.open:
                continue
            if door.side == "right" and x >= r + d \
                    and door.contains_along(y):
                return door
            if door.side == "left" and x <= l - d \
                    and door.contains_along(y):
                return door
            if door.side == "top" and y <= t - d \
                    and door.contains_along(x):
                return door
            if door.side == "bottom" and y >= b + d \
                    and door.contains_along(x):
                return door
        return None

    # --- collision ----------------------------------------------------------

    def push_out_obstacles(self, pos: Vec2, radius: float) -> Vec2:
        """Circle-circle push-out, then circle-rect push-out (§10.4)."""
        x, y = pos
        for cx, cy, cr in self.circles:
            rr = radius + cr
            dx, dy = x - cx, y - cy
            d2 = dx * dx + dy * dy
            if d2 < rr * rr:
                if d2 == 0.0:
                    dx, dy = 1.0, 0.0
                else:
                    dist = math.sqrt(d2)
                    dx, dy = dx / dist, dy / dist
                x, y = cx + dx * rr, cy + dy * rr
        for x0, y0, x1, y1 in self.rects:
            qx = clamp(x, x0, x1)
            qy = clamp(y, y0, y1)
            dx, dy = x - qx, y - qy
            d2 = dx * dx + dy * dy
            if d2 >= radius * radius:
                continue
            if d2 > 1e-12:
                dist = math.sqrt(d2)
                x, y = qx + dx / dist * radius, qy + dy / dist * radius
            else:
                # Centre inside the rect: escape along the shallowest axis.
                left, right = x - x0, x1 - x
                top, bottom = y - y0, y1 - y
                m = min(left, right, top, bottom)
                if m == left:
                    x = x0 - radius
                elif m == right:
                    x = x1 + radius
                elif m == top:
                    y = y0 - radius
                else:
                    y = y1 + radius
        return (x, y)

    def clamp_to_play(self, pos: Vec2, radius: float,
                      allow_door_pass: bool = False) -> Vec2:
        """Clamp a circle centre inside the wall faces.

        With `allow_door_pass`, an open door's gap relaxes the clamp on
        that wall so the centre can travel into the wall band far enough
        for the walk-through trigger to fire (demo behaviour: the centre
        reaches the window edge minus radius inside the gap).
        """
        l, t, r, b = self.play
        rx, ry = self.spec.origin
        W, H = float(self.spec.width), float(self.spec.height)
        x, y = pos
        x_lo, x_hi = l + radius, r - radius
        y_lo, y_hi = t + radius, b - radius
        if allow_door_pass:
            # An open gap relaxes the clamp on that wall up to the room's
            # outer edge (minus radius), so the centre can travel into
            # the band far enough for the walk-through trigger.
            if self._door_open_on("top", x):
                y_lo = min(y_lo, ry + radius)
            if self._door_open_on("bottom", x):
                y_hi = max(y_hi, ry + H - radius)
            if self._door_open_on("left", y):
                x_lo = min(x_lo, rx + radius)
            if self._door_open_on("right", y):
                x_hi = max(x_hi, rx + W - radius)
        x = clamp(x, x_lo, x_hi)
        y = clamp(y, y_lo, y_hi)
        return (x, y)

    def resolve(self, pos: Vec2, radius: float,
                allow_door_pass: bool = False) -> Vec2:
        """Full resolution: obstacle push-out first, then wall clamp."""
        return self.clamp_to_play(self.push_out_obstacles(pos, radius),
                                  radius, allow_door_pass=allow_door_pass)

    def circle_blocked(self, pos: Vec2, radius: float) -> bool:
        """True when a circle overlaps any obstacle (projectile blocking)."""
        for cx, cy, cr in self.circles:
            if circles_overlap(pos, radius, (cx, cy), cr):
                return True
        x, y = pos
        for x0, y0, x1, y1 in self.rects:
            qx = clamp(x, x0, x1)
            qy = clamp(y, y0, y1)
            dx, dy = x - qx, y - qy
            if dx * dx + dy * dy <= radius * radius:
                return True
        return False