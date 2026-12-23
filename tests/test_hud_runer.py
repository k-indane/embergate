"""HUD addendum tests: the dynamic level-colored ember prompt and the
bottom-left 9-slot rune tracker are pure functions of game.runes,
drawn from lazy-cached surfaces (decision D7)."""

import pygame

from game import config
from game.core import Game
from game.entities.pickups import Rune
from game.systems import ui


def test_progression_segments_below_cap():
    segs = ui.progression_segments(1)
    assert "".join(t for t, _ in segs) == "Level 1 -> 2 -> 3"
    d = dict(segs)
    assert d["1"] == "blue"   # the level you are at
    assert d["2"] == "hot"    # the level you will become
    assert d["3"] == "dim"


def test_progression_segments_at_zero_highlights_level_one():
    segs = ui.progression_segments(0)
    d = dict(segs)
    assert d["1"] == "hot"
    assert "blue" not in [k for _, k in segs]


def test_progression_segments_mid_and_max():
    d = dict(ui.progression_segments(2))
    assert d["2"] == "blue" and d["3"] == "hot"
    segs = ui.progression_segments(config.RUNE_STACK_CAP)
    d = dict(segs)
    assert d["3"] == "red" and d[" MAX"] == "red"  # maxed: red text
    assert d["1"] == "dim" and d["2"] == "dim"
    assert "".join(t for t, _ in segs) == "Level 1 -> 2 -> 3 MAX"


def test_progression_segments_clamp_input():
    assert dict(ui.progression_segments(-5))["1"] == "hot"
    assert dict(ui.progression_segments(99))["3"] == "red"


def test_slot_states_are_pure_functions_of_runer():
    states = ui.rune_slot_states({"edge": 2, "haste": 0, "timing": 3})
    assert len(states) == 9
    assert states[0:3] == (("edge", True), ("edge", True),
                           ("edge", False))
    assert states[3:6] == (("haste", False),) * 3
    assert states[6:9] == (("timing", True),) * 3


def test_slot_states_default_and_clamp():
    empty = ui.rune_slot_states({})
    assert len(empty) == 9
    assert not any(filled for _, filled in empty)
    over = ui.rune_slot_states({"edge": 99})
    assert over[0:3] == (("edge", True),) * 3


def test_slot_rects_live_in_the_tracker_tray():
    rects = ui.rune_slot_rects()
    assert len(rects) == 9
    for r in rects:
        assert ui._TRACKER_TRAY.contains(r)


def test_tracker_prompt_and_pips_render_headless():
    g = Game(headless=True, seed=7)  # pygame font/display ready
    g.runes.update({"edge": 2, "haste": 1, "timing": 3})
    # Hover prompt: the cache is out with a live rune under the mouse —
    # the progression line draws from the lazy cache.
    g.waves.cache_active = True
    g.pickups.append(Rune((640.0, 360.0), "edge"))
    g.input.mouse = (640.0, 360.0)
    for _ in range(3):
        g.render()
    # Fleetfoot pips: the owned-flame readout under the dash orb.
    g.flames_owned.add("fleetfoot")
    g.player.dodge_charges = g.player.max_dodge_charges
    g.render()
    # The progression surfaces are lazy-cached (same object per level).
    a = ui._progression_surface(2)
    b = ui._progression_surface(2)
    assert a is b
    assert a.get_width() > 0 and a.get_height() > 0


def test_prompt_chips_bake_once_per_key_level():
    """The always-on chips under the prompt reuse the baked
    progression: one surface per (key, level), no per-frame churn."""
    g = Game(headless=True, seed=7)
    a = ui._chip_surface("edge", 1)
    assert ui._chip_surface("edge", 1) is a
    assert ui._chip_surface("edge", 2) is not a
    screen = pygame.Surface((config.WINDOW_WIDTH, config.WINDOW_HEIGHT))
    ui._draw_rune_chips(screen, {"edge": 0, "haste": 2, "timing": 3}, 244)