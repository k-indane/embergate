"""Combat funnel tests: statuses, perfect dodge, hitstop, kills.

Covers GAME_DESIGN.md §5 (statuses), §3.3 (perfect dodge rewards), §8.1
(hitstop cap), and the §11 test-table rows for statuses and the damage
pipeline.
"""

from game import config
from game.systems import combat
from helpers import DummyTarget, make_game


def test_burn_three_ticks_nine_damage():
    g = make_game()
    d = DummyTarget((300.0, 360.0), hp=100.0)
    g.enemies.append(d)
    combat.apply_effects(d, ("burn",))
    for _ in range(200):  # 3.33 s > 3 s duration
        g.step()
    assert abs(d.hp - 91.0) < 1e-6


def test_burn_refresh_does_not_stack():
    g = make_game()
    d = DummyTarget((300.0, 360.0), hp=100.0)
    g.enemies.append(d)
    combat.apply_effects(d, ("burn",))
    for _ in range(90):  # 1.5 s: one tick landed
        g.step()
    assert abs(d.hp - 97.0) < 1e-6
    combat.apply_effects(d, ("burn",))  # refresh resets duration and timer
    for _ in range(200):
        g.step()
    # 1 + 3 ticks = 12 damage total.
    assert abs(d.hp - 88.0) < 1e-6


def test_sunder_amplifies_burn_tick():
    g = make_game()
    d = DummyTarget((300.0, 360.0), hp=100.0)
    g.enemies.append(d)
    d.statuses["sunder"] = 5.0
    combat.apply_effects(d, ("burn",))
    for _ in range(70):  # > 1 s: one tick at 3 × 1.25
        g.step()
    assert abs(d.hp - 96.25) < 1e-6


def test_stagger_sets_and_decays():
    g = make_game()
    d = DummyTarget((300.0, 360.0))
    g.enemies.append(d)
    combat.apply_effects(d, ("stagger:0.30",))
    assert abs(d.stagger_t - 0.30) < 1e-9
    for _ in range(24):  # 0.4 s
        g.step()
    assert d.stagger_t == 0.0


def test_perfect_dodge_rewards():
    g = make_game()
    owner = DummyTarget((500.0, 360.0))
    g.input.dodge = True
    g.step()
    p = g.player
    assert p.dodging
    p.dodge_cd = 0.30
    dealt = combat.damage_player(g, 12.0, kb_dir=(1.0, 0.0), owner=owner)
    assert dealt == 0.0
    assert p.hp == config.PLAYER_HP
    assert g.stats["perfect_dodges"] == 1
    assert abs(p.riposte_t - config.RIPOSTE_DURATION) < 1e-9
    assert abs(p.dodge_cd - (0.30 - config.RIPOSTE_CD_REFUND)) < 1e-9
    assert abs(owner.recovery_extension - config.WHIFF_PUNISH_RECOVER) < 1e-9
    assert g.slowmo_t > 0.0


def test_mercy_absorbs_without_reward():
    g = make_game()
    p = g.player
    p.hurt(10.0)
    assert p.mercy_t > 0.0
    owner = DummyTarget((500.0, 360.0))
    dealt = combat.damage_player(g, 12.0, owner=owner)
    assert dealt == 0.0  # mercy absorbed it
    assert g.stats["perfect_dodges"] == 0  # no reward outside a dodge
    assert p.riposte_t == 0.0
    assert owner.recovery_extension == 0.0


def test_player_damage_feedback():
    g = make_game()
    dealt = combat.damage_player(g, 12.0, kb_dir=(-1.0, 0.0))
    assert dealt == 12.0
    assert g.player.hp == config.PLAYER_HP - 12.0
    assert g.stats["hits_taken"] == 1
    assert g.freeze > 0.0  # hitstop fired


def test_hitstop_cap_and_freeze():
    g = make_game()
    g.add_hitstop(0.09)
    g.add_hitstop(0.09)
    assert g.freeze == config.HITSTOP_CAP  # stacking capped at 0.09
    g.add_hitstop(0.04)
    assert g.freeze == config.HITSTOP_CAP
    # Entities pause during the freeze; ticks still advance.
    g.input.move = (1.0, 0.0)
    x0 = g.player.pos[0]
    g.step()
    assert g.player.pos[0] == x0
    assert g.ticks == 1
    for _ in range(10):
        g.step()
    assert g.freeze == 0.0  # freeze drains


def test_kill_flow():
    g = make_game()
    d = DummyTarget((300.0, 360.0), hp=5.0)
    g.enemies.append(d)
    combat.hit_enemy(g, d, 14.0, (1.0, 0.0), 100.0, weapon="Ember Blade")
    assert not d.alive
    assert d.hp == 0.0
    assert g.stats["kills"] == 1
    assert g.stats["kills_by_weapon"]["Ember Blade"] == 1


def test_knockback_impulse():
    g = make_game()
    d = DummyTarget((300.0, 360.0))
    g.enemies.append(d)
    combat.hit_enemy(g, d, 1.0, (1.0, 0.0), 240.0)
    assert abs(d.kb[0] - 240.0) < 1e-6
    assert abs(d.kb[1]) < 1e-6


def test_circle_damage_radius():
    g = make_game()
    near = DummyTarget((330.0, 360.0), hp=100.0)  # 130 from center ≤ 150
    far = DummyTarget((600.0, 360.0), hp=100.0)  # 400 > 150
    g.enemies.extend([near, far])
    hits = combat.circle_damage(g, (200.0, 360.0), 150.0, 20.0)
    assert hits == 1
    assert near.hp == 80.0
    assert far.hp == 100.0