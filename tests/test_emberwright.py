"""The Emberwright — the final boss of room 20 (2026-12-21 operator
addendum). Covers the contract the user asked for: a unique boss harder
than any boss before, three acts, seven moves, a detailed chassis, a
spoken intro cutscene with dialogue against the player character, and a
lot of HP for a long fight.

The easy-settings autopilot gate (test_bot.py) proves the loop end to
end; these tests pin the boss's own contract in isolation: HP scaling
vs the Warden, phase transitions, every move, the shard-call cap, the
death collapse, and the cutscene's fixed schedule + both speakers.
"""

import math

import pytest

from game import config
from game.core import Game, State
from game.entities import enemies as en
from game.entities.enemies import ENEMY_TYPES, Emberwright, spawn_enemy
from game.mathx import vdist
from game.settings import RunSettings
from game.systems import combat
from game.systems import cutscene as cutscene_mod

from helpers import make_game, step_until


def _spawn_boss(g, pos=(640.0, 300.0), phase=1):
    e = spawn_enemy(g, "emberwright", pos)
    e.phase = phase
    if phase >= 3:
        e.color = config.EMBERWRIGHT_PHASE3_COLOR
    return e


# --- registration + chassis contract --------------------------------------

def test_emberwright_is_registered_and_unique():
    assert ENEMY_TYPES["emberwright"] is Emberwright
    assert Emberwright.KIND == "emberwright"
    # a final boss reads as one on the HUD bar
    assert Emberwright.BAR_NAME == "THE EMBERWRIGHT"
    assert Emberwright.bar_color == config.EMBERWRIGHT_COLOR
    assert len(Emberwright.PHASE_MARKS) == 2
    # the volley is parryable (the run's ricochet mechanic answers it)
    assert Emberwright.RICOCHET_PROJECTILES is True
    assert Emberwright.VOICE == "voice_emberwright"
    assert len(Emberwright.TAUNTS) >= 3
    # an instance carries the boss flag the HUD boss bar keys off
    g = make_game()
    assert _spawn_boss(g).boss is True


def test_final_boss_has_far_more_hp_than_the_warden():
    """The user asked for a boss with a lot of health — a decently long
    fight, harder than any boss before. At equal settings the Emberwright
    must out-HP the Warden by a wide margin."""
    g = make_game()
    w = spawn_enemy(g, "warden", (400.0, 300.0))
    e = _spawn_boss(g, (800.0, 300.0))
    assert e.hp > w.hp * 1.4
    assert e.max_hp == pytest.approx(e.hp)
    # and it scales with the boss_power slider like any boss
    g2 = make_game()
    s = RunSettings()
    s.boss_power = 2.0
    g2.settings = s
    e2 = _spawn_boss(g2)
    assert e2.hp > e.hp


def test_boss_scales_with_room_depth_and_settings():
    g = make_game()
    e = _spawn_boss(g)
    base = e.hp
    # a deeper room (higher difficulty ramp) -> more HP
    g.room_index = 10
    e2 = _spawn_boss(g)
    assert e2.hp > base


# --- phase transitions (the three acts) ------------------------------------

def test_phase_two_at_sixty_six_percent():
    g = make_game()
    e = _spawn_boss(g)
    e.hp = e.max_hp * (config.EMBERWRIGHT_PHASE2_AT + 0.05)
    e.update(g, config.STEP)
    assert e.phase == 1  # not yet
    e.hp = e.max_hp * config.EMBERWRIGHT_PHASE2_AT
    e.update(g, config.STEP)
    assert e.phase == 2
    # the act break speaks a line and shifts the accent
    assert e.taunt_line in e.PHASE_LINES[2]
    assert e.taunt_left > 0.0


def test_phase_three_at_thirty_three_percent_is_white_hot():
    g = make_game()
    e = _spawn_boss(g, phase=2)
    e.hp = e.max_hp * config.EMBERWRIGHT_PHASE3_AT
    e.update(g, config.STEP)
    assert e.phase == 3
    assert e.color == config.EMBERWRIGHT_PHASE3_COLOR
    assert e.taunt_line in e.PHASE_LINES[3]
    # the last act moves faster
    assert e.speed_mult > 1.0


def test_the_making_triggers_below_fifteen_percent():
    g = make_game()
    e = _spawn_boss(g, phase=3)
    e.hp = e.max_hp * (config.EMBERWRIGHT_MAKING_AT + 0.05)
    e.update(g, config.STEP)
    assert not e.making
    e.hp = e.max_hp * config.EMBERWRIGHT_MAKING_AT
    e.update(g, config.STEP)
    assert e.making
    assert e._chain  # the hammer can fall twice


# --- move 1: anvil slam -----------------------------------------------------

def test_anvil_slam_hits_the_player_in_the_sector():
    g = make_game()
    g.player.pos = (640.0, 380.0)  # right in front, inside the arc
    e = _spawn_boss(g, (640.0, 300.0))
    e.facing = math.pi / 2.0  # face +y (toward the player)
    e.locked_dir = (0.0, 1.0)
    e.state = en.WINDUP
    e.attack = "slam"
    e.windup_total = config.EMBERWRIGHT_SLAM_WINDUP
    e.state_t = config.EMBERWRIGHT_SLAM_WINDUP - config.STEP
    hp0 = g.player.hp
    g.step()  # windup finishes -> ATTACK
    g.step()  # the slam lands
    assert g.player.hp < hp0


# --- move 2: gate-shard volley (parryable) ----------------------------------

def test_shard_volley_fires_a_parryable_fan():
    g = make_game()
    g.player.pos = (640.0, 300.0)
    e = _spawn_boss(g, (400.0, 300.0))
    e.state = en.WINDUP
    e.attack = "volley"
    e.windup_total = config.EMBERWRIGHT_SHARD_WINDUP
    e.state_t = config.EMBERWRIGHT_SHARD_WINDUP - config.STEP
    g.step()  # windup finishes -> _fire_volley
    shots = [pr for pr in g.projectiles if pr.owner == "enemy"]
    assert len(shots) == config.EMBERWRIGHT_SHARD_COUNT[0]  # phase 1 fan
    assert all(pr.ricochet for pr in shots)  # a dodge parries them back
    assert all(pr.owner_ref is e for pr in shots)


def test_shard_volley_grows_with_the_act():
    g = make_game()
    counts = []
    for phase in (1, 2, 3):
        g2 = make_game()
        g2.player.pos = (640.0, 300.0)
        e = _spawn_boss(g2, (400.0, 300.0), phase=phase)
        e.state = en.WINDUP
        e.attack = "volley"
        e.windup_total = config.EMBERWRIGHT_SHARD_WINDUP
        e.state_t = config.EMBERWRIGHT_SHARD_WINDUP - config.STEP
        g2.step()
        counts.append(len([pr for pr in g2.projectiles
                           if pr.owner == "enemy"]))
    assert counts == list(config.EMBERWRIGHT_SHARD_COUNT)


# --- move 3: temper strike (dash + fire trail + wall-stop punish) -----------

def test_temper_strike_dashes_and_leaves_a_fire_trail():
    g = make_game()
    g.player.pos = (900.0, 300.0)
    e = _spawn_boss(g, (500.0, 300.0))
    e.state = en.WINDUP
    e.attack = "strike"
    e.windup_total = config.EMBERWRIGHT_STRIKE_WINDUP
    e.state_t = config.EMBERWRIGHT_STRIKE_WINDUP - config.STEP
    g.step()  # windup finishes -> ATTACK: the dash commits
    assert e.state == en.ATTACK
    start = e.pos
    for _ in range(10):
        g.step()
    # the dash moved him, and it trailed fire
    assert vdist(e.pos, start) > 40.0
    assert any(z["kind"] == "scorch" for z in g.zones)


def test_temper_strike_wall_stop_staggers():
    g = make_game()
    l, t, r, b = g.arena.play
    mid = (t + b) / 2.0
    g.player.pos = (r - 60.0, mid)
    e = _spawn_boss(g, (r - 260.0, mid))  # dashes into the right wall
    e.state = en.WINDUP
    e.attack = "strike"
    e.windup_total = config.EMBERWRIGHT_STRIKE_WINDUP
    e.state_t = config.EMBERWRIGHT_STRIKE_WINDUP - config.STEP
    g.step()  # dash commits
    step_until(g, lambda g: e.stagger_t > 0.0, max_ticks=120)
    assert e.stagger_t > 0.0  # the wall stop is the punish window


# --- move 4: forge nova (act 2, expanding ring) ------------------------------

def test_forge_nova_bands_the_room_and_hits_once():
    g = make_game()
    g.player.pos = (840.0, 300.0)  # 200 px out: inside the sweep
    e = _spawn_boss(g, (640.0, 300.0), phase=2)
    e.state = en.WINDUP
    e.attack = "nova"
    e.windup_total = config.EMBERWRIGHT_NOVA_WINDUP
    e.state_t = config.EMBERWRIGHT_NOVA_WINDUP - config.STEP
    hp0 = g.player.hp
    g.step()  # windup finishes -> ATTACK: the crucible vents
    assert e.state == en.ATTACK
    step_until(g, lambda g: g.player.hp < hp0, max_ticks=120)
    assert g.player.hp < hp0
    assert e.nova_hit  # the band lands once per vent


def test_forge_nova_is_act_two_gated():
    g = make_game()
    g.player.pos = (840.0, 300.0)
    e = _spawn_boss(g, (640.0, 300.0), phase=1)  # act 1: no nova
    # nova is not offered in act 1 even at nova range
    e.cds = {k: 0.0 for k in e.cds}
    e.cds["slam"] = 5.0
    e.cds["volley"] = 5.0
    e.cds["strike"] = 5.0
    assert not e._try_attack(g, 200.0)


# --- move 5: shard call (act 2, capped summons) ------------------------------

def test_shard_call_gives_birth_to_sentinels():
    g = make_game()
    g.player.pos = (300.0, 300.0)
    e = _spawn_boss(g, (640.0, 300.0), phase=2)
    e.state = en.WINDUP
    e.attack = "summon"
    e.windup_total = 0.60
    e.state_t = 0.60 - config.STEP
    g.step()  # windup finishes -> _call_shards
    assert len(g.portals) == config.EMBERWRIGHT_SUMMON_COUNT
    assert all(p.kind == "shardling" for p in g.portals)


def test_shard_call_respects_the_alive_cap():
    g = make_game()
    g.player.pos = (300.0, 300.0)
    e = _spawn_boss(g, (640.0, 300.0), phase=2)
    # fill the cap with shard sentinels already on the floor
    for i in range(config.EMBERWRIGHT_SUMMON_ALIVE_CAP):
        spawn_enemy(g, "shardling", (300.0 + 40.0 * i, 500.0))
    e.state = en.WINDUP
    e.attack = "summon"
    e.windup_total = 0.60
    e.state_t = 0.60 - config.STEP
    g.step()
    assert not g.portals  # the duel stays a duel: no room for more


# --- move 6: meteor forge (act 3, telegraphed impacts + ember pools) ---------

def test_meteor_forge_rains_and_leaves_ember_pools():
    g = make_game()
    g.player.pos = (640.0, 300.0)
    e = _spawn_boss(g, (400.0, 300.0), phase=3)
    e.state = en.WINDUP
    e.attack = "meteor"
    e.windup_total = config.EMBERWRIGHT_METEOR_WINDUP
    e.state_t = config.EMBERWRIGHT_METEOR_WINDUP - config.STEP
    g.step()  # windup finishes -> _rain_meteors
    mets = [z for z in g.zones if z["kind"] == "meteor"]
    assert len(mets) == config.EMBERWRIGHT_METEOR_COUNT
    # run the fuses out: impacts land, ember pools remain
    step_until(g, lambda g: not any(z["kind"] == "meteor"
                                    for z in g.zones), max_ticks=400)
    assert any(z["kind"] == "scorch" for z in g.zones)


def test_meteor_impact_damages_the_runner():
    g = make_game()
    g.player.pos = (640.0, 300.0)
    e = _spawn_boss(g, (400.0, 300.0), phase=3)
    e._rain_meteors(g)
    mets = [z for z in g.zones if z["kind"] == "meteor"]
    # force one impact right on the runner for a deterministic hit
    mets[0]["pos"] = g.player.pos
    mets[0]["delay"] = config.STEP
    hp0 = g.player.hp
    hits0 = g.stats["hits_taken"]
    g.step()
    assert g.player.hp < hp0
    assert g.stats["hits_taken"] > hits0


def test_meteor_forge_is_act_three_gated():
    g = make_game()
    g.player.pos = (640.0, 300.0)
    e = _spawn_boss(g, (400.0, 300.0), phase=2)  # act 2: no meteors
    e.cds = {k: 0.0 for k in e.cds}
    e.cds["slam"] = 5.0
    e.cds["volley"] = 5.0
    e.cds["nova"] = 5.0
    e.cds["strike"] = 5.0
    e.cds["summon"] = 5.0
    # force the meteor roll to succeed; act 2 must still refuse
    real_rng = g.rng
    g.rng = _FixedRandom(0.0)
    try:
        assert not e._try_attack(g, 200.0)
    finally:
        g.rng = real_rng


# --- death: his gates collapse with him --------------------------------------

def test_death_collapses_the_shard_sentinels():
    g = make_game()
    e = _spawn_boss(g)
    sh = spawn_enemy(g, "shardling", (500.0, 300.0))
    combat.hit_enemy(g, e, 99999.0, (1.0, 0.0))
    assert not e.alive
    # run out the kill hitstop; the death sweep performs the collapse
    step_until(g, lambda g: not any(x.alive for x in g.enemies),
               max_ticks=30)
    assert not sh.alive  # the sentinel fell with its smith


# --- the intro cutscene (dialogue against the player character) --------------

def _boss_room_game(rooms=4):
    g = Game(headless=True, seed=7, auto_waves=True)
    s = RunSettings()
    s.rooms = rooms
    g.start_run(settings=s)
    g._load_room(g.dungeon.end, entry_side=None)
    return g


def test_cutscene_owns_the_final_room_entrance():
    g = _boss_room_game()
    assert g.cutscene is not None
    assert g.cutscene.phase == "dark"
    # a non-final room has no cutscene
    g2 = _boss_room_game()
    g2._load_room(0, entry_side=None)
    assert g2.cutscene is None


def test_cutscene_script_has_both_speakers():
    """The user asked for dialogue with the player character: the smith
    speaks, and the runner answers (the silent protagonist's one line)."""
    speakers = {row[0] for row in cutscene_mod.BEATS}
    assert "EMBERWRIGHT" in speakers
    assert "RUNNER" in speakers
    assert all(row[1].strip() for row in cutscene_mod.BEATS)
    assert all(row[2] > 0.0 for row in cutscene_mod.BEATS)


def test_cutscene_freezes_the_sim_and_skip_spawns_the_boss():
    g = _boss_room_game()
    time0 = g.stats["time"]
    for _ in range(30):
        g.step()
    # the sim clock does not move while the smith is speaking
    assert g.stats["time"] == time0
    g.cutscene.skip()
    assert g.cutscene.done
    g.step()  # cutscene ends -> the Emberwright materializes
    assert g.cutscene is None
    ember = next((e for e in g.enemies if getattr(e, "boss", False)),
                 None)
    assert ember is not None
    assert ember.KIND == "emberwright"


def test_cutscene_completes_on_its_fixed_schedule():
    """No skip: the cutscene runs its whole script and ends by itself.
    Fixed schedule, no RNG — the beat count and durations are the
    contract. The ending tick spawns the Emberwright and detaches the
    cutscene, so hold the reference to read its totals."""
    g = _boss_room_game()
    cs = g.cutscene
    expected = (config.CUTSCENE_DARK_TIME
                + sum(row[2] for row in cutscene_mod.BEATS)
                + config.CUTSCENE_STRIKE_TIME
                + config.CUTSCENE_REVEAL_TIME)
    ticks = 0
    while g.cutscene is not None and ticks < int((expected + 5.0) * 60):
        g.step()
        ticks += 1
    assert cs.done
    # it ended on schedule (within a tick or two of the fixed total)
    assert abs(cs.total - expected) < 0.5
    # and the fight began: the Emberwright materialized at the anvil
    assert any(getattr(e, "boss", False) for e in g.enemies)


class _FixedRandom:
    """A random.Random stand-in that always returns the same value —
    forces a stochastic AI roll (the meteor roll) deterministically."""

    def __init__(self, value):
        self._v = float(value)

    def random(self):
        return self._v

    def uniform(self, a, b):
        return a + (b - a) * self._v

    def choice(self, seq):
        return seq[0]