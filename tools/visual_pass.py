"""Visual pass tool (§11): renders the seven verification moments to PNGs.

    .venv/Scripts/python tools/visual_pass.py --out <dir>

Deterministic (seed 7, dummy drivers, no global RNG). The dodge and
comet scenes drive the real gameplay paths (combat.damage_player's
perfect-dodge branch, the heavy-attack executor through to zone
detection), not mock draws, so the frames double as integration proof.
"""

import argparse
import math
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
    g.player.weapon_index = 2  # Arcane Focus (harness: no in-run switch)
    for _ in range(20):  # let the scene settle (equip is instant now)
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


# --- full-game scenes (docs/PLAN_FULL_GAME.md §7) ----------------------------

def _spawn_showcase(g, kinds, points):
    """Materialize a few showcase enemies at the room's spawn points."""
    for kind, pt in zip(kinds, points):
        en.spawn_enemy(g, kind, pt)
    for _ in range(30):  # let them leave SPAWN and settle
        g.step()


def scene_generated_room_a(out):
    """Dungeon room 1 mid-fight: room counter HUD, generated cover."""
    g = Game(headless=True, seed=7, auto_waves=True)
    g.start_run()
    pts = g.dungeon.node(0).spec.spawn_points
    _spawn_showcase(g, ("stalker", "hexcaller", "acolyte"), pts[:3])
    g.input.mouse = (g.arena.center[0] + 120.0, g.arena.center[1])
    _save(g, out, "08_generated_room_a")
    pygame.quit()


def scene_generated_room_b(out):
    """A different dungeon room (size/theme/cover differ)."""
    g = Game(headless=True, seed=7, auto_waves=True)
    g.start_run()
    # Pick a node whose theme differs from room 0 when one exists.
    idx = 1
    for i, node in enumerate(g.dungeon.nodes):
        if node.spec.theme != g.dungeon.node(0).spec.theme:
            idx = i
            break
    g._load_room(idx, entry_side=None)
    pts = g.dungeon.node(idx).spec.spawn_points
    _spawn_showcase(g, ("acolyte", "stalker"), pts[:2])
    _save(g, out, "09_generated_room_b")
    pygame.quit()


def scene_boss_room(out):
    """The Emberwright in the final room (2026-12-21 addendum): the
    intro cutscene skipped, the fight begun — forge-gold chassis, FINAL
    ROOM banner, boss bar with phase marks, mid Anvil-Slam telegraph."""
    g = Game(headless=True, seed=7, auto_waves=True)
    g.start_run()
    assert g.dungeon is not None
    end = g.dungeon.end
    g._load_room(end, entry_side=None)
    # Skip the intro cutscene: the Emberwright spawns at the anvil.
    assert g.cutscene is not None
    g.cutscene.skip()
    g.step()
    cx, cy = g.arena.center
    e = next(x for x in g.enemies if getattr(x, "boss", False))
    for _ in range(26):  # leave SPAWN, director starts the (empty) wave
        g.step()         # so the FINAL ROOM banner is up
    # Pose: mid Anvil-Slam windup at the pulse peak, facing the runner.
    e.pos = (cx, cy)
    e.state = en.WINDUP
    e.attack = "slam"
    e.windup_total = config.EMBERWRIGHT_SLAM_WINDUP
    e.state_t = (2.0 / 3.0) * config.EMBERWRIGHT_SLAM_WINDUP
    e.facing = math.pi
    e.locked_dir = (-1.0, 0.0)
    g.player.pos = (cx - 130.0, cy)
    g.input.mouse = (cx, cy)
    _save(g, out, "10_boss_room")
    pygame.quit()


def scene_cutscene(out):
    """The final room's intro cutscene (the operator's 'walk into his
    room' beat): letterbox bars, the Emberwright's line over the
    darkened hall with the anvil's glow rising, skip hint on screen."""
    g = Game(headless=True, seed=7, auto_waves=True)
    g.start_run()
    assert g.dungeon is not None
    g._load_room(g.dungeon.end, entry_side=None)
    assert g.cutscene is not None
    ticks = 0
    # Step through the dark phase into the dialogue, onto a long line.
    while (g.cutscene is not None and g.cutscene.beat_i < 2
           and ticks < 900):
        g.step()
        ticks += 1
    for _ in range(12):  # let the anvil glow pulse a touch
        if g.cutscene is None:
            break
        g.step()
    _save(g, out, "17_cutscene")
    pygame.quit()


def scene_emberwright_phase3(out):
    """The Emberwright's last act (white-hot): the crucible core shifts
    white, the Meteor Forge rains telegraphed impacts over the runner."""
    g = Game(headless=True, seed=7, auto_waves=False)
    g.start_run()  # room 0: a combat room, no cutscene to pose around
    cx, cy = g.arena.center
    g.player.pos = (cx - 150.0, cy)
    e = en.spawn_enemy(g, "emberwright", (cx + 60.0, cy))
    e.phase = 3
    e.color = config.EMBERWRIGHT_PHASE3_COLOR
    e.bar_color = config.EMBERWRIGHT_PHASE3_COLOR
    e.state = en.STRAFE
    e.facing = math.pi  # face the runner
    e._rain_meteors(g)  # the sky opens
    for z in g.zones:
        if z["kind"] == "meteor":
            z["delay"] = z["total_delay"] * 0.35  # bright mid-fuse rings
    for _ in range(10):
        g.step()
    _save(g, out, "18_emberwright_phase3")
    pygame.quit()


def scene_nonright_door(out):
    """A non-right door mid-slide with warm spill (any-side doors)."""
    g = Game(headless=True, seed=7, auto_waves=True)
    g.start_run()
    # Find a room with a left/top/bottom door.
    idx, side = None, None
    for i, node in enumerate(g.dungeon.nodes):
        for d in node.spec.doors:
            if d.side != "right":
                idx, side = i, d
                break
        if idx is not None:
            break
    if idx is None:
        idx, side = 0, g.dungeon.node(0).spec.doors[0]
    g._load_room(idx, entry_side=None)
    door = next(d for d in g.arena.doors if d.side == side.side)
    door.open = True
    door.anim = 0.5
    g.waves.door_opened = True
    g.waves.cache_active = True
    l, t, r, b = g.arena.play
    if side.side == "left":
        g.player.pos = (l + 90.0, door.center)
    elif side.side == "right":
        g.player.pos = (r - 90.0, door.center)
    elif side.side == "top":
        g.player.pos = (door.center, t + 90.0)
    else:
        g.player.pos = (door.center, b - 90.0)
    g.fx.burst((door.center, t if side.side == "top" else b),
               config.PORTAL_CORE, 3, life=1.0)
    _save(g, out, "11_nonright_door_open")
    pygame.quit()


def scene_transition(out):
    """Room-transition fade mid-point (black out between rooms)."""
    g = Game(headless=True, seed=7, auto_waves=True)
    g.start_run()
    door = g.arena.doors[0]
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
    g.step()  # trigger fires -> transition "out"
    # Step to ~mid-fade.
    half = int(config.ROOM_FADE_TIME / config.STEP / 2)
    for _ in range(max(1, half)):
        if g.transition_phase != "out":
            break
        g.step()
    _save(g, out, "12_transition_fade")
    pygame.quit()


def scene_run_end(out):
    """Full-run victory end screen: RUN COMPLETE + rooms + grade."""
    g = Game(headless=True, seed=7, auto_waves=True)
    g.start_run()
    total = len(g.dungeon.nodes)
    g._cleared_rooms = set(range(total))
    g.stats.update({
        "time": 168.4, "kills": 34, "coins": 142, "perfect_dodges": 6,
        "hits_taken": 2,
        "kills_by_weapon": {"Repeater": 22, "Ember Blade": 8,
                            "Arcane Focus": 4},
        "weapons_used": {"Repeater", "Ember Blade", "Arcane Focus"},
    })
    g.state = State.END
    g.waves.victory = True
    _save(g, out, "13_run_end_screen")
    pygame.quit()


def scene_roster_parade(out):
    """Roster showcase (operator ask): every plan-eligible kind + the
    Warden + a Shardling in one generated room, two of them mid-taunt
    so the caption system reads in the frame too."""
    g = Game(headless=True, seed=7, auto_waves=False)
    g.start_run()
    kinds = ("stalker", "hexcaller", "acolyte", "cinder", "bulwark",
             "siphon", "splitter", "shardling", "hookline", "deadbolt",
             "nexus", "warden")
    l, t, r, b = g.arena.play
    n = len(kinds)
    for i, kind in enumerate(kinds):
        x = l + 110.0 + (r - l - 220.0) * i / (n - 1)
        y = g.arena.center[1] + (70.0 if i % 2 == 0 else -70.0)
        e = en.spawn_enemy(g, kind, g.arena.resolve((x, y), 36.0))
        e.state = en.STRAFE
        e.facing = math.pi / 2.0  # face the player side: antennas and
                                  # optics stay clear of the caption row
    # Force two captions so the bubble system shows without waiting.
    # Mid-caption (fade fully in) so the frame actually shows them.
    for idx in (3, 8):
        e = g.enemies[idx]
        e.taunt_line = e.TAUNTS[0]
        e.taunt_left = config.TAUNT_TIME / 2.0
    g.player.pos = (g.arena.center[0], g.arena.center[1] + 200.0)
    g.input.mouse = g.arena.center
    _save(g, out, "14_roster_parade")  # static frame: the lineup pose
    pygame.quit()


def scene_supply_post(out):
    """Supply post (shop room): FENCE-9's stall at the centre, doors
    open, trade prompt up with the player in range, merchant line on
    the plate."""
    g = Game(headless=True, seed=7, auto_waves=True)
    g.start_run()
    assert g.dungeon is not None
    idx = next(i for i, n in enumerate(g.dungeon.nodes)
               if n.kind == "shop")
    g._load_room(idx, entry_side=None)
    assert g.shop is not None
    mx, my = g.shop.merchant_pos
    g.player.pos = g.arena.resolve((mx - 105.0, my + 55.0),
                                   g.player.radius)
    g.input.mouse = (mx, my)
    for _ in range(95):  # doors open (1.2 s) and start sliding
        g.step()
    g.shop.message_t = 2.5   # keep the plate readable in the frame
    _save(g, out, "15_supply_post")
    pygame.quit()


def scene_trade_panel(out):
    """The trade panel open over a supply post: six stock rows, coin
    count, merchant line, controls hint."""
    g = Game(headless=True, seed=7, auto_waves=True)
    g.start_run()
    assert g.dungeon is not None
    idx = next(i for i, n in enumerate(g.dungeon.nodes)
               if n.kind == "shop")
    g._load_room(idx, entry_side=None)
    assert g.shop is not None
    g.stats["coins"] = 142
    g.stats["purchases"] = 2
    g.state = State.SHOP
    g.shop.opened = True
    g.shop.message_t = 2.5
    _save(g, out, "16_trade_panel")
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
    scene_generated_room_a(out)
    scene_generated_room_b(out)
    scene_boss_room(out)
    scene_nonright_door(out)
    scene_transition(out)
    scene_run_end(out)
    scene_roster_parade(out)
    scene_supply_post(out)
    scene_trade_panel(out)
    scene_cutscene(out)
    scene_emberwright_phase3(out)
    print("visual pass complete:", out)


if __name__ == "__main__":
    main()