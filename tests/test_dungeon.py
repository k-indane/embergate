"""Dungeon generation contract (docs/PLAN_FULL_GAME.md §2).

Negative probes included: no sealed rooms (flood-fill), keep-outs hold,
sizes stay in bounds, themes avoid consecutive repeats, determinism.
"""

import math

import pytest

from game import config
from game.dungeon import (DOOR_GAP, DOOR_ZONE_DEPTH, GRID_H, GRID_W,
                          MAX_DOORS, OPP, generate_dungeon)
from game.settings import RunSettings


def make_dungeon(seed=7, **overrides):
    s = RunSettings()
    for k, v in overrides.items():
        setattr(s, k, v)
    return generate_dungeon(seed, s)


# --- graph shape -------------------------------------------------------------

@pytest.mark.parametrize("seed", [1, 7, 42, 99, 1234])
def test_graph_shape(seed):
    for rooms in (4, 5, 6, 8, 12, 20):
        d = make_dungeon(seed, rooms=rooms)
        assert len(d.nodes) == rooms
        assert d.start == 0                      # start is room 0
        assert 0 <= d.end < rooms
        # Every room sits on the grid, within bounds.
        cells = set()
        for n in d.nodes:
            assert 0 <= n.gx < GRID_W and 0 <= n.gy < GRID_H
            cells.add((n.gx, n.gy))
        assert len(cells) == rooms               # one room per cell
        # Connectivity: BFS over neighbors reaches every room.
        seen = {d.start}
        queue = [d.start]
        while queue:
            cur = queue.pop()
            for nb in d.nodes[cur].neighbors.values():
                if nb not in seen:
                    seen.add(nb)
                    queue.append(nb)
        assert seen == set(range(rooms))
        # The boss room is a full-graph BFS-farthest cell from start
        # (side-branch edges included, per plan §2). pop(0) = real BFS.
        dist = {d.start: 0}
        queue = [d.start]
        while queue:
            cur = queue.pop(0)
            for nb in d.nodes[cur].neighbors.values():
                if nb not in dist:
                    dist[nb] = dist[cur] + 1
                    queue.append(nb)
        assert dist[d.end] == max(dist.values())


def test_entry_side_faces_parent():
    d = make_dungeon(7)
    for i in range(len(d.nodes)):
        parent = d.tree_parent.get(i)
        if parent is None:
            assert d.entry_side(i) is None       # start room
            continue
        pidx, side = parent
        # The entry side of room i must connect back to its parent.
        assert d.nodes[i].neighbors.get(side) == pidx


# --- long-run labels: numbers + room kinds (2026-12-21 addendum) -------------

@pytest.mark.parametrize("seed", [1, 7, 42, 99])
def test_room_numbers_are_a_permutation(seed):
    d = make_dungeon(seed, rooms=20)
    numbers = sorted(n.number for n in d.nodes)
    assert numbers == list(range(1, 21))         # every number exactly once
    assert d.number(d.start) == 1                # start is room 1
    assert d.number(d.end) == 20                 # boss is the last room


@pytest.mark.parametrize("seed", [1, 7, 42, 99])
def test_shop_and_gatekeeper_placement(seed):
    d = make_dungeon(seed, rooms=20)
    assert d.kind(d.start) == "start"
    assert d.kind(d.end) == "boss"
    shops = sorted(n.number for n in d.nodes if n.kind == "shop")
    assert shops == [7, 14, 19]                  # the operator's rooms
    gate = [n.number for n in d.nodes if n.kind == "gatekeeper"]
    assert gate == [10]                          # the midpoint Warden
    # kinds are disjoint: no room is both a shop and the gatekeeper
    assert not (set(shops) & set(gate))


def test_kinds_scale_with_short_runs():
    d = make_dungeon(7, rooms=6)
    assert d.kind(d.start) == "start" and d.kind(d.end) == "boss"
    shops = sorted(n.number for n in d.nodes if n.kind == "shop")
    assert shops == [2, 4, 5]        # 35/70/95% of 6, clamped inside
    gate = [n.number for n in d.nodes if n.kind == "gatekeeper"]
    assert gate == [3]               # midpoint of 6
    # A 4-room run is too short for a gatekeeper (the slot is a shop).
    d4 = make_dungeon(7, rooms=4)
    assert [n.number for n in d4.nodes if n.kind == "gatekeeper"] == []
    assert sorted(n.number for n in d4.nodes if n.kind == "shop") == [2, 3]


def test_door_pairs_share_wall_fraction():
    d = make_dungeon(13)
    for i, node in enumerate(d.nodes):
        for side, nb in node.neighbors.items():
            door_i = next(dd for dd in node.spec.doors if dd.side == side)
            door_nb = next(dd for dd in d.nodes[nb].spec.doors
                           if dd.side == OPP[side])
            # Shared fraction: gap centre at the same relative point
            # along each wall (rooms may differ in size).
            if side in ("left", "right"):
                fi = (door_i.center - node.spec.origin[1]) / node.spec.height
                fn = (door_nb.center - d.nodes[nb].spec.origin[1]) / \
                    d.nodes[nb].spec.height
            else:
                fi = (door_i.center - node.spec.origin[0]) / node.spec.width
                fn = (door_nb.center - d.nodes[nb].spec.origin[0]) / \
                    d.nodes[nb].spec.width
            assert abs(fi - fn) < 1e-9


def test_door_gap_width_and_corner_margin():
    d = make_dungeon(21)
    for node in d.nodes:
        spec = node.spec
        rx, ry = spec.origin
        for door in spec.doors:
            assert abs(door.span - DOOR_GAP) < 1e-9
            if door.side in ("left", "right"):
                assert door.gap0 >= ry + 44      # corner module clear
                assert door.gap1 <= ry + spec.height - 44
            else:
                assert door.gap0 >= rx + 44
                assert door.gap1 <= rx + spec.width - 44


def test_max_doors_per_room():
    for seed in (3, 7, 55, 808):
        d = make_dungeon(seed, rooms=8)
        for node in d.nodes:
            assert len(node.spec.doors) <= MAX_DOORS
            sides = [dd.side for dd in node.spec.doors]
            assert len(set(sides)) == len(sides)  # one door per wall


# --- room generation ------------------------------------------------------------

@pytest.mark.parametrize("seed", [2, 7, 77])
def test_room_sizes_in_bounds(seed):
    d = make_dungeon(seed)
    for node in d.nodes:
        spec = node.spec
        assert 960 <= spec.width <= config.WINDOW_WIDTH
        assert 580 <= spec.height <= config.WINDOW_HEIGHT
        rx, ry = spec.origin
        assert rx >= 0 and ry >= 0
        assert rx + spec.width <= config.WINDOW_WIDTH
        assert ry + spec.height <= config.WINDOW_HEIGHT
        l, t, r, b = spec.play
        assert l == rx + spec.wall and t == ry + spec.wall
        assert r == rx + spec.width - spec.wall
        assert b == ry + spec.height - spec.wall


def test_size_variance_slider():
    small = make_dungeon(5, room_size_variance=0.0)
    big = make_dungeon(5, room_size_variance=1.0)
    # variance 0 -> every room fills the window; variance 1 -> spread.
    for node in small.nodes:
        assert node.spec.width == config.WINDOW_WIDTH
        assert node.spec.height == config.WINDOW_HEIGHT
    assert any(n.spec.width < config.WINDOW_WIDTH for n in big.nodes) or \
        any(n.spec.height < config.WINDOW_HEIGHT for n in big.nodes)


def test_theme_avoids_consecutive_repeats():
    for seed in (4, 7, 60):
        d = make_dungeon(seed)
        # Visit order == index order; consecutive rooms differ unless the
        # rotation forced a repeat (4 themes, avoid-one).
        for i in range(1, len(d.nodes)):
            a, b = d.nodes[i - 1].spec.theme, d.nodes[i].spec.theme
            if a == b:
                # A repeat is only acceptable when unavoidable; with 4
                # themes and avoid-one rotation it never happens.
                pytest.fail(f"rooms {i - 1}/{i} share theme {a}")


def test_spawn_points_valid(seed=7):
    d = make_dungeon(seed)
    for node in d.nodes:
        spec = node.spec
        l, t, r, b = spec.play
        pts = spec.spawn_points
        assert 4 <= len(pts) <= 6
        for (x, y) in pts:
            assert l + 40 <= x <= r - 40 and t + 40 <= y <= b - 40


def test_obstacles_respect_keepouts():
    for seed in (7, 19, 404):
        d = make_dungeon(seed, obstacle_density=1.0)
        for node in d.nodes:
            spec = node.spec
            l, t, r, b = spec.play
            zones = []
            for door in spec.doors:
                g0, g1 = door.gap0 - 48, door.gap1 + 48
                if door.side == "right":
                    zones.append((r - DOOR_ZONE_DEPTH, g0, r, g1))
                elif door.side == "left":
                    zones.append((l, g0, l + DOOR_ZONE_DEPTH, g1))
                elif door.side == "top":
                    zones.append((g0, t, g1, t + DOOR_ZONE_DEPTH))
                else:
                    zones.append((g0, b - DOOR_ZONE_DEPTH, g1, b))
            for (cx, cy, cr) in spec.obstacle_circles:
                assert l + cr <= cx <= r - cr and t + cr <= cy <= b - cr
                for (zx0, zy0, zx1, zy1) in zones:
                    # circle centre must not sit in a door approach
                    assert not (zx0 <= cx <= zx1 and zy0 <= cy <= zy1), \
                        f"pillar in door zone of {spec.sector}"
                for (sx, sy) in spec.spawn_points:
                    assert math.hypot(cx - sx, cy - sy) >= cr
            for (x0, y0, x1, y1) in spec.obstacle_rects:
                assert l <= x0 < x1 <= r and t <= y0 < y1 <= b
                for (sx, sy) in spec.spawn_points:
                    qx = max(x0, min(sx, x1))
                    qy = max(y0, min(sy, y1))
                    assert math.hypot(sx - qx, sy - qy) > 10


def test_no_sealed_rooms():
    """Every door mouth, spawn point and the centre stay mutually
    reachable — the flood-fill inside generation must guarantee it."""
    for seed in (7, 31, 88):
        d = make_dungeon(seed)
        for node in d.nodes:
            spec = node.spec
            from game.dungeon import _flood_valid
            reach = []
            l, t, r, b = spec.play
            for door in spec.doors:
                depth = DOOR_ZONE_DEPTH * 0.5
                if door.side == "right":
                    reach.append((r - depth, door.center))
                elif door.side == "left":
                    reach.append((l + depth, door.center))
                elif door.side == "top":
                    reach.append((door.center, t + depth))
                else:
                    reach.append((door.center, b - depth))
            reach.extend(spec.spawn_points)
            reach.append(((l + r) / 2.0, (t + b) / 2.0))
            assert _flood_valid(spec, spec.obstacle_circles,
                                spec.obstacle_rects, reach), \
                f"sealed room in seed {seed} node {node.index}"


def test_obstacle_density_scales():
    low = make_dungeon(9, obstacle_density=0.0)
    high = make_dungeon(9, obstacle_density=1.0)
    n_low = sum(len(n.spec.obstacle_circles) + len(n.spec.obstacle_rects)
                for n in low.nodes)
    n_high = sum(len(n.spec.obstacle_circles) + len(n.spec.obstacle_rects)
                 for n in high.nodes)
    assert n_high > n_low


# --- determinism ---------------------------------------------------------------

def test_determinism_same_seed_same_settings():
    a = make_dungeon(77)
    b = make_dungeon(77)
    assert len(a.nodes) == len(b.nodes)
    for na, nb in zip(a.nodes, b.nodes):
        sa, sb = na.spec, nb.spec
        assert sa.width == sb.width and sa.height == sb.height
        assert sa.play == sb.play
        assert sa.theme == sb.theme and sa.sector == sb.sector
        assert sa.seed == sb.seed
        assert [(d.side, d.gap0, d.gap1) for d in sa.doors] == \
            [(d.side, d.gap0, d.gap1) for d in sb.doors]
        assert sa.obstacle_circles == sb.obstacle_circles
        assert sa.obstacle_rects == sb.obstacle_rects
        assert sa.spawn_points == sb.spawn_points
    assert a.start == b.start and a.end == b.end


def test_different_seeds_differ():
    a = make_dungeon(7)
    b = make_dungeon(8)
    diffs = sum(1 for na, nb in zip(a.nodes, b.nodes)
                if (na.spec.theme != nb.spec.theme
                    or na.spec.seed != nb.spec.seed
                    or na.spec.obstacle_circles != nb.spec.obstacle_circles))
    assert diffs > 0