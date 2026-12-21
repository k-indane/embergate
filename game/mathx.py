"""Vector and geometry helpers.

Pure tuples, no pygame, so tests import fast. Overlap tests follow
GAME_DESIGN.md §10.4.
"""

import math

Vec2 = tuple[float, float]


def vadd(a: Vec2, b: Vec2) -> Vec2:
    return (a[0] + b[0], a[1] + b[1])


def vsub(a: Vec2, b: Vec2) -> Vec2:
    return (a[0] - b[0], a[1] - b[1])


def vscale(a: Vec2, s: float) -> Vec2:
    return (a[0] * s, a[1] * s)


def vdot(a: Vec2, b: Vec2) -> float:
    return a[0] * b[0] + a[1] * b[1]


def vlength(a: Vec2) -> float:
    return math.hypot(a[0], a[1])


def vunit(a: Vec2) -> Vec2:
    n = vlength(a)
    if n == 0.0:
        return (0.0, 0.0)
    return (a[0] / n, a[1] / n)


def vdist(a: Vec2, b: Vec2) -> float:
    return vlength(vsub(a, b))


def angle_to(frm: Vec2, to: Vec2) -> float:
    d = vsub(to, frm)
    return math.atan2(d[1], d[0])


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def point_seg_dist(p: Vec2, a: Vec2, b: Vec2) -> float:
    """Distance from point p to segment a-b.

    Backs swept projectile collision (§10.4) and dash path damage.
    """
    abx, aby = b[0] - a[0], b[1] - a[1]
    n2 = abx * abx + aby * aby
    if n2 == 0.0:
        return vdist(p, a)
    t = clamp(((p[0] - a[0]) * abx + (p[1] - a[1]) * aby) / n2, 0.0, 1.0)
    return vdist(p, (a[0] + abx * t, a[1] + aby * t))


def clamp_len(v: Vec2, max_len: float) -> Vec2:
    n = vlength(v)
    if n <= max_len or n == 0.0:
        return v
    return vscale(vunit(v), max_len)


def circles_overlap(p1: Vec2, r1: float, p2: Vec2, r2: float) -> bool:
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    rr = r1 + r2
    return dx * dx + dy * dy <= rr * rr


def sector_overlap(origin: Vec2, facing: float, radius: float, arc_deg: float,
                   inner: float, point: Vec2) -> bool:
    """Melee sector test (§10.4).

    Hit when d² ≤ r², d ≥ inner, and the direction to the point is within
    arc/2 of the facing vector.
    """
    d = vsub(point, origin)
    d2 = d[0] * d[0] + d[1] * d[1]
    if d2 > radius * radius or d2 < inner * inner:
        return False
    u = vunit(d)
    fu = (math.cos(facing), math.sin(facing))
    return vdot(u, fu) >= math.cos(math.radians(arc_deg) / 2.0)


def rect_overlap(origin: Vec2, facing: float, length: float, half_width: float,
                 point: Vec2) -> bool:
    """Rotated-rect test.

    The rect extends `length` along the facing vector from `origin` and
    spans ±half_width across it. Used by the blade thrust (§4.2).
    """
    d = vsub(point, origin)
    fu = (math.cos(facing), math.sin(facing))
    perp = (-fu[1], fu[0])
    x = vdot(d, fu)
    y = vdot(d, perp)
    return 0.0 <= x <= length and abs(y) <= half_width