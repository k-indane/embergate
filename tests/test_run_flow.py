"""Run flow contract (docs/PLAN_FULL_GAME.md §2-§3): dungeon start,
room transitions through any-side doors, boss-room victory, rune
stacking, run grading, and determinism across a transition."""

import hashlib

import pytest

from game import config
from game.core import Game, State
from game.dungeon import OPP
from game.entities.pickups import Rune, pick_rune
from game.settings import RunSettings
from game.systems import ui
from helpers import make_game


def run_game(seed=7, **over):
    g = Game(headless=True, seed=seed, auto_waves=True)
    s = RunSettings()
    for k, v in over.items():
        setattr(s, k, v)
    g.start_run(settings=s)
    return g


def _force_walkthrough(g, door):
    """Open every door and place the player past the wall inside the
    gap, so the next step fires the walk-through trigger."""
    for d in g.arena.doors:
        d.open = True
        d.anim = 1.0
    l, t, r, b = g.arena.play
    if door.side == "right":
        g.player.pos = (r + 8.0, door.center)
    elif door.side == "left":
        g.player.pos = (l - 8.0, door.center)
    elif door.side == "top":
        g.player.pos = (door.center, t - 8.0)
    else:
        g.player.pos = (door.center, b + 8.0)


# --- run start ------------------------------------------------------------------

def test_start_run_builds_dungeon():
    g = run_game(rooms=6)
    assert g.dungeon is not None
    assert len(g.dungeon.nodes) == 6
    assert g.room_index == 0
    assert g.state is State.PLAY
    assert g.arena.spec is g.dungeon.node(0).spec
    # The director carries a generated plan, not the demo waves.
    assert g.waves.plan is not None
    assert not g.waves.boss_room
    assert g.waves.room_count == 6


def test_menu_confirm_starts_a_run():
    g = Game(headless=True, seed=7, show_menu=True)
    assert g.dungeon is None
    g._menu_confirm()
    assert g.state is State.PLAY
    assert g.dungeon is not None
    assert g.room_index == 0


def test_demo_path_unchanged():
    """Without start_run the game stays on the frozen trial room."""
    g = make_game(auto_waves=True)
    assert g.dungeon is None
    assert g.waves.plan is None


# --- room transitions -------------------------------------------------------------

def test_transition_moves_player_to_next_room():
    g = run_game(rooms=5)
    node0 = g.dungeon.node(0)
    door = node0.spec.doors[0]
    neighbor = node0.neighbors[door.side]
    _force_walkthrough(g, door)
    g.step()
    assert g.transition_phase == "out"
    # rooms_cleared counts fully cleared rooms; a forced walk-through
    # skips the encounter, so nothing is cleared yet.
    assert g.rooms_cleared == 0
    for _ in range(300):
        g.step()
        if g.transition_phase is None:
            break
    assert g.transition_phase is None
    assert g.room_index == neighbor
    # Re-entered through the opposite side of the same wall gap.
    entry_side = OPP[door.side]
    entry_door = next(d for d in g.arena.doors if d.side == entry_side)
    l, t, r, b = g.arena.play
    x, y = g.player.pos
    assert l <= x <= r and t <= y <= b
    if entry_side == "left":
        assert x < l + 120 and abs(y - entry_door.center) < 1.0
    elif entry_side == "right":
        assert x > r - 120 and abs(y - entry_door.center) < 1.0
    elif entry_side == "top":
        assert y < t + 120 and abs(x - entry_door.center) < 1.0
    else:
        assert y > b - 120 and abs(x - entry_door.center) < 1.0
    # Fresh room state: no entities, new director, doors locked again.
    assert not g.enemies and not g.portals and not g.pickups
    kind = g.dungeon.kind(g.room_index)
    if kind == "shop":
        assert g.waves.shop_room and g.waves.plan is None
    else:
        assert g.waves.plan is not None
    assert not g.waves.door_opened
    assert all(not d.open for d in g.arena.doors)


def test_transition_fade_pauses_sim():
    g = run_game(rooms=5)
    _force_walkthrough(g, g.arena.doors[0])
    g.step()
    assert g.transition_phase == "out"
    time_before = g.stats["time"]
    for _ in range(5):
        g.step()
    # Entity sim is paused during the fade: the run clock does not move.
    assert g.stats["time"] == time_before


# --- boss room ---------------------------------------------------------------------

def test_boss_room_walkthrough_wins():
    g = run_game(rooms=4)
    end = g.dungeon.end
    g._load_room(end, entry_side=None)
    assert g.waves.boss_room
    # The final hall: the Emberwright's cutscene owns the entrance and
    # the wave plan carries no orders — skipping the cutscene spawns
    # him at the anvil (core._spawn_final_boss).
    assert g.cutscene is not None
    g.cutscene.skip()
    g.step()
    assert g.cutscene is None
    ember = next((e for e in g.enemies
                  if getattr(e, "boss", False)), None)
    assert ember is not None, "the cutscene must spawn the final boss"
    assert ember.KIND == "emberwright"
    for e in g.enemies:  # the death sweep keys off `alive`, not hp
        e.hp = 0.0
        e.alive = False
    # The director was IDLE when the cutscene ended: wave 1 (empty)
    # starts on the next tick, the empty wave settles into CLEARING the
    # tick after, and then the wipe check opens the Ember Cache.
    g.step()            # death sweep; IDLE -> SPAWNING (empty wave)
    g.step()            # SPAWNING -> CLEARING
    g.step()            # CLEARING + wipe complete -> Ember Cache
    assert g.waves.cache_active
    rune = next(pk for pk in g.pickups if isinstance(pk, Rune))
    g.player.pos = rune.pos
    g.step()
    assert g.runes[rune.key] >= 1
    for _ in range(150):
        g.step()
        if g.waves.door_opened:
            break
    assert g.waves.door_opened
    _force_walkthrough(g, g.arena.doors[0])
    g.step()
    assert g.waves.victory
    # The test jumps straight to the boss room: only it is cleared.
    assert g.rooms_cleared == 1
    for _ in range(120):
        g.step()
        if g.state is State.END:
            break
    assert g.state is State.END


# --- rune stacking ---------------------------------------------------------------------

def test_rune_stacking_caps_at_three():
    g = make_game()
    for expected in (1, 2, 3, 3):
        pick_rune(g, Rune((600.0, 300.0), "edge"))
        assert g.runes["edge"] == expected


def test_rune_levels_scale_player_stats():
    g = make_game()
    base_speed = g.player._max_speed()
    base_cd = g.player.dodge_cooldown()
    g.runes["haste"] = 2
    assert g.player._max_speed() == pytest.approx(
        config.PLAYER_MAX_SPEED
        * (1.0 + 2.0 * (config.RUNE_HASTE_MOVE_MULT - 1.0)))
    g.runes["timing"] = 1
    assert g.player.dodge_cooldown() == pytest.approx(
        config.DODGE_COOLDOWN_TIMING_RUNE)
    g.runes["timing"] = 3
    assert g.player.dodge_cooldown() == pytest.approx(
        config.DODGE_COOLDOWN_TIMING_RUNE - 2 * config.RUNE_TIMING_STEP)
    assert base_cd == pytest.approx(config.DODGE_COOLDOWN)


# --- grading ---------------------------------------------------------------------------

def test_grade_run_scales_with_rooms():
    assert ui.grade_run({"time": 100.0, "hits_taken": 0}, 4) == "S"
    assert ui.grade_run({"time": 100.0, "hits_taken": 3}, 4) == "A"
    assert ui.grade_run({"time": 200.0, "hits_taken": 0}, 4) == "A"
    assert ui.grade_run({"time": 300.0, "hits_taken": 9}, 4) == "B"
    assert ui.grade_run({"time": 500.0, "hits_taken": 0}, 4) == "C"


# --- determinism ------------------------------------------------------------------------

def _run_hash(g):
    h = hashlib.sha256()
    h.update(repr((g.room_index, g.rooms_cleared,
                   g.dungeon.node(g.room_index).spec.seed)).encode())
    h.update(repr((g.player.pos, g.player.hp)).encode())
    h.update(repr((g.stats["time"], g.stats["coins"],
                   g.stats["kills"])).encode())
    return h.hexdigest()


def test_determinism_across_transition():
    def play():
        g = run_game(rooms=5, seed=19)
        _force_walkthrough(g, g.arena.doors[0])
        for _ in range(400):
            g.step()
        return _run_hash(g)
    assert play() == play()