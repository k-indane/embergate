"""Encounter generation + elite/boss mechanics (docs/PLAN_FULL_GAME.md §3).

Covers: budget growth, wave split, composition shift, elite rolls,
boss plan shape, determinism, and the application funnels
(apply_elite, portal elite flag, Warden scaling/enrage, owner dmg_mult
in damage_player).
"""

import random

import pytest

from game import config
from game.data_shapes import SpawnOrder
from game.entities.enemies import (ENEMY_TYPES, Warden, apply_elite,
                                   queue_spawn, spawn_enemy,
                                   update_portals)
from game.settings import RunSettings
from game.systems import combat
from game.systems.encounters import (ROOM_KINDS, boss_plan,
                                     composition_weights, room_budget,
                                     room_plan)

from helpers import make_game

POINTS = tuple((200.0 + 150.0 * i, 300.0) for i in range(5))


def settings(**over):
    s = RunSettings()
    for k, v in over.items():
        setattr(s, k, v)
    return s


# --- budget and wave shape ----------------------------------------------------

def test_budget_grows_with_room_index():
    s = settings(enemies_room1=4, enemies_per_room=0.8)
    rng = random.Random(1)
    b0 = room_budget(s, 0, rng)
    b4 = room_budget(s, 4, rng)
    assert abs(b0 - 4) <= 1
    assert abs(b4 - round(4 + 0.8 * 4)) <= 1
    assert b4 > b0 - 1  # growth direction (jitter can tie adjacent rooms)


def test_budget_floor_and_jitter():
    s = settings(enemies_room1=2, enemies_per_room=0.0)
    rng = random.Random(5)
    for _ in range(20):
        assert room_budget(s, 0, rng) >= 2


def test_wave_split_sums_to_budget():
    s = settings(enemies_room1=5, enemies_per_room=0.0, waves_per_room=2)
    rng = random.Random(3)
    plan = room_plan(s, 0, POINTS, rng)
    assert len(plan) == 2
    total = sum(len(w) for w in plan)
    assert abs(total - room_budget(s, 0, random.Random(3))) <= 0
    # near-equal split: big waves first
    assert len(plan[0]) >= len(plan[1])


def test_waves_per_room_slider():
    for n in (1, 2, 3):
        s = settings(waves_per_room=n, enemies_room1=6)
        plan = room_plan(s, 0, POINTS, random.Random(11))
        assert len(plan) == n
        assert all(len(w) > 0 for w in plan)


def test_orders_well_formed():
    s = settings()
    plan = room_plan(s, 2, POINTS, random.Random(7))
    for wave in plan:
        delays = [o.delay for o in wave]
        assert delays == sorted(delays)  # staggered, not random
        for o in wave:
            assert isinstance(o, SpawnOrder)
            assert o.kind in ROOM_KINDS
            assert o.point in POINTS


# --- composition ----------------------------------------------------------------

def test_composition_shifts_with_depth():
    early = composition_weights(0)
    late = composition_weights(6)
    assert early["stalker"] > late["stalker"]
    assert late["hexcaller"] > early["hexcaller"]
    assert late["acolyte"] > early["acolyte"]


# --- elites ---------------------------------------------------------------------

def test_elite_roll_respects_chance_and_room():
    s = settings(elite_chance=1.0, enemies_room1=6)
    plan0 = room_plan(s, 0, POINTS, random.Random(2))
    assert all(not o.elite for w in plan0 for o in w)  # room 1: never
    plan2 = room_plan(s, 2, POINTS, random.Random(2))
    assert all(o.elite for w in plan2 for o in w)      # room 3: always
    s0 = settings(elite_chance=0.0, enemies_room1=6)
    plan = room_plan(s0, 3, POINTS, random.Random(2))
    assert all(not o.elite for w in plan for o in w)


def test_apply_elite_scaling():
    g = make_game()
    e = spawn_enemy(g, "stalker", (400.0, 300.0))
    base_hp, base_r = e.hp, e.radius
    apply_elite(e)
    assert e.elite
    assert e.hp == pytest.approx(base_hp * config.ELITE_HP_MULT)
    assert e.radius == pytest.approx(base_r * config.ELITE_SIZE_MULT)
    assert e.dmg_mult == pytest.approx(config.ELITE_DMG_MULT)
    assert e.speed_mult == pytest.approx(config.ELITE_SPEED_MULT)


def test_portal_elite_materializes():
    g = make_game()
    queue_spawn(g, "acolyte", (500.0, 300.0), delay=0.0, elite=True)
    update_portals(g, 99.0)  # blow through the telegraph
    assert len(g.enemies) == 1
    assert g.enemies[0].elite
    assert g.enemies[0].dmg_mult == pytest.approx(config.ELITE_DMG_MULT)


def test_elite_damage_flows_through_owner():
    g = make_game()
    g.player.hp = 50.0
    e = spawn_enemy(g, "stalker", (400.0, 300.0))
    apply_elite(e)
    combat.damage_player(g, 10.0, owner=e)
    assert g.player.hp == pytest.approx(
        50.0 - 10.0 * config.ELITE_DMG_MULT, abs=0.01)


def test_plain_owner_unaffected():
    g = make_game()
    g.player.hp = 50.0
    class Owner:
        pass
    combat.damage_player(g, 10.0, owner=Owner())
    assert g.player.hp == pytest.approx(40.0, abs=0.01)


# --- the Warden ------------------------------------------------------------------

def test_warden_registered_and_scaled():
    g = make_game()
    assert ENEMY_TYPES["warden"] is Warden
    g.settings.boss_power = 1.2
    w = spawn_enemy(g, "warden", (640.0, 360.0))
    expected = (config.ACOL_HP * 1.0  # status_mult neutral at defaults
                * config.WARDEN_HP_MULT * 1.2)
    assert w.hp == pytest.approx(expected)
    assert w.max_hp == pytest.approx(expected)
    assert w.radius == pytest.approx(config.ACOL_RADIUS
                                     * config.WARDEN_SIZE_MULT)
    assert w.boss
    assert not w.enraged
    assert w.dmg_mult == pytest.approx(config.WARDEN_DMG_MULT * 1.2)


def test_warden_boss_power_scales():
    g = make_game()
    g.settings.boss_power = 2.5
    w = spawn_enemy(g, "warden", (640.0, 360.0))
    assert w.hp == pytest.approx(config.ACOL_HP * config.WARDEN_HP_MULT
                                 * 2.5)
    assert w.dmg_mult == pytest.approx(config.WARDEN_DMG_MULT * 2.5)


def test_warden_enrage_phase():
    g = make_game()
    w = spawn_enemy(g, "warden", (640.0, 360.0))
    dmg_before, spd_before = w.dmg_mult, w.speed_mult
    w.hp = w.max_hp * 0.4  # below the 50% threshold
    w.update(g, 1.0 / 60.0)
    assert w.enraged
    assert w.dmg_mult == pytest.approx(dmg_before * config.WARDEN_ENRAGE_DMG)
    assert w.speed_mult == pytest.approx(spd_before * config.WARDEN_ENRAGE_SPEED)
    assert w.color == config.WARDEN_ENRAGE_COLOR
    # enrage fires once
    w.update(g, 1.0 / 60.0)
    assert w.dmg_mult == pytest.approx(dmg_before * config.WARDEN_ENRAGE_DMG)


def test_warden_damage_uses_dmg_mult():
    g = make_game()
    g.player.hp = 500.0  # survive the hit
    w = spawn_enemy(g, "warden", (640.0, 360.0))
    combat.damage_player(g, 10.0, owner=w)
    assert g.player.hp == pytest.approx(
        500.0 - 10.0 * w.dmg_mult, abs=0.01)


# --- boss plan --------------------------------------------------------------------

def test_boss_plan_shape():
    s = settings(enemies_room1=4)
    plan = boss_plan(s, POINTS, random.Random(9))
    assert len(plan) == 1
    wave = plan[0]
    wardens = [o for o in wave if o.kind == "warden"]
    assert len(wardens) == 1
    assert wardens[0].delay == 0.0  # the Warden enters first
    adds = [o for o in wave if o.kind != "warden"]
    assert len(adds) == 2  # enemies_room1 * 0.5, floor 2
    boss_pool = composition_weights(0, is_boss=True)
    assert all(o.kind in boss_pool for o in adds)
    assert not any(o.elite for o in wave)  # the boss IS the elite event


def test_boss_plan_determinism():
    s = settings()
    a = boss_plan(s, POINTS, random.Random(4))
    b = boss_plan(s, POINTS, random.Random(4))
    assert a == b


def test_room_plan_determinism():
    s = settings()
    a = room_plan(s, 2, POINTS, random.Random(8))
    b = room_plan(s, 2, POINTS, random.Random(8))
    assert a == b