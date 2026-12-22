"""Placement contracts for the procedural set dressing (systems/props.py).

These are behavioural checks on the generators, not the art: the same rng
must reproduce the same layout (frame reproducibility for the visual
iteration workflow), placements must honour the arena keep-outs (pillar
footprints, door approach, walkable bounds) so vignettes never sit on
cover or block the fight space, and the road-only kinds must never leak
into the edge generator.
"""

import math
import random

from game.systems.props import (generate_props, generate_road_scenes,
                                _PROP_KINDS)
from game.systems.scene import spec_from_config

ROAD_KINDS = {"wreck_car", "car_part", "barrier"}


def _road(seed):
    return generate_road_scenes(spec_from_config(seed), random.Random(seed))


def test_road_scenes_are_deterministic():
    a, b = _road(7), _road(7)
    assert len(a) == len(b)
    for p, q in zip(a, b):
        assert (p.kind, p.x, p.y, p.size, p.variant, p.flip) == \
            (q.kind, q.x, q.y, q.size, q.variant, q.flip)


def test_road_scenes_differ_across_seeds():
    def sig(seed):
        return [(p.kind, round(p.x), round(p.y)) for p in _road(seed)]
    assert sig(7) != sig(9)


def test_road_scenes_respect_keepouts():
    for seed in (7, 9, 13, 21):
        spec = spec_from_config(seed)
        l, t, r, b = spec.play
        door = spec.doors[0]
        dy0, dy1 = door.gap0, door.gap1
        for p in _road(seed):
            assert l <= p.x <= r and t <= p.y <= b, (seed, p.kind, p.x, p.y)
            for px, py, pr in spec.obstacle_circles:
                assert math.hypot(p.x - px, p.y - py) >= pr, (seed, p.kind)
            assert not (p.x > r - 120 and dy0 - 44 <= p.y <= dy1 + 44), \
                (seed, p.kind, p.x, p.y)


def test_road_kinds_never_leak_into_edge_clutter():
    edge = generate_props(spec_from_config(7), random.Random(7))
    assert edge, "edge clutter should not be empty"
    for p in edge:
        assert p.kind not in ROAD_KINDS
        assert _PROP_KINDS[p.kind][1] > 0  # edge kinds carry positive weight
