"""Weapon tests: combo timing, per-hit shapes, heavies, abilities.

Covers GAME_DESIGN.md §4 and the §11 verification table rows: combo timing,
hit shapes, per-hit distinctness, heavy effects, abilities, and the
swept-collision no-tunneling rule.
"""

import math

from game import config
from helpers import DummyTarget, make_game, step_until, switch_weapon


def test_repeater_combo_damage_sequence():
    g = make_game()
    d = DummyTarget((240.0, 360.0), hp=200.0)
    g.enemies.append(d)
    g.input.mouse = (600.0, 360.0)
    g.input.light = True
    g.step()
    step_until(g, lambda g: d.hp < 200.0, 30)
    assert abs(d.hp - 189.0) < 1e-6  # hit 1: 11
    g.input.light = True
    g.step()
    step_until(g, lambda g: d.hp < 189.0, 40)
    assert abs(d.hp - 177.0) < 1e-6  # hit 2: 12
    g.input.light = True
    g.step()
    step_until(g, lambda g: d.hp < 177.0, 60)
    assert abs(d.hp - 160.0) < 1e-6  # hit 3: 17
    # Hit 3 pierces the first target: the bolt is still flying after the hit.
    assert len(g.projectiles) >= 1


def test_combo_resets_outside_window():
    g = make_game()
    d = DummyTarget((240.0, 360.0), hp=200.0)
    g.enemies.append(d)
    g.input.mouse = (600.0, 360.0)
    g.input.light = True
    g.step()
    step_until(g, lambda g: d.hp < 200.0, 30)
    # Hit 1 ends ~0.14 s in; the chain window adds 0.45 s. Wait it out.
    for _ in range(50):
        g.step()
    assert g.player.atk.current is None
    hp_before = d.hp
    g.input.light = True
    g.step()
    assert g.player.atk.current is not None
    assert g.player.atk.current.hit_index == 0  # reset to hit 1
    step_until(g, lambda g: d.hp < hp_before, 30)
    assert abs(d.hp - (hp_before - 11.0)) < 1e-6


def test_buffered_early_press_chains():
    g = make_game()
    d = DummyTarget((240.0, 360.0), hp=200.0)
    g.enemies.append(d)
    g.input.mouse = (600.0, 360.0)
    g.input.light = True
    g.step()  # hit 1 windup starts (0.04 s)
    g.input.light = True  # early press during windup → buffered
    g.step()
    # The 0.25 s buffer carries the combo to hit 2 with no further press.
    step_until(g, lambda g: d.hp <= 177.0, 60)
    assert abs(d.hp - 177.0) < 1e-6


def test_sector_hits_each_enemy_once():
    switch_weapon(g := make_game(), 1)
    d1 = DummyTarget((250.0, 340.0), hp=100.0)
    d2 = DummyTarget((255.0, 380.0), hp=100.0)
    g.enemies.extend([d1, d2])
    g.input.mouse = (600.0, 360.0)
    g.input.light = True
    g.step()
    step_until(g, lambda g: d1.hp < 100.0, 30)
    # Stay inside the active window: a re-hit would show as extra damage.
    for _ in range(8):
        g.step()
    assert abs(d1.hp - 86.0) < 1e-6  # 14 once
    assert abs(d2.hp - 86.0) < 1e-6


def test_blade_hit_lunges_forward():
    g = make_game()
    switch_weapon(g, 1)
    g.input.mouse = (600.0, 360.0)
    x0 = g.player.pos[0]
    g.input.light = True
    g.step()
    step_until(g, lambda g: g.player.atk.current is not None
               and g.player.atk.current.hit_index == 0
               and g.player.atk.current.phase == "recover", 30)
    dx = g.player.pos[0] - x0
    # Lunge 46 px over 0.08 s active, quantized to ticks (~38-46 px).
    assert 30.0 <= dx <= 50.0


def test_blade_lunge_commits_and_locks_dodge():
    g = make_game()
    switch_weapon(g, 1)
    g.input.mouse = (600.0, 360.0)
    g.input.light = True
    g.step()
    step_until(g, lambda g: g.player.atk.current is not None
               and g.player.atk.current.phase == "active", 20)
    # During the lunge, dodge is committed (§4.2).
    g.input.dodge = True
    g.step()
    assert not g.player.dodging
    # After the lunge, dodge is available again.
    step_until(g, lambda g: not g.player.atk.dodge_locked(), 30)
    g.input.dodge = True
    g.step()
    assert g.player.dodging


def test_blade_heavy_aoe_and_cooldown():
    g = make_game()
    switch_weapon(g, 1)
    d1 = DummyTarget((250.0, 360.0), hp=100.0)  # inside the r84 ring
    d2 = DummyTarget((600.0, 360.0), hp=100.0)  # outside
    g.enemies.extend([d1, d2])
    g.input.mouse = (600.0, 360.0)
    g.input.heavy = True
    g.step()
    assert 2.4 < g.player.atk.heavy_cd[1] <= 2.5
    step_until(g, lambda g: d1.hp < 100.0, 60)
    assert abs(d1.hp - 70.0) < 1e-6  # 30 damage
    assert 0.10 < d1.stagger_t <= 0.20
    assert d2.hp == 100.0
    # Cooldown blocks an immediate re-fire.
    hp = d1.hp
    g.input.heavy = True
    for _ in range(10):
        g.step()
    assert d1.hp == hp
    # After the cooldown expires, the heavy fires again.
    for _ in range(150):
        g.step()
    g.input.heavy = True
    g.step()
    assert g.player.atk.current is not None
    assert g.player.atk.current.kind == "heavy"


def test_repeater_heavy_pierces_and_sunders():
    g = make_game()
    d1 = DummyTarget((400.0, 360.0), hp=200.0)
    d2 = DummyTarget((600.0, 360.0), hp=200.0)
    g.enemies.extend([d1, d2])
    g.input.mouse = (900.0, 360.0)
    g.input.heavy = True
    g.step()
    step_until(g, lambda g: d1.hp < 200.0, 60)
    step_until(g, lambda g: d2.hp < 200.0, 30)
    assert abs(d1.hp - 166.0) < 1e-6  # 34 each, beam pierces all
    assert abs(d2.hp - 166.0) < 1e-6
    assert d1.statuses.get("sunder", 0.0) > 0.0
    assert d2.statuses.get("sunder", 0.0) > 0.0


def test_mage_chain_lightning_targets():
    g = make_game()
    switch_weapon(g, 2)
    d1 = DummyTarget((300.0, 300.0), hp=100.0)  # 116.6 from player ≤ 180
    d2 = DummyTarget((400.0, 300.0), hp=100.0)  # 100 from d1 ≤ 140
    d3 = DummyTarget((500.0, 300.0), hp=100.0)  # 100 from d2
    d4 = DummyTarget((900.0, 300.0), hp=100.0)  # 400 from d3: out of range
    g.enemies.extend([d1, d2, d3, d4])
    g.input.mouse = (600.0, 360.0)  # hit 1 bolt flies along y=360, misses all
    g.input.light = True
    g.step()
    step_until(g, lambda g: g.player.atk.current is not None
               and g.player.atk.current.hit_index == 0
               and g.player.atk.current.phase == "recover", 20)
    g.input.light = True  # queue hit 2 (chain) inside the window
    step_until(g, lambda g: d1.hp < 100.0, 40)
    assert abs(d1.hp - 91.0) < 1e-6  # 9 per target, max 3
    assert abs(d2.hp - 91.0) < 1e-6
    assert abs(d3.hp - 91.0) < 1e-6
    assert d4.hp == 100.0


def test_mage_flame_burst_delayed():
    g = make_game()
    switch_weapon(g, 2)
    d = DummyTarget((350.0, 250.0), hp=100.0)
    g.enemies.append(d)
    g.input.mouse = (380.0, 300.0)  # zone point, 189.7 from player ≤ 240
    g.input.light = True
    g.step()  # hit 1: bolt, misses the dummy
    step_until(g, lambda g: g.player.atk.current is not None
               and g.player.atk.current.hit_index == 0
               and g.player.atk.current.phase == "recover", 20)
    g.input.light = True  # hit 2: chain finds no target in the 180 scan
    step_until(g, lambda g: g.player.atk.current is not None
               and g.player.atk.current.hit_index == 1
               and g.player.atk.current.phase == "recover", 40)
    g.input.light = True  # hit 3: flame burst
    step_until(g, lambda g: len(g.zones) > 0, 40)
    z = g.zones[0]
    assert z["kind"] == "flame"
    assert abs(z["pos"][0] - 380.0) < 1.0
    assert abs(z["pos"][1] - 300.0) < 1.0
    assert d.hp == 100.0  # 0.25 s delay has not elapsed
    step_until(g, lambda g: d.hp < 100.0, 40)
    assert abs(d.hp - 82.0) < 1e-6  # 18 on detonation
    assert d.statuses.get("burn") is not None


def test_mage_comet_impact_and_zone():
    g = make_game()
    switch_weapon(g, 2)
    d = DummyTarget((400.0, 360.0), hp=200.0)
    g.enemies.append(d)
    g.input.mouse = (420.0, 360.0)
    g.input.heavy = True
    g.step()
    step_until(g, lambda g: d.hp < 200.0, 60)
    assert abs(d.hp - 156.0) < 1e-6  # 44 impact
    assert d.stagger_t > 0.15
    zones = [z for z in g.zones if z["kind"] == "zone"]
    assert len(zones) == 1
    hp = d.hp
    step_until(g, lambda g: d.hp < hp, 60)
    assert abs(d.hp - (hp - 2.0)) < 1e-6  # residue tick: 2 per 0.5 s


def test_mage_blink_teleports_clamped():
    g = make_game()
    switch_weapon(g, 2)
    g.input.mouse = (1000.0, 360.0)  # 800 away; clamped to 260
    g.input.ability = True
    g.step()
    step_until(g, lambda g: abs(g.player.pos[0] - 460.0) < 1.0, 30)
    assert abs(g.player.pos[0] - 460.0) < 1.0
    assert abs(g.player.pos[1] - 360.0) < 1.0
    assert 3.3 < g.player.atk.ability_cd[2] < 3.5


def test_repeater_fan_fires_five_bolts():
    g = make_game()
    g.input.mouse = (600.0, 360.0)
    g.input.ability = True
    g.step()
    assert len(g.projectiles) == 5
    angs = sorted(math.atan2(p.vel[1], p.vel[0]) for p in g.projectiles)
    assert abs(angs[0] - math.radians(-22)) < 1e-6
    assert abs(angs[-1] - math.radians(22)) < 1e-6
    assert 5.3 < g.player.atk.ability_cd[0] < 5.5


def test_dash_slash_damage_and_travel():
    g = make_game()
    switch_weapon(g, 1)
    d = DummyTarget((330.0, 360.0), hp=100.0)  # along the dash path
    g.enemies.append(d)
    g.input.mouse = (600.0, 360.0)
    x0 = g.player.pos[0]
    g.input.ability = True
    g.step()
    step_until(g, lambda g: d.hp < 100.0, 30)
    assert abs(d.hp - 78.0) < 1e-6  # 22
    step_until(g, lambda g: g.player.atk.current is None, 30)
    dx = g.player.pos[0] - x0
    assert 120.0 <= dx <= 175.0  # ~160 px over 0.14 s, tick-quantized
    assert 4.0 < g.player.atk.ability_cd[1] < 4.5


def test_damage_pipeline_multiplicative():
    g = make_game()
    switch_weapon(g, 1)
    d = DummyTarget((260.0, 360.0), hp=500.0)
    g.enemies.append(d)
    g.input.mouse = (600.0, 360.0)
    g.player.riposte_t = config.RIPOSTE_DURATION
    d.statuses["sunder"] = 3.0
    g.runes["edge"] = True
    g.input.light = True
    g.step()
    step_until(g, lambda g: d.hp < 500.0, 30)
    # §4 pipeline: base × riposte 1.30 × sunder 1.25 × rune 1.20.
    expected = 14.0 * 1.30 * 1.25 * 1.20
    assert abs(d.hp - (500.0 - expected)) < 1e-6
    assert g.player.riposte_t == 0.0  # consumed on landing


def test_projectile_dies_on_wall():
    g = make_game()
    g.player.pos = (1150.0, 360.0)
    g.input.mouse = (1230.0, 360.0)
    g.input.light = True
    g.step()
    step_until(g, lambda g: len(g.projectiles) > 0, 30)  # windup 0.04 s
    n = step_until(g, lambda g: len(g.projectiles) == 0, 60)
    # Wall at x=1240 kills ~5 ticks after spawn; lifetime alone ~41.
    assert 1 <= n <= 10


def test_projectile_dies_on_pillar_before_wall():
    g = make_game()
    g.player.pos = (300.0, 110.0)  # pillar P2 (1170, 110) sits on the path
    g.input.mouse = (1000.0, 110.0)
    g.input.heavy = True
    g.step()
    step_until(g, lambda g: len(g.projectiles) > 0, 60)  # windup 0.35 s
    n = step_until(g, lambda g: len(g.projectiles) == 0, 120)
    # Beam: pillar block ~41 ticks after spawn; wall alone ~46; lifetime ~63.
    assert 35 < n < 44


def test_fast_projectile_swept_hits_small_target():
    # Beam travels 20 px/tick; the r3 dummy gives an 8 px hit window.
    # At offset 9 the discrete positions step over the window, so only
    # swept (segment) collision connects. §10.4 no-tunneling rule.
    for off in (0.0, 9.0):
        g = make_game()
        g.player.pos = (200.0 + off, 360.0)
        d = DummyTarget((700.0, 360.0), radius=3.0, hp=100.0)
        g.enemies.append(d)
        g.input.mouse = (900.0, 360.0)
        g.input.heavy = True
        g.step()
        step_until(g, lambda g: d.hp < 100.0, 90)
        assert d.hp < 100.0, f"tunneled at offset {off}"
        assert abs(d.hp - 66.0) < 1e-6  # 34