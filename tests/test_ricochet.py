"""Dash-parry (orb ricochet) tests: GAME_DESIGN.md §3.3.

A dodge into a `ricochet`-flagged enemy projectile reflects it back at the
enemies instead of consuming it. The return direction reverses the orb's
travel and blends in the dodge direction; ranged enemies opt in per kind
via Enemy.RICOCHET_PROJECTILES (today only the Hexcaller).
"""

import math

from game import config
from game.entities.enemies import Enemy, Hexcaller, IronAcolyte, Stalker
from game.entities.projectiles import (PLAYER_TRACER, Projectile,
                                       ricochet_direction)
from game.mathx import vdot, vlength, vunit, vscale
from helpers import DummyTarget, make_game, step_until


def _parry_tick(g, orb_pos, orb_vel, dash, owner=None):
    """Place an enemy orb, start the dodge along `dash`, step once: tick 1
    has the dodging player and the arriving orb overlap. Returns the orb.

    Geometry: the player dashes 12 px/tick (720 px/s), the orb closes at
    ~6.3 px/tick (380 px/s); the start positions below put the swept
    segments inside the 21 px hit radius on the first tick.
    """
    orb = Projectile(pos=orb_pos, vel=orb_vel,
                     radius=config.HEX_ORB_RADIUS,
                     damage=config.HEX_ORB_DAMAGE,
                     knockback=config.HEX_ORB_KB, owner="enemy",
                     lifetime=config.HEX_ORB_LIFETIME,
                     owner_ref=owner, ricochet=True)
    g.projectiles.append(orb)
    g.player.pos = (640.0, 360.0)
    g.input.move = dash
    g.input.dodge = True
    g.step()
    return orb


# --- direction math (§3.3 parry vector) ---


def test_ricochet_direction_axis_dash_returns_180():
    """Dash along the travel axis (head-on or chasing) → full reversal."""
    for dash in ((1.0, 0.0), (-1.0, 0.0)):
        d = ricochet_direction((380.0, 0.0), dash)
        assert abs(d[0] + 1.0) < 1e-9
        assert abs(d[1]) < 1e-9


def test_ricochet_direction_cross_dash_tilts_toward_dash():
    """Perpendicular dash → reversal tilted atan(blend) toward the dash."""
    d = ricochet_direction((-380.0, 0.0), (0.0, 1.0))
    tilt = math.degrees(math.atan2(d[1], d[0]))
    assert d[0] > 0.0
    assert abs(tilt - math.degrees(math.atan(config.RICOCHET_DASH_BLEND))) < 1e-6
    assert tilt < 90.0  # never a full 90°


def test_ricochet_direction_unit_length():
    for vel, dash in (((380.0, 0.0), (0.0, 1.0)),
                      ((-123.0, 456.0), (0.3, -0.9)),
                      ((0.0, -380.0), (-1.0, 0.0))):
        assert abs(vlength(ricochet_direction(vel, dash)) - 1.0) < 1e-9


def test_ricochet_direction_never_sends_onward():
    """Blend < 1 ⇒ the parry vector always keeps a component along the
    reversal: the orb is never returned onward past the player."""
    for vel in ((380.0, 0.0), (0.0, -380.0), (-100.0, 240.0)):
        back = vscale(vunit(vel), -1.0)
        for dash in ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0),
                     (0.7071, 0.7071), (-0.3, 0.9)):
            assert vdot(ricochet_direction(vel, dash), back) > 0.0


# --- opt-in contract (§3.3: ranged kinds opt in) ---


def test_only_ranged_kinds_opt_in():
    assert Hexcaller.RICOCHET_PROJECTILES is True
    assert Enemy.RICOCHET_PROJECTILES is False
    assert IronAcolyte.RICOCHET_PROJECTILES is False
    assert Stalker.RICOCHET_PROJECTILES is False


def test_hexcaller_orb_is_flagged_ricochet():
    g = make_game()
    h = Hexcaller(g, (600.0, 360.0))
    g.enemies.append(h)
    h.locked_dir = (1.0, 0.0)
    h._fire_orb(g)
    orb = g.projectiles[-1]
    assert orb.ricochet is True
    assert orb.owner == "enemy"
    assert orb.owner_ref is h


# --- parry through the game loop ---


def test_parry_head_on_dash_returns_orb_180():
    """§3.3 example 1: an orb traveling right at the player, dashed into
    head-on, reflects straight back (180°)."""
    g = make_game()
    orb = _parry_tick(g, (620.0, 360.0), (380.0, 0.0), (-1.0, 0.0))
    assert orb.alive and orb in g.projectiles  # not consumed
    assert orb.owner == "player"               # flipped to the player side
    assert abs(vdot(vunit(orb.vel), (1.0, 0.0)) + 1.0) < 1e-6  # straight back
    assert abs(vlength(orb.vel) - config.HEX_ORB_SPEED) < 1e-6
    assert orb.color == PLAYER_TRACER
    assert g.stats["ricochets"] == 1
    assert g.player.hp == config.PLAYER_HP


def test_parry_cross_dash_tilts_return_toward_dash():
    """§3.3 example 2: an orb traveling −x, parried by a −y→+y dash,
    returns toward +x tilted atan(0.6) toward the dash — under 90° off
    the pure reversal, not a full reflection."""
    g = make_game()
    orb = _parry_tick(g, (655.0, 360.0), (-380.0, 0.0), (0.0, 1.0))
    assert orb.alive and orb.owner == "player"
    d = vunit(orb.vel)
    assert d[0] > 0.0  # toward +x: back down the inbound path
    tilt = math.degrees(math.atan2(d[1], d[0]))
    assert 0.0 < tilt < 90.0
    assert abs(tilt - math.degrees(math.atan(config.RICOCHET_DASH_BLEND))) < 1e-6


def test_parry_mirrored_dash_mirrors_tilt():
    """The dash direction feeds the result: flip the dash, flip the tilt
    (still a +x return)."""
    g = make_game()
    orb = _parry_tick(g, (655.0, 360.0), (-380.0, 0.0), (0.0, -1.0))
    d = vunit(orb.vel)
    assert d[0] > 0.0 and d[1] < 0.0


def test_parry_keeps_perfect_dodge_rewards():
    """The parry is additive: the §3.3 rewards and whiff-punish still fire."""
    g = make_game()
    owner = DummyTarget((900.0, 360.0))
    _parry_tick(g, (655.0, 360.0), (-380.0, 0.0), (0.0, 1.0), owner=owner)
    p = g.player
    assert g.stats["perfect_dodges"] == 1
    assert p.hp == config.PLAYER_HP
    assert abs(p.riposte_t - config.RIPOSTE_DURATION) < 1e-9
    assert g.slowmo_t > 0.0
    assert abs(owner.recovery_extension - config.WHIFF_PUNISH_RECOVER) < 1e-9


def test_parried_orb_damages_enemies_and_dies_on_first_hit():
    """The reflected orb flies the normal player-projectile pipeline: it
    damages an enemy (riposte-amplified from the parry's perfect dodge)
    and dies on the hit (pierce 0)."""
    g = make_game()
    owner = DummyTarget((900.0, 360.0))  # real orbs always carry owner_ref
    orb = _parry_tick(g, (655.0, 360.0), (-380.0, 0.0), (0.0, 1.0),
                      owner=owner)
    assert orb.owner == "player"
    d = vunit(orb.vel)
    target = DummyTarget((orb.pos[0] + d[0] * 150.0,
                          orb.pos[1] + d[1] * 150.0), hp=100.0)
    g.enemies.append(target)
    step_until(g, lambda g: not orb.alive, max_ticks=180)
    assert not orb.alive  # pierce 0: dies on the first enemy hit
    expected = config.HEX_ORB_DAMAGE * config.RIPOSTE_BONUS
    assert abs(target.hp - (100.0 - expected)) < 1e-6
    assert g.stats["ricochets"] == 1


# --- unchanged behavior (§3.3 consumption rules) ---


def test_orb_hits_standing_player_as_before():
    g = make_game()
    g.player.pos = (640.0, 360.0)
    orb = Projectile(pos=(655.0, 360.0), vel=(-380.0, 0.0),
                     radius=config.HEX_ORB_RADIUS,
                     damage=config.HEX_ORB_DAMAGE,
                     knockback=config.HEX_ORB_KB, owner="enemy",
                     lifetime=config.HEX_ORB_LIFETIME, ricochet=True)
    g.projectiles.append(orb)
    g.step()
    assert not orb.alive  # no dodge → consumed as before
    assert g.player.hp == config.PLAYER_HP - config.HEX_ORB_DAMAGE
    assert g.stats["hits_taken"] == 1
    assert g.stats["ricochets"] == 0


def test_dodge_non_ricochet_orb_is_still_consumed():
    """The parry is per-projectile opt-in: an unflagged orb is consumed
    during a dodge, but the §3.3 reward still fires."""
    g = make_game()
    owner = DummyTarget((900.0, 360.0))
    g.player.pos = (640.0, 360.0)
    orb = Projectile(pos=(655.0, 360.0), vel=(-380.0, 0.0),
                     radius=config.HEX_ORB_RADIUS,
                     damage=config.HEX_ORB_DAMAGE,
                     knockback=config.HEX_ORB_KB, owner="enemy",
                     lifetime=config.HEX_ORB_LIFETIME, owner_ref=owner)
    g.projectiles.append(orb)
    g.input.move = (0.0, 1.0)
    g.input.dodge = True
    g.step()
    assert not orb.alive
    assert g.stats["perfect_dodges"] == 1
    assert g.stats["ricochets"] == 0
    assert g.player.hp == config.PLAYER_HP