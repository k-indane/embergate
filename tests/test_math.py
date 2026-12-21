"""Geometry unit tests: vectors, circle, sector, rect overlaps (§10.4)."""

import math

from game import mathx as M


def test_vunit_normalizes():
    u = M.vunit((3.0, 4.0))
    assert abs(u[0] - 0.6) < 1e-9
    assert abs(u[1] - 0.8) < 1e-9
    assert M.vunit((0.0, 0.0)) == (0.0, 0.0)


def test_clamp_len_caps_magnitude_keeps_direction():
    v = M.clamp_len((300.0, 400.0), 340.0)
    assert abs(M.vlength(v) - 340.0) < 1e-9
    assert abs(v[0] / v[1] - 0.75) < 1e-9


def test_circles_overlap():
    assert M.circles_overlap((0, 0), 10, (15, 0), 10)
    assert M.circles_overlap((0, 0), 10, (20, 0), 10)  # boundary inclusive
    assert not M.circles_overlap((0, 0), 10, (25, 0), 10)


def test_sector_overlap_within_arc():
    # Facing +x, arc 100°, radius 62, inner 18 (blade hit-1 shape, §4.2).
    assert M.sector_overlap((0, 0), 0.0, 62, 100, 18, (40, 0))
    # 30° off axis: cos(30°) = 0.866 ≥ cos(50°) = 0.643.
    p30 = (40 * math.cos(math.radians(30)), 40 * math.sin(math.radians(30)))
    assert M.sector_overlap((0, 0), 0.0, 62, 100, 18, p30)


def test_sector_overlap_outside():
    # 60° off axis: cos(60°) = 0.5 < cos(50°).
    p60 = (40 * math.cos(math.radians(60)), 40 * math.sin(math.radians(60)))
    assert not M.sector_overlap((0, 0), 0.0, 62, 100, 18, p60)
    assert not M.sector_overlap((0, 0), 0.0, 62, 100, 18, (70, 0))  # beyond radius
    assert not M.sector_overlap((0, 0), 0.0, 62, 100, 18, (5, 0))  # inside inner
    assert not M.sector_overlap((0, 0), 0.0, 62, 100, 18, (-40, 0))  # behind


def test_rect_overlap():
    # Blade thrust: 90 × 26 rect along facing (§4.2 hit 3).
    assert M.rect_overlap((0, 0), 0.0, 90, 13, (50, 5))
    assert not M.rect_overlap((0, 0), 0.0, 90, 13, (50, 20))  # too wide
    assert not M.rect_overlap((0, 0), 0.0, 90, 13, (100, 0))  # too long
    assert not M.rect_overlap((0, 0), 0.0, 90, 13, (-10, 0))  # behind origin
    # Rotated: facing +y.
    assert M.rect_overlap((0, 0), math.pi / 2, 90, 13, (5, 50))
    assert not M.rect_overlap((0, 0), math.pi / 2, 90, 13, (20, 50))