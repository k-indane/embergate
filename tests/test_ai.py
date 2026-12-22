"""Enemy AI tests: GAME_DESIGN.md §6 and the §11 test-table rows for the
enemies unit. Covers movement bands, hold-fire, the charge wall-stop
punish, whiff-punish recover extension, attack tokens, the dodge rate
limit, stagger transitions, and the spawn portal flow.

Tests drive the FSM directly (decide(), forced states) where whole-game
timing would be fragile, and through game.step() where the tick order
itself is under test.
"""

from game import config
from game.entities import enemies as en
from game.entities.projectiles import Projectile
from game.mathx import vdist, vlength
from game.systems import combat
from helpers import make_game, step_until


def _force_state(e, state):
    """Put an enemy straight into a state, skipping SPAWN materialization."""
    e.state = state
    e.state_t = 0.0


def test_hexcaller_band_thresholds_exact():
    g = make_game()
    h = en.spawn_enemy(g, "hexcaller", (640.0, 360.0))
    _force_state(h, en.STRAFE)
    h._choose_movement(g, 430.0)   # > 420 -> APPROACH
    assert h.state == en.APPROACH
    h._choose_movement(g, 300.0)   # inside the engage band -> STRAFE
    assert h.state == en.STRAFE
    h._choose_movement(g, 210.0)   # < 220 on open ground -> RETREAT
    assert h.state == en.RETREAT
    h._choose_movement(g, 250.0)   # hysteresis: stays RETREAT below 300
    assert h.state == en.RETREAT
    h._choose_movement(g, 310.0)   # exits above 300
    assert h.state == en.STRAFE


def test_hexcaller_cornered_switches_to_strafe():
    g = make_game()
    h = en.spawn_enemy(g, "hexcaller", (45.0, 360.0))  # wall < 40 px away
    _force_state(h, en.STRAFE)
    h._choose_movement(g, 150.0)   # retreat band, but cornered
    assert h.state == en.STRAFE


def test_acolyte_and_stalker_bands():
    g = make_game()
    s = en.spawn_enemy(g, "stalker", (640.0, 360.0))
    _force_state(s, en.STRAFE)
    s._choose_movement(g, 300.0)   # > 260 -> APPROACH
    assert s.state == en.APPROACH
    s._choose_movement(g, 100.0)   # <= 260 -> STRAFE
    assert s.state == en.STRAFE

    a = en.spawn_enemy(g, "acolyte", (900.0, 360.0))
    _force_state(a, en.STRAFE)
    a.cds["slam"] = 1.0            # slam cooling
    a._choose_movement(g, 100.0)   # 70..150 band -> STRAFE
    assert a.state == en.STRAFE
    a._choose_movement(g, 200.0)   # > 150 -> APPROACH
    assert a.state == en.APPROACH
    a.cds["slam"] = 0.0            # slam ready -> close in
    a._choose_movement(g, 100.0)
    assert a.state == en.APPROACH


def test_hexcaller_hold_fire_pauses_windup_under_sixty_pct():
    g = make_game()
    g.player.pos = (200.0, 360.0)
    h = en.spawn_enemy(g, "hexcaller", (560.0, 360.0))  # dist 360, in band
    _force_state(h, en.STRAFE)
    h.decide(g)
    assert h.state == en.WINDUP
    assert h.attack == "orb"
    for _ in range(10):  # ~0.17 s -> ~30 % of the 0.55 s windup
        g.step()
    prog = h.state_t / h.windup_total
    assert 0.2 < prog < 0.6
    g.input.dodge = True
    g.step()
    frozen = h.state_t
    for _ in range(6):  # mid-dodge: i-frames on, progress still < 60 %
        g.step()
    assert h.state == en.WINDUP       # committed, never canceled (§6.5.1)
    assert h.state_t == frozen        # ... but the timer is held (§6.5.2)
    step_until(g, lambda g: len(g.projectiles) > 0, max_ticks=120)
    assert g.projectiles[0].owner == "enemy"


def test_hexcaller_hold_fire_delays_windup_start():
    g = make_game()
    g.player.pos = (200.0, 360.0)
    h = en.spawn_enemy(g, "hexcaller", (560.0, 360.0))
    _force_state(h, en.STRAFE)
    g.input.dodge = True
    g.step()                          # i-frames now active
    assert g.player.dodging
    h.decide(g)
    assert h.state != en.WINDUP       # no orb into a committed dodge
    assert h.hold_fire_t > 0.0        # start delayed, then re-evaluated


def test_hexcaller_orb_cooldown_is_the_doc_value():
    # §6.2 pins the orb cooldown at 1.8 s. The windup entry must bank
    # the doc value, not the base-class default.
    g = make_game()
    g.player.pos = (200.0, 360.0)
    h = en.spawn_enemy(g, "hexcaller", (560.0, 360.0))  # dist 360, in band
    _force_state(h, en.STRAFE)
    h.decide(g)
    assert h.state == en.WINDUP
    assert abs(h.cds["orb"] - config.HEX_ORB_COOLDOWN) < 1e-9
    assert config.HEX_ORB_COOLDOWN == 1.8  # the §6.2 table value


def test_acolyte_charge_wall_stop_self_stagger():
    g = make_game()
    g.player.pos = (640.0, 360.0)
    a = en.spawn_enemy(g, "acolyte", (120.0, 360.0))
    _force_state(a, en.ATTACK)
    a.attack = "charge"
    a.active_total = config.ACOL_CHARGE_TIME
    a.locked_dir = (-1.0, 0.0)        # committed dash into the left wall
    a.hit_done = False
    step_until(g, lambda g: a.state == en.RECOVER, max_ticks=60)
    assert a.state == en.RECOVER
    assert a.stagger_t > 0.0                          # self-stagger (§6.3)
    assert abs(a.recover_total - config.ACOL_CHARGE_WALL_RECOVER) < 1e-9
    assert a.pos[0] <= config.PLAY_LEFT + a.radius + 1.0   # stopped at wall


def test_stalker_lunge_dodged_through_extends_recover():
    g = make_game()
    g.player.pos = (200.0, 360.0)
    s = en.spawn_enemy(g, "stalker", (400.0, 360.0))
    _force_state(s, en.ATTACK)
    s.attack = "lunge"
    s.active_total = 0.10             # short committed window for the test
    s.locked_dir = (1.0, 0.0)         # dashes away from the player
    s.hit_done = False
    g.input.dodge = True
    g.step()
    assert g.player.dodging
    combat.damage_player(g, config.STALK_LUNGE_DAMAGE, kb_dir=(1.0, 0.0),
                        owner=s)
    assert g.stats["perfect_dodges"] == 1
    # Mid-swing punish banks into the recover the lunge is about to enter.
    assert abs(s.pending_punish - config.WHIFF_PUNISH_RECOVER) < 1e-9
    step_until(g, lambda g: s.state == en.RECOVER, max_ticks=60)
    expected = config.STALK_LUNGE_RECOVER + config.WHIFF_PUNISH_RECOVER
    assert abs(s.recover_total - expected) < 1e-9


def test_extend_recovery_routing():
    g = make_game()
    h = en.spawn_enemy(g, "hexcaller", (640.0, 360.0))
    # Mid-swing: banks into the upcoming recover.
    h.state = en.ATTACK
    h.extend_recovery(config.WHIFF_PUNISH_RECOVER)
    assert abs(h.pending_punish - 0.25) < 1e-9
    h._enter_recover(g, 0.20)
    assert abs(h.recover_total - 0.45) < 1e-9
    assert h.pending_punish == 0.0
    # Running recover: extends directly.
    h.state = en.RECOVER
    h.recover_total = 0.30
    h.extend_recovery(0.25)
    assert abs(h.recover_total - 0.55) < 1e-9
    # Idle after the attack: the next cooldown grows (§11).
    h.state = en.STRAFE
    h.last_attack = "orb"
    h.cds["orb"] = 0.5
    h.extend_recovery(0.25)
    assert abs(h.cds["orb"] - 0.75) < 1e-9


def test_attack_tokens_cap_two_windups():
    g = make_game()
    g.player.pos = (200.0, 360.0)
    spots = [(280.0, 360.0), (160.0, 300.0), (140.0, 420.0)]  # all < 130 px
    trio = [en.spawn_enemy(g, "stalker", p) for p in spots]
    for s in trio:
        _force_state(s, en.STRAFE)
    for s in trio:
        s.decide(g)
    winding = [s for s in trio if s.state == en.WINDUP]
    moving = [s for s in trio if s.state in (en.APPROACH, en.STRAFE,
                                             en.RETREAT)]
    assert len(winding) == 2          # the token cap holds
    assert len(moving) == 1
    p0 = moving[0].pos
    for _ in range(10):
        g.step()
    assert vdist(moving[0].pos, p0) > 1.0   # the third keeps moving


def test_dodge_rate_limit_two_per_window():
    g = make_game()
    g.player.pos = (200.0, 360.0)
    s = en.spawn_enemy(g, "stalker", (900.0, 360.0))
    _force_state(s, en.STRAFE)
    s.evade_chance = 1.0              # force the roll to succeed
    pr = Projectile(pos=(850.0, 360.0), vel=(300.0, 0.0), radius=5.0,
                    damage=1.0, knockback=0.0, owner="player", lifetime=2.0)
    g.projectiles.append(pr)          # 50 px away, closing: inside hop range
    evaded = 0
    for _ in range(3):
        s.state = en.STRAFE
        s.state_t = 0.0
        s.evade_cd = 0.0
        s.decide(g)
        if s.state == en.EVADE:
            evaded += 1
    assert evaded == 2                # third suppressed by the rate limit
    assert len(s.evade_times) == 2


def test_stagger_blocks_decide_and_flinches_movement():
    g = make_game()
    s = en.spawn_enemy(g, "stalker", (640.0, 360.0))
    _force_state(s, en.STRAFE)
    s.stagger_t = 0.3
    s.decide(g)
    assert s.state == en.STRAFE       # stagger blocks the transition
    g.step()
    assert s.state == en.FLINCH       # the movement tick converts to FLINCH
    assert s.flinch_t > 0.0


def test_spawn_portal_telegraphs_then_materializes():
    g = make_game()
    en.queue_spawn(g, "stalker", (640.0, 360.0))
    assert len(g.portals) == 1
    assert g.enemies == []
    portal_ticks = int(config.ENEMY_PORTAL_TIME / config.STEP) + 5
    step_until(g, lambda g: len(g.enemies) == 1, max_ticks=portal_ticks)
    assert len(g.enemies) == 1
    assert g.portals == []
    e = g.enemies[0]
    assert e.state == en.SPAWN        # materializing, cannot act yet
    for _ in range(int(config.ENEMY_SPAWN_TIME / config.STEP) - 4):
        g.step()
    assert e.state == en.SPAWN
    step_until(g, lambda g: e.state != en.SPAWN, max_ticks=30)
    assert e.state in (en.APPROACH, en.STRAFE, en.RETREAT)


def test_enemy_orb_knockback_reaches_player():
    g = make_game()
    g.player.pos = (640.0, 360.0)
    h = en.spawn_enemy(g, "hexcaller", (900.0, 360.0))
    pr = Projectile(pos=(600.0, 360.0), vel=(600.0, 0.0), radius=7.0,
                    damage=config.HEX_ORB_DAMAGE,
                    knockback=config.HEX_ORB_KB, owner="enemy",
                    lifetime=1.5, owner_ref=h)
    g.projectiles.append(pr)
    hp0 = g.player.hp
    step_until(g, lambda g: g.player.hp < hp0, max_ticks=10)
    assert g.player.hp == hp0 - config.HEX_ORB_DAMAGE
    assert vlength(g.player.kb) > 0.0