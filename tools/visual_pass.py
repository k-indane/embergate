"""Visual pass tool (§11): renders the seven verification moments to PNGs.

    .venv/Scripts/python tools/visual_pass.py --out <dir>

Deterministic (seed 7, dummy drivers, no global RNG). The dodge and
comet scenes drive the real gameplay paths (combat.damage_player's
perfect-dodge branch, the heavy-attack executor through to zone
detection), not mock draws, so the frames double as integration proof.
"""

import argparse
import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")  # before pygame import
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
if __package__ is None:  # run directly: put the project root on sys.path
    sys.path.insert(0,
                    os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pygame

from game import config
from game.core import Game, State
from game.entities import enemies as en
from game.entities.pickups import Coin, Rune
from game.entities.projectiles import Projectile
from game.systems import combat
from game.systems.waves import PHASE_CLEARING


def _save(game, out, name):
    game.render()
    pygame.display.flip()
    path = os.path.join(out, name + ".png")
    pygame.image.save(game.screen, path)
    print("saved", path)


def scene_portal_spawn(out):
    """§8.4 portal telegraphs mid-expansion + wave banner."""
    g = Game(headless=True, seed=7, auto_waves=True)
    g.step()
    g.step()
    for p in g.portals:
        p.t = 0.35
    _save(g, out, "01_portal_spawn")
    pygame.quit()


def scene_slam_telegraph(out):
    """§8.4 acolyte slam arc telegraph at 66 % windup (pulse peak)."""
    g = Game(headless=True, seed=7)
    g.player.pos = (600.0, 360.0)
    g.input.mouse = (700.0, 360.0)
    a = en.spawn_enemy(g, "acolyte", (680.0, 360.0))
    a.state = en.WINDUP
    a.attack = "slam"
    a.windup_total = config.ACOL_SLAM_WINDUP
    a.state_t = (2.0 / 3.0) * config.ACOL_SLAM_WINDUP  # pulse peak (§8.4)
    a.facing = 3.14159  # toward the player (-x)
    _save(g, out, "02_slam_telegraph")
    pygame.quit()


def scene_dodge_through(out):
    """§3.3 perfect dodge: a real orb event eats the i-frames -> MISS,
    cyan sparks, slow-mo, riposte, whiff-punish on the owner. Driven
    through the real try_dodge + damage_player paths, not manual fields."""
    g = Game(headless=True, seed=7)
    p = g.player
    p.pos = (400.0, 360.0)
    g.input.mouse = (700.0, 300.0)
    h = en.spawn_enemy(g, "hexcaller", (700.0, 300.0))
    h.state = en.WINDUP  # materialized, mid-orb windup (renders)
    h.attack = "orb"
    h.windup_total = config.HEX_ORB_WINDUP
    h.state_t = config.HEX_ORB_WINDUP * 0.8
    h.facing = 2.94
    h.locked_dir = (-0.98, 0.20)
    p.try_dodge((0.707, -0.707))
    combat.damage_player(g, config.HEX_ORB_DAMAGE, kb_dir=(-0.99, 0.13),
                         owner=h, knockback=config.HEX_ORB_KB)
    # The missed orb keeps flying past the player.
    g.projectiles.append(Projectile(
        pos=(430.0, 352.0), vel=(-380.0, 25.0), radius=7.0,
        damage=config.HEX_ORB_DAMAGE, knockback=config.HEX_ORB_KB,
        owner="enemy", lifetime=1.5))
    for _ in range(12):  # slow-mo then normal ticks: MISS rises clear of
        g.step()         # the body, sparks spread into a ring, the orb
                         # windup completes and the missed orb flies past
    _save(g, out, "03_dodge_through")
    pygame.quit()


def scene_comet_impact(out):
    """§8.3 comet impact: real heavy press through windup to detonation;
    waits for the lingering zone, then lets the ring expand."""
    g = Game(headless=True, seed=7)
    g.player.pos = (500.0, 360.0)
    g.input.mouse = (800.0, 360.0)
    g.player.atk.switch_to(2)  # Arcane Focus
    for _ in range(20):  # raise (0.15 s) + lockout (0.25 s)
        g.step()
    en.spawn_enemy(g, "stalker", (830.0, 380.0))  # stands in the blast
    g.input.heavy = True
    g.step()
    g.input.heavy = False
    ticks = 0
    while not any(z["kind"] == "zone" for z in g.zones) and ticks < 240:
        g.step()
        ticks += 1
    for _ in range(4):  # shockwave ring expands, particles spread
        g.step()
    _save(g, out, "04_comet_impact")
    pygame.quit()


def scene_cache_runes(out):
    """§7.3 Ember Cache: three runes, prompt, hover label."""
    g = Game(headless=True, seed=7)
    w = g.waves
    w._start_wave(3)
    w.tranche_b_started = True
    w.batch = "b"
    w.orders = list(config.WAVE3_B)
    w.next_order = len(w.orders)
    w.wave_start = g.stats["time"]
    w.phase = PHASE_CLEARING
    g.step()  # wave-3 clear -> runes spawn
    # The cache spots are procedural: stand near the first rune and
    # hover it so the label renders.
    rune = next(pk for pk in g.pickups if isinstance(pk, Rune))
    g.player.pos = (rune.pos[0] - 18.0, rune.pos[1] + 16.0)
    g.input.mouse = rune.pos
    _save(g, out, "05_cache_runes")
    pygame.quit()


def scene_door_open(out):
    """§7.4 door mid-slide with warm light beyond + motes."""
    g = Game(headless=True, seed=7)
    g.arena.doors[0].open = True
    g.arena.doors[0].anim = 0.5
    g.waves.door_opened = True
    g.waves.cache_active = True
    g.player.pos = (1130.0, 360.0)
    g.input.mouse = (1260.0, 360.0)
    g.fx.burst((1262.0, 360.0), config.PORTAL_CORE, 3, life=1.0)
    g.pickups.append(Coin((1080.0, 430.0), 3))
    _save(g, out, "06_door_open")
    pygame.quit()


def scene_end_screen(out):
    """§7.4 graded end screen (opaque background)."""
    g = Game(headless=True, seed=7)
    g.stats.update({
        "time": 245.3, "kills": 18, "coins": 61, "perfect_dodges": 4,
        "hits_taken": 3,
        "kills_by_weapon": {"Repeater": 9, "Ember Blade": 6,
                            "Arcane Focus": 3},
        "weapons_used": {"Repeater", "Ember Blade", "Arcane Focus"},
    })
    g.state = State.END
    g.waves.victory = True
    _save(g, out, "07_end_screen")
    pygame.quit()


def main():
    ap = argparse.ArgumentParser(description="Render §11 verification frames")
    ap.add_argument("--out", default=None, help="PNG output directory")
    args = ap.parse_args()
    out = args.out or os.path.join(
        os.environ.get("TMPDIR") or os.environ.get("TEMP") or ".",
        "embergate-visual-pass")
    os.makedirs(out, exist_ok=True)
    scene_portal_spawn(out)
    scene_slam_telegraph(out)
    scene_dodge_through(out)
    scene_comet_impact(out)
    scene_cache_runes(out)
    scene_door_open(out)
    scene_end_screen(out)
    print("visual pass complete:", out)


if __name__ == "__main__":
    main()