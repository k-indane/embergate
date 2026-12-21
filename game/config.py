"""Global tunables.

Mirrors the tables in docs/GAME_DESIGN.md; the design doc is the source of
truth. Gameplay code reads values from here and never hardcodes numbers.
"""

import os

from .data_shapes import HitDef, WeaponDef

# --- Window / loop (GAME_DESIGN.md §10.3) ---
WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 720
FPS = 60
STEP = 1.0 / 60.0
TITLE = "Embergate — Trial Room"
BG_COLOR = (18, 18, 26)
SEED = int(os.environ.get("EMBERGATE_SEED", "7"))

# --- Player (§3.1) ---
PLAYER_HP = 100
PLAYER_RADIUS = 14.0
PLAYER_MAX_SPEED = 340.0
PLAYER_ACCEL = 2600.0
PLAYER_FRICTION = 2000.0
PLAYER_MERCY_IFRAMES = 0.40
PLAYER_KB_IMPULSE = 180.0
PLAYER_KB_DECAY = 600.0
PLAYER_START = (200.0, 360.0)

# --- Dodge (§3.2) ---
DODGE_DURATION = 0.18
DODGE_SPEED = 720.0
DODGE_COOLDOWN = 0.55
DODGE_COOLDOWN_TIMING_RUNE = 0.42
DODGE_BUFFER_WINDOW = 0.12
DODGE_GHOST_INTERVAL = 0.03

# --- Riposte / perfect dodge (§3.3) ---
RIPOSTE_BONUS = 1.30
RIPOSTE_DURATION = 1.5
RIPOSTE_CD_REFUND = 0.15
SLOWMO_TIMESCALE = 0.35
SLOWMO_DURATION = 0.12
WHIFF_PUNISH_RECOVER = 0.25

# --- Combat globals (§4) ---
CHAIN_WINDOW = 0.45  # after hit N's recover ends, chain input still chains
INPUT_BUFFER = 0.25  # early press stored this long, fires at legal moment
SWITCH_RAISE_TIME = 0.15  # raise animation blocks attacking (§2)
SWITCH_LOCKOUT = 0.25
SUNDER_MULT = 1.25
SUNDER_DURATION = 3.0
RUNE_EDGE_MULT = 1.20
BURN_TICK_DAMAGE = 3.0
BURN_TICK = 1.0
BURN_DURATION = 3.0
ENEMY_KB_DECAY = 600.0

# --- Arena (§7.1) ---
ARENA_WIDTH = 1280
ARENA_HEIGHT = 720
WALL_THICKNESS = 40.0
PLAY_LEFT = 40.0
PLAY_TOP = 40.0
PLAY_RIGHT = 1240.0
PLAY_BOTTOM = 680.0
PILLAR_RADIUS = 24.0
PILLARS = (
    (110.0, 110.0),
    (1170.0, 110.0),
    (110.0, 610.0),
    (1170.0, 610.0),
)
DOOR_Y0 = 312.0
DOOR_Y1 = 408.0
DOOR_TRIGGER_X = 1244.0
CACHE_CENTER = (640.0, 360.0)
RUNE_SPOTS = ((560.0, 300.0), (720.0, 300.0), (640.0, 430.0))

# --- Hitstop / shake (§8.1, §8.2) ---
HITSTOP_LIGHT = 0.040
HITSTOP_HEAVY = 0.090
HITSTOP_KILL = 0.070
HITSTOP_PLAYER_HURT = 0.060
HITSTOP_CAP = 0.09
SHAKE_TAU = 0.06

# --- Weapons (§4.1-4.3) ---
# Repeater: burst poke and punish. Hit 3 pierces the first target and
# carries on (synthesis interpretation, see weapons.py docstring).
# Blade: every hit lunges; hit 3 staggers; heavy is the 360° crowd clear.
# Mage: chain hit fields mean radius = first-target scan from player,
# length = jump range, count = max targets. Dash lunge drives travel;
# radius is path half-thickness. Comet/fan recover values are builder
# choices; the design doc does not pin them.
WEAPONS = (
    WeaponDef(
        name="Repeater",
        hits=(
            HitDef(windup=0.04, active=0.0, recover=0.10, damage=11, knockback=60,
                   shape="projectile", radius=4.0, speed=900.0, lifetime=0.69,
                   effect="recoil:20"),
            HitDef(windup=0.04, active=0.0, recover=0.12, damage=12, knockback=60,
                   shape="projectile", radius=4.0, speed=900.0, lifetime=0.69),
            HitDef(windup=0.08, active=0.0, recover=0.30, damage=17, knockback=160,
                   shape="projectile", radius=4.0, speed=900.0, lifetime=0.69,
                   effect="pierce:1"),
        ),
        heavy=HitDef(windup=0.35, active=0.0, recover=0.20, damage=34, knockback=120,
                     shape="beam", radius=5.0, speed=1200.0, lifetime=1.05,
                     effect="pierce:all;sunder"),
        heavy_cooldown=1.5,
        ability=HitDef(windup=0.0, active=0.0, recover=0.10, damage=8, knockback=0.0,
                       shape="projectile", radius=3.0, speed=820.0, lifetime=0.5,
                       count=5, spread_deg=44.0),
        ability_cooldown=5.5,
        heavy_windup_move_mult=0.5,
    ),
    WeaponDef(
        name="Ember Blade",
        hits=(
            HitDef(windup=0.10, active=0.08, recover=0.10, damage=14, knockback=140,
                   shape="sector", radius=62.0, arc_deg=100.0, inner=18.0, lunge=46.0),
            HitDef(windup=0.08, active=0.08, recover=0.12, damage=16, knockback=140,
                   shape="sector", radius=66.0, arc_deg=110.0, inner=18.0, lunge=40.0),
            HitDef(windup=0.12, active=0.14, recover=0.22, damage=26, knockback=260,
                   shape="rect", length=90.0, half_width=13.0, lunge=84.0,
                   effect="stagger:0.30"),
        ),
        heavy=HitDef(windup=0.42, active=0.30, recover=0.35, damage=30, knockback=300,
                     shape="spin", radius=84.0, lunge=30.0, effect="stagger:0.20"),
        heavy_cooldown=2.5,
        ability=HitDef(windup=0.02, active=0.14, recover=0.10, damage=22, knockback=180,
                       shape="dash", radius=30.0, length=160.0, lunge=160.0),
        ability_cooldown=4.5,
        heavy_windup_move_mult=0.35,
    ),
    WeaponDef(
        name="Arcane Focus",
        hits=(
            HitDef(windup=0.05, active=0.0, recover=0.11, damage=10, knockback=0.0,
                   shape="projectile", radius=6.0, speed=640.0, lifetime=0.55),
            HitDef(windup=0.09, active=0.0, recover=0.11, damage=9, knockback=0.0,
                   shape="chain", radius=180.0, length=140.0, count=3),
            HitDef(windup=0.10, active=0.0, recover=0.28, damage=18, knockback=0.0,
                   shape="ground", radius=56.0, delay=0.25, clamp_range=240.0,
                   effect="burn"),
        ),
        heavy=HitDef(windup=0.70, active=0.0, recover=0.20, damage=44, knockback=200,
                     shape="comet", radius=90.0, clamp_range=300.0,
                     effect="stagger:0.30", zone_radius=70.0, zone_life=4.0,
                     zone_tick=2.0, zone_tick_every=0.5),
        heavy_cooldown=3.5,
        ability=HitDef(windup=0.08, active=0.0, recover=0.05, damage=0, knockback=0.0,
                       shape="blink", clamp_range=260.0),
        ability_cooldown=3.5,
        light_move_mult=0.85,
        heavy_windup_move_mult=0.3,
    ),
)

# --- Colors ---
FLOOR_COLOR = (24, 24, 34)
WALL_COLOR = (58, 58, 74)
PILLAR_COLOR = (86, 78, 108)
PLAYER_COLOR = (255, 210, 122)
DODGE_COLOR = (120, 220, 255)
AIM_COLOR = (130, 130, 145)
DOOR_LOCKED_COLOR = (255, 74, 60)
DOOR_OPEN_COLOR = (255, 233, 176)
TELEGRAPH_RED = (255, 74, 60)
NUM_WHITE = (255, 255, 255)
NUM_GOLD = (255, 210, 122)
NUM_ORANGE = (255, 150, 60)
NUM_RED = (255, 90, 80)