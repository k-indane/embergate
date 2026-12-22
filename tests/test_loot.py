"""Loot and run-completion tests (§7.3, §7.4, §11 rows): coin drops,
magnet pickup, hearts, the rune -> door -> walk-through sequence,
player death, and the grade table."""

from game import config
from game.core import State
from game.entities import enemies as en
from game.entities.pickups import Coin, Heart, Rune
from game.systems import combat
from game.systems import waves as waves_mod
from game.systems.ui import grade
from helpers import make_game, step_until


def test_coin_drops_per_kind():
    g = make_game()
    expected = {"stalker": (2, 1), "hexcaller": (3, 2), "acolyte": (4, 3)}
    for kind, (count, value) in expected.items():
        e = en.spawn_enemy(g, kind, (640.0, 200.0))
        combat.hit_enemy(g, e, 999.0, (1.0, 0.0))
        coins = [pk for pk in g.pickups if isinstance(pk, Coin)]
        assert len(coins) == count
        assert all(c.value == value for c in coins)
        g.pickups.clear()


def test_coin_magnet_pulls_and_collects():
    g = make_game()
    g.player.pos = (200.0, 360.0)
    g.pickups.append(Coin((280.0, 360.0), 1))  # 80 px: inside the 100 magnet
    step_until(g, lambda g: g.stats["coins"] == 1, max_ticks=120)
    assert g.pickups == []


def test_coin_is_guaranteed_when_player_flees():
    # Regression: the coin used to freeze once the player outran the
    # magnet radius, so walking over a coin then running never collected
    # it. A triggered coin now homes on the player's current position.
    g = make_game()
    g.player.pos = (200.0, 360.0)
    g.pickups.append(Coin((270.0, 360.0), 1))  # 70 px: inside the magnet
    g.input.move = (-1.0, 0.0)  # player runs left, away from the coin
    step_until(g, lambda g: g.stats["coins"] == 1, max_ticks=300)
    assert g.stats["coins"] == 1, "coin was never collected while fleeing"


def test_coin_closes_not_orbits_while_player_moves():
    # Orbit regression: acceleration homing made a triggered coin
    # overshoot and circle the player (it even left the arena) instead
    # of closing. A kinematic beeline coin must reach and collect the
    # moving player fast.
    g = make_game()
    g.player.pos = (400.0, 360.0)
    g.pickups.append(Coin((480.0, 360.0), 1))  # 80 px: inside the magnet
    g.input.move = (0.0, -1.0)  # player runs perpendicular to the coin
    step_until(g, lambda g: g.stats["coins"] == 1, max_ticks=45)
    assert g.stats["coins"] == 1, "coin orbited the player instead of collecting"


def test_heart_heals_and_caps():
    g = make_game()
    g.player.pos = (200.0, 360.0)
    g.player.hp = config.PLAYER_HP - config.HEART_HP - 5.0  # room for a heart
    g.pickups.append(Heart((200.0, 360.0)))
    g.step()
    assert g.player.hp == config.PLAYER_HP - 5.0  # healed, under the cap
    g.player.hp = config.PLAYER_HP - 5.0
    g.pickups.append(Heart((200.0, 360.0)))
    g.step()
    assert g.player.hp == float(config.PLAYER_HP)


def _jump_to_cache(g):
    w = g.waves
    w._start_wave(3)
    w.tranche_b_started = True
    w.batch = "b"
    w.orders = list(config.WAVE3_B)
    w.next_order = len(w.orders)
    w.wave_start = g.stats["time"]
    w.phase = waves_mod.PHASE_CLEARING


def test_rune_pick_then_door_opens():
    g = make_game(auto_waves=True)
    _jump_to_cache(g)
    g.step()  # the cache spawns three runes
    rune = next(pk for pk in g.pickups if isinstance(pk, Rune))
    g.player.pos = rune.pos  # walk over it
    g.step()
    assert g.runes[rune.key] == 1  # stacking levels: first pick = 1
    assert not g.arena.doors[0].open
    step_until(g, lambda g: g.arena.doors[0].open,
               max_ticks=120)  # 1.2 s delay
    assert g.waves.door_opened


def test_walk_through_door_ends_run():
    g = make_game(auto_waves=True)
    w = g.waves
    w.cache_active = True
    w.door_opened = True
    g.arena.doors[0].open = True
    g.player.pos = (1250.0, 360.0)
    step_until(g, lambda g: g.state is State.END, max_ticks=90)
    assert g.state is State.END
    assert w.victory


def test_player_death_ends_run():
    g = make_game(auto_waves=True)
    combat.damage_player(g, 250.0)  # no dodge, no owner: full damage
    assert not g.player.alive
    step_until(g, lambda g: g.state is State.END, max_ticks=90)
    assert g.state is State.END
    assert not g.waves.victory


def test_grade_thresholds():
    assert grade({"time": 200.0, "hits_taken": 1}) == "S"
    assert grade({"time": 210.0, "hits_taken": 2}) == "S"
    assert grade({"time": 210.1, "hits_taken": 0}) == "A"
    assert grade({"time": 300.0, "hits_taken": 5}) == "A"
    assert grade({"time": 300.1, "hits_taken": 0}) == "B"
    assert grade({"time": 420.0, "hits_taken": 9}) == "B"
    assert grade({"time": 420.1, "hits_taken": 0}) == "C"


def test_weapons_used_tracked():
    g = make_game()
    for i in range(3):
        g.player.atk.switch_to(i)
        # Wait out the raise AND the 0.25 s switch lockout: switch_to
        # silently no-ops while the lockout runs.
        step_until(g, lambda g: (g.player.atk.raise_t <= 0.0
                                 and g.player.atk.switch_lock <= 0.0), 60)
        g.input.light = True
        g.step()
    assert g.stats["weapons_used"] == {w.name for w in config.WEAPONS}