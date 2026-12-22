"""Roster expansion tests (FULL_GAME_DESIGN.md §9, operator ask
2026-12-21): ten distinct room enemies + the Warden boss + Shardling
offspring. Covers the contract per kind (signature mechanic fires),
the personality system (taunt pools, voice cues, caption lifecycle and
global cap), the composition curve, loot coverage, and headless render
paths for every new chassis + telegraph.
"""

import math
import random

import pytest

from game import config
from game.entities import enemies as en
from game.entities.enemies import ENEMY_TYPES, spawn_enemy
from game.entities.projectiles import Projectile
from game.mathx import vlength
from game.settings import RunSettings
from game.systems import combat
from game.systems.encounters import (ROOM_KINDS, composition_weights,
                                     room_plan)

from helpers import make_game, step_until

POINTS = tuple((200.0 + 150.0 * i, 300.0) for i in range(5))


# --- roster shape -----------------------------------------------------------

def test_roster_is_ten_distinct_room_kinds_plus_boss_and_offspring():
    assert len(ROOM_KINDS) == 10
    assert len(set(ROOM_KINDS)) == 10
    assert set(ROOM_KINDS) <= set(ENEMY_TYPES)
    # the kinds are actually distinct classes with distinct KIND names
    assert len({ENEMY_TYPES[k].KIND for k in ROOM_KINDS}) == 10
    # boss + offspring exist but never appear in room plans
    assert "warden" in ENEMY_TYPES and "shardling" in ENEMY_TYPES
    assert "warden" not in ROOM_KINDS and "shardling" not in ROOM_KINDS
    # the final boss (2026-12-21 addendum): room-20 exclusive, and the
    # run's ultimate check — harder than any boss before it
    assert "emberwright" in ENEMY_TYPES
    assert "emberwright" not in ROOM_KINDS


def test_every_kind_has_personality_and_voice():
    for kind in ROOM_KINDS + ("warden", "shardling", "emberwright"):
        cls = ENEMY_TYPES[kind]
        assert len(cls.TAUNTS) >= 3, f"{kind} needs a taunt pool"
        assert cls.VOICE, f"{kind} needs a voice cue"
        assert cls.VOICE.startswith("voice_")
    # pools are distinct per kind — no shared boilerplate
    pools = [ENEMY_TYPES[k].TAUNTS for k in ROOM_KINDS]
    assert len({tuple(p) for p in pools}) == len(pools)


def test_every_kind_drops_coins():
    for kind in ROOM_KINDS:
        count, value = config.LOOT_COINS[kind]
        assert count >= 1 and value >= 1


def test_composition_curve():
    # room 1 is the proven duel: only the original three
    w0 = composition_weights(0)
    for k in ROOM_KINDS:
        if k not in ("stalker", "hexcaller", "acolyte"):
            assert w0[k] == 0.0, f"{k} leaks into room 1"
    # every kind is reachable at depth
    w6 = composition_weights(6)
    assert all(w6[k] > 0.0 for k in ROOM_KINDS)
    # the demo contract still holds
    assert w0["stalker"] > w6["stalker"]
    assert w0["hexcaller"] < w6["hexcaller"]
    assert w0["acolyte"] < w6["acolyte"]
    # boss adds draw from a widened pool without boss/offspring
    wb = composition_weights(0, is_boss=True)
    assert "warden" not in wb and "shardling" not in wb
    assert "emberwright" not in wb
    assert len(wb) > 3


def test_room_plans_stay_within_the_roster():
    s = RunSettings()
    for room in range(6):
        plan = room_plan(s, room, POINTS, random.Random(room))
        for wave in plan:
            for o in wave:
                assert o.kind in ROOM_KINDS


# --- signature mechanics ------------------------------------------------------

def test_all_kinds_spawn_and_simulate_headless():
    g = make_game()
    for i, kind in enumerate(ROOM_KINDS):
        e = spawn_enemy(g, kind, (300.0 + 60.0 * i, 360.0))
        assert e.KIND == kind
    for _ in range(240):  # 4 s: bands, think ticks, attacks — no crash
        g.step()
    legal = (en.SPAWN, en.APPROACH, en.STRAFE, en.RETREAT, en.WINDUP,
             en.ATTACK, en.RECOVER, en.EVADE, en.FLINCH)
    for e in g.enemies:
        assert e.state in legal


def test_cinder_detonates_and_leaves_scorch():
    g = make_game()
    g.player.pos = (640.0, 360.0)
    c = spawn_enemy(g, "cinder", (676.0, 360.0))  # inside fuse range
    c.state = en.WINDUP
    c.attack = "fuse"
    c.windup_total = config.CINDER_FUSE_WINDUP
    c.state_t = config.CINDER_FUSE_WINDUP - config.STEP
    hp0 = g.player.hp
    g.step()
    assert not c.alive  # the fuse is a one-way trip
    assert g.player.hp < hp0  # caught in the blast
    assert any(z["kind"] == "scorch" for z in g.zones)


def test_cinder_death_still_detonates():
    g = make_game()
    g.player.pos = (640.0, 360.0)
    c = spawn_enemy(g, "cinder", (660.0, 360.0))
    combat.hit_enemy(g, c, 999.0, (1.0, 0.0))  # kill it point-blank
    assert not c.alive
    # the kill hitstop freezes the sim for a few ticks; run out the
    # freeze, then the death sweep fires the dead-man's switch
    step_until(g, lambda g: any(z["kind"] == "scorch" for z in g.zones),
               max_ticks=30)
    assert g.player.hp < config.PLAYER_HP  # the death blast landed
    assert any(z["kind"] == "scorch" for z in g.zones)


def test_scorch_ticks_are_quiet_dot_not_graded_hits():
    g = make_game()
    g.player.pos = (640.0, 360.0)
    g.zones.append({
        "kind": "scorch", "pos": (640.0, 360.0),
        "radius": config.CINDER_SCORCH_RADIUS,
        "life": 1.0, "total_life": 1.0,
        "tick_every": config.CINDER_SCORCH_TICK,
        "tick_dmg": config.CINDER_SCORCH_DAMAGE,
        "next": config.CINDER_SCORCH_TICK, "owner": None,
    })
    hp0 = g.player.hp
    hits0 = g.stats["hits_taken"]
    step_until(g, lambda g: g.player.hp < hp0, max_ticks=60)
    assert g.player.hp < hp0  # the pool bites
    assert g.stats["hits_taken"] == hits0  # but never grades as a hit


def test_bulwark_frontal_shield_cuts_flank_and_stagger_do_not():
    g = make_game()
    b = spawn_enemy(g, "bulwark", (640.0, 360.0))
    b.shield_dir = (-1.0, 0.0)  # plate faces the player at -x
    hp0 = b.hp
    # frontal: kb_dir points player->enemy (+x), shield_dir (-x): dot -1
    combat.hit_enemy(g, b, 40.0, (1.0, 0.0))
    assert hp0 - b.hp == pytest.approx(
        40.0 * (1.0 - config.BULWARK_SHIELD_REDUCTION))
    # flank/rear: kb_dir (-x) aligns with shield_dir: dot +1, full damage
    hp1 = b.hp
    combat.hit_enemy(g, b, 40.0, (-1.0, 0.0))
    assert hp1 - b.hp == pytest.approx(40.0)
    # stagger breaks the shield open
    combat.apply_effects(b, ("stagger:0.5",))
    b.update(g, config.STEP)
    assert not b.shielded
    assert b.shield_down_t > 0.0


def test_siphon_beam_drains_player_and_heals_itself():
    g = make_game()
    g.player.pos = (640.0, 360.0)
    s = spawn_enemy(g, "siphon", (900.0, 360.0))  # 260 px: engage band
    s.state = en.ATTACK
    s.attack = "drain"
    s.active_total = config.SIPHON_BEAM_TIME
    s.locked_dir = (-1.0, 0.0)  # beam points straight at the player
    s.facing = math.pi
    s._beam_next = 0.0
    s.hp = 10.0  # room to heal
    s._last_hp = s.hp
    hp0 = g.player.hp
    g.step()  # first beam tick lands
    assert g.player.hp < hp0
    assert s.hp > 10.0  # the leech healed


def test_splitter_divides_into_shardlings_that_do_not_divide():
    g = make_game()
    sp = spawn_enemy(g, "splitter", (640.0, 360.0))
    combat.hit_enemy(g, sp, 999.0, (1.0, 0.0))
    assert not sp.alive
    # run out the kill hitstop; the death sweep performs the mitosis
    step_until(g, lambda g: any(e.KIND == "shardling" for e in g.enemies),
               max_ticks=30)
    shards = [e for e in g.enemies if e.KIND == "shardling"]
    assert len(shards) == config.SPLIT_CHILDREN
    assert all(e.alive for e in shards)
    for sh in shards:
        combat.hit_enemy(g, sh, 999.0, (1.0, 0.0))
    step_until(g, lambda g: not any(e.alive for e in g.enemies),
               max_ticks=30)
    assert not [e for e in g.enemies
                if e.KIND == "shardling" and e.alive]  # no second gen


def test_hookline_hook_reels_the_player_toward_it():
    g = make_game()
    g.player.pos = (640.0, 360.0)
    h = spawn_enemy(g, "hookline", (900.0, 360.0))
    pr = Projectile(pos=(700.0, 360.0), vel=(-480.0, 0.0),
                    radius=config.HOOK_PROJ_RADIUS,
                    damage=config.HOOK_PROJ_DAMAGE,
                    knockback=config.HOOK_PULL_KB,
                    owner="enemy", lifetime=1.0, owner_ref=h, pull=True)
    g.projectiles.append(pr)
    hp0 = g.player.hp
    step_until(g, lambda g: g.player.hp < hp0, max_ticks=30)
    # the reel-in: the push points at the hookline (+x), not away
    assert g.player.kb[0] > 0.0


def test_deadbolt_shot_is_fast_and_parryable():
    g = make_game()
    g.player.pos = (640.0, 360.0)
    d = spawn_enemy(g, "deadbolt", (1000.0, 360.0))  # dist 360: in range
    d.state = en.WINDUP
    d.attack = "scope"
    d.windup_total = config.DEAD_SCOPE_WINDUP
    d.state_t = config.DEAD_SCOPE_WINDUP - config.STEP
    d.locked_dir = (-1.0, 0.0)
    g.step()
    shots = [pr for pr in g.projectiles if pr.owner == "enemy"]
    assert len(shots) == 1
    assert shots[0].ricochet  # a dodge parries it back
    assert vlength(shots[0].vel) == pytest.approx(config.DEAD_SHOT_SPEED)


def test_nexus_summons_and_respects_the_soft_cap():
    g = make_game()
    g.player.pos = (300.0, 360.0)
    n = spawn_enemy(g, "nexus", (900.0, 360.0))  # dist 600: chant allowed
    assert n._try_attack(g, 600.0)
    assert n.state == en.WINDUP and n.attack == "summon"
    # fill the floor to the soft cap: the chant must refuse now
    for i in range(config.SOFT_CAP_ALIVE):
        spawn_enemy(g, "stalker", (400.0 + 20.0 * i, 200.0))
    g.player.pos = (300.0, 100.0)
    n2 = spawn_enemy(g, "nexus", (900.0, 500.0))
    assert not n2._try_attack(g, 400.0)  # out of zap range, cap blocks


def test_nexus_chant_materializes_a_stalker():
    g = make_game()
    g.player.pos = (300.0, 360.0)
    n = spawn_enemy(g, "nexus", (900.0, 360.0))
    n._chant(g)
    assert len(g.portals) == 1
    assert g.portals[0].kind == "stalker"


# --- personality system -------------------------------------------------------

def test_taunt_captions_fire_and_expire():
    g = make_game()
    e = spawn_enemy(g, "hexcaller", (640.0, 360.0))
    e.state = en.STRAFE  # not SPAWN: captions allowed
    e.taunt_t = 0.01     # first greeting due immediately
    g.step()
    assert e.taunt_left > 0.0
    assert e.taunt_line in e.TAUNTS
    # expiry clears the line
    e.taunt_left = 0.01
    for _ in range(3):
        g.step()
    assert e.taunt_left <= 0.0
    assert e.taunt_line == ""


def test_taunt_global_cap_is_two():
    g = make_game()
    es = [spawn_enemy(g, kind, (400.0 + 80.0 * i, 360.0))
          for i, kind in enumerate(("stalker", "hexcaller", "acolyte"))]
    for e in es:
        e.state = en.STRAFE
        e.taunt_t = 0.0
    g.step()
    active = [e for e in es if e.taunt_left > 0.0]
    assert len(active) == config.TAUNT_MAX_ACTIVE


def test_taunt_rng_is_private_and_deterministic():
    # Two games with the same seed produce the same caption timing, and
    # the taunt draws never touch game.rng (simulation determinism).
    lines = []
    for _ in range(2):
        g = make_game()
        e = spawn_enemy(g, "stalker", (640.0, 360.0))
        e.state = en.STRAFE
        e.taunt_t = 0.0
        g.step()
        rng_state_before = g.rng.getstate()
        e._speak(g)  # a caption draw must not advance game.rng
        assert g.rng.getstate() == rng_state_before
        lines.append(e.taunt_line)
    assert lines[0] == lines[1]


# --- elite + render coverage ---------------------------------------------------

def test_elite_applies_to_new_kinds():
    g = make_game()
    for kind in ("cinder", "bulwark", "nexus"):
        e = spawn_enemy(g, kind, (400.0, 300.0))
        en.apply_elite(e)
        assert e.elite
        assert e.dmg_mult == pytest.approx(config.ELITE_DMG_MULT)
        assert e.speed_mult == pytest.approx(config.ELITE_SPEED_MULT)


def test_all_kinds_render_headless_with_captions():
    import pygame

    g = make_game()
    kinds = ROOM_KINDS + ("warden", "shardling", "emberwright")
    for i, kind in enumerate(kinds):
        e = spawn_enemy(g, kind, (150.0 + 95.0 * i, 360.0))
        e.state = en.STRAFE
        e.facing = 0.0
        if e.TAUNTS:  # caption bubbles draw in the same pass
            e.taunt_left = 1.0
            e.taunt_line = e.TAUNTS[0]
    for _ in range(3):
        g.render()
    pygame.quit()


def test_new_telegraph_shapes_render_headless():
    import pygame

    g = make_game()
    setups = [
        ("cinder", "fuse"), ("bulwark", "shove"), ("siphon", "drain"),
        ("splitter", "lash"), ("shardling", "nip"), ("hookline", "hook"),
        ("hookline", "bash"), ("deadbolt", "scope"), ("nexus", "summon"),
        ("nexus", "zap"),
        # The Emberwright's six windup telegraphs (2026-12-21 addendum)
        ("emberwright", "slam"), ("emberwright", "volley"),
        ("emberwright", "strike"), ("emberwright", "nova"),
        ("emberwright", "summon"), ("emberwright", "meteor"),
    ]
    for i, (kind, attack) in enumerate(setups):
        e = spawn_enemy(g, kind,
                        (150.0 + 105.0 * (i % 6), 180.0 + 120.0 * (i // 6)))
        e.state = en.WINDUP
        e.attack = attack
        e.windup_total = 0.5
        e.state_t = 0.25
        e.facing = 0.5
    g.render()
    pygame.quit()