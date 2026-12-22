"""Global tunables.

Mirrors the tables in docs/GAME_DESIGN.md; the design doc is the source of
truth. Gameplay code reads values from here and never hardcodes numbers.
"""

import os

from .data_shapes import HitDef, SpawnOrder, WeaponDef

# --- Window / loop (GAME_DESIGN.md §10.3) ---
WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 720
FPS = 60
STEP = 1.0 / 60.0
TITLE = "Embergate — Trial Room"
BG_COLOR = (10, 12, 16)  # night-city deep night (behind the baked room)
SEED = int(os.environ.get("EMBERGATE_SEED", "7"))

# --- Player (§3.1) ---
PLAYER_HP = 50
PLAYER_RADIUS = 14.0
PLAYER_MAX_SPEED = 340.0
PLAYER_ACCEL = 9600.0
PLAYER_FRICTION = 5600.0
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
DODGE_GHOST_INTERVAL = 0.03  # afterimage emission (§8.3)

# --- Riposte / perfect dodge (§3.3) ---
RIPOSTE_BONUS = 1.30
RIPOSTE_DURATION = 1.5
RIPOSTE_CD_REFUND = 0.15
SLOWMO_TIMESCALE = 0.35
SLOWMO_DURATION = 0.12
WHIFF_PUNISH_RECOVER = 0.25

# --- Dash parry / orb ricochet (§3.3) ---
# A dodge into a `ricochet`-flagged enemy projectile (ranged kinds opt in
# per kind; today only the Hexcaller Soul Orb) reflects it back at the
# enemies instead of consuming it. The return direction reverses the
# projectile's travel, then blends in the dodge direction and renormalizes
# (projectiles.ricochet_direction). Blend < 1 guarantees the return always
# keeps a component along the reversal — a parried orb is never sent onward.
RICOCHET_DASH_BLEND = 0.6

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
WALL_THICKNESS = 40.0
PLAY_LEFT = 40.0
PLAY_TOP = 40.0
PLAY_RIGHT = 1240.0
PLAY_BOTTOM = 680.0
PILLAR_RADIUS = 24.0
# §7.1: the pillars are the interior ring; the corners are the spawn
# portals P1-P4 below. (build-core had pillars on the corners; the
# design doc is the source of truth and wins.)
PILLARS = (
    (360.0, 210.0),
    (920.0, 230.0),
    (420.0, 510.0),
    (860.0, 490.0),
)
SPAWN_POINTS = (
    (110.0, 110.0),    # P1
    (1170.0, 110.0),   # P2
    (110.0, 610.0),    # P3
    (1170.0, 610.0),   # P4
)
DOOR_Y0 = 312.0
DOOR_Y1 = 408.0
DOOR_TRIGGER_X = 1244.0
CACHE_CENTER = (640.0, 360.0)
RUNE_SPOTS = ((560.0, 300.0), (720.0, 300.0), (640.0, 430.0))

# --- Waves / loot / door / end (§7.2-§7.4, §9) ---
SOFT_CAP_ALIVE = 6        # no spawn starts while >= 6 enemies are alive
BREATHER_TIME = 2.5       # between waves; no spawns during it
# §7.2 pins 0.8 s per banner and §9 says the wave banner "fades after
# 1.2 s"; the twice-stated 0.8 s wins (builder choice).
BANNER_TIME = 0.8
WAVE3_B_AT = 6.0          # tranche B: 6 s after wave 3A starts...
WAVE3_B_ALIVE = 1         # ... or once 3A has <= 1 enemy alive
WAVE3_B_STAGGER = 0.3
WAVES = (
    # Wave 1: 3 Stalker (P1, P2, P3 staggered 0.4) + 1 Hexcaller (P4).
    (
        SpawnOrder("stalker", SPAWN_POINTS[0], 0.0),
        SpawnOrder("hexcaller", SPAWN_POINTS[3], 0.0),
        SpawnOrder("stalker", SPAWN_POINTS[1], 0.4),
        SpawnOrder("stalker", SPAWN_POINTS[2], 0.8),
    ),
    # Wave 2: 2 Acolyte (P1, P3) + 2 Hexcaller (P2, P4), simultaneous.
    (
        SpawnOrder("acolyte", SPAWN_POINTS[0], 0.0),
        SpawnOrder("acolyte", SPAWN_POINTS[2], 0.0),
        SpawnOrder("hexcaller", SPAWN_POINTS[1], 0.0),
        SpawnOrder("hexcaller", SPAWN_POINTS[3], 0.0),
    ),
    # Wave 3A: 1 Acolyte (P2) + 2 Hexcaller (P1, P4), t = 0.
    (
        SpawnOrder("acolyte", SPAWN_POINTS[1], 0.0),
        SpawnOrder("hexcaller", SPAWN_POINTS[0], 0.0),
        SpawnOrder("hexcaller", SPAWN_POINTS[3], 0.0),
    ),
)
# Wave 3B: 5 Stalker across all 4 portals, staggered 0.3 (P1 gets the
# fifth). Tranche B respects the soft cap (§7.2).
WAVE3_B = (
    SpawnOrder("stalker", SPAWN_POINTS[0], 0.0),
    SpawnOrder("stalker", SPAWN_POINTS[1], WAVE3_B_STAGGER),
    SpawnOrder("stalker", SPAWN_POINTS[2], 2.0 * WAVE3_B_STAGGER),
    SpawnOrder("stalker", SPAWN_POINTS[3], 3.0 * WAVE3_B_STAGGER),
    SpawnOrder("stalker", SPAWN_POINTS[0], 4.0 * WAVE3_B_STAGGER),
)
LOOT_COINS = {"stalker": (2, 1), "hexcaller": (3, 2), "acolyte": (4, 3)}
HEART_HP = 25.0
COIN_MAGNET_RADIUS = 100.0
COIN_PICKUP_RADIUS = 18.0
COIN_HOMING_SPEED = 560.0  # beeline speed, > PLAYER_MAX_SPEED so it closes
COIN_SPIN_SPEED = 10.0     # rad/s; the coin spins as it flies home (§8.3)
COIN_SCATTER = 14.0           # builder choice: drop spread around the corpse
RUNE_PICKUP_RADIUS = 18.0     # builder choice: "walked over", same as coins
RUNE_GLOW_TIME = 0.2
RUNE_FADE_TIME = 0.4          # builder choice: the losers fade out
RUNE_HASTE_MOVE_MULT = 1.15
RUNE_HASTE_DODGE_MULT = 1.10
DOOR_OPEN_DELAY = 1.2         # rune pick -> door opens (§7.4)
DOOR_SLIDE_TIME = 0.6         # builder choice: the doc pins the delay, not the slide
DOOR_SHAKE = (3.0, 0.6)
DOOR_MOTE_INTERVAL = 1.0      # light spill: 1 mote per second (§8.3)
END_FADE_TIME = 0.6
ROOM_FADE_TIME = 0.35         # room transition fade (one direction)
GRADE_S_TIME = 210.0
GRADE_S_HITS = 2
GRADE_A_TIME = 300.0
GRADE_A_HITS = 5
GRADE_B_TIME = 420.0
# Full-run grading scales with run length (plan §3): per-room budgets.
GRADE_S_ROOM_TIME = 45.0
GRADE_A_ROOM_TIME = 65.0
GRADE_B_ROOM_TIME = 95.0
# Rune cache: one pick per room; the same rune stacks (plan §1).
RUNE_STACK_CAP = 3
RUNE_TIMING_STEP = 0.04       # extra dodge-CD cut per timing level past 1
HP_BAR_POS = (24.0, 664.0)    # §9
HP_BAR_SIZE = (220.0, 16.0)
HP_BAR_COLOR = (240, 58, 58)  # #F03A3A glowing crimson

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
        heavy=HitDef(windup=0.35, active=0.0, recover=0.20, damage=8, knockback=30,
                     shape="projectile", radius=4.0, speed=900.0, lifetime=0.6,
                     count=7, spread_deg=30.0, effect="sunder"),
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

# --- Enemies (§6) ---
# Shared skeleton (§6.1)
ENEMY_THINK_INTERVAL = 0.15
ENEMY_SPAWN_TIME = 0.4
ENEMY_PORTAL_TIME = 0.8
ENEMY_SEPARATION_PAD = 12.0
ENEMY_SEPARATION_FORCE = 260.0
ENEMY_STUCK_TIME = 0.5
ENEMY_JITTER_SPEED = 60.0
ENEMY_JITTER_TIME = 0.3
ENEMY_FLINCH_MIN = 0.18
ENEMY_WINDUP_TOKENS = 2
ENEMY_EVADE_LIMIT = 2
ENEMY_EVADE_WINDOW = 4.0
ENEMY_DASH_SPEED = 480.0  # |vel| above this reads as a dash (§6.1)
ENEMY_SEPARATION_DECAY = 0.85  # per-tick decay of the separation buffer (builder choice)
ENEMY_STUCK_EPS = 0.1  # px moved per tick below which an enemy counts as stuck

# Hexcaller (§6.2)
HEX_HP = 40
HEX_RADIUS = 13.0
HEX_COLOR = (168, 85, 255)  # #A855FF violet plating
HEX_ORB_COLOR = (200, 140, 255)
HEX_WALK = 120.0
HEX_RETREAT = 150.0
HEX_STRAFE = 95.0
HEX_ENGAGE_LO = 240.0
HEX_ENGAGE_HI = 400.0
HEX_RETREAT_BELOW = 220.0
HEX_RETREAT_STOP = 300.0  # retreat hysteresis: back away until > 300
HEX_APPROACH_ABOVE = 420.0
HEX_CORNERED_WALL = 40.0
HEX_FLIP_RANGE = (1.6, 2.4)
HEX_ORB_WINDUP = 0.55
HEX_ORB_LOCK_AT = 0.70  # angle locks here (§6.2 dodge window)
HEX_ORB_RADIUS = 7.0
HEX_ORB_SPEED = 380.0
HEX_ORB_DAMAGE = 12.0
HEX_ORB_KB = 120.0
HEX_ORB_COOLDOWN = 1.8
HEX_ORB_RECOVER = 0.20  # builder choice; the doc pins the cooldown, not the shooter recover
HEX_ORB_LIFETIME = 1.5  # builder choice; ~570 px of travel
HEX_HOLD_FIRE_DELAY = 0.25  # hold-fire rule (§6.2)
HEX_HOLD_FIRE_PROGRESS = 0.60  # hold-fire threshold: no firing into committed dodges
HEX_EVADE_RANGE = 240.0
HEX_EVADE_DELAY = 0.12  # reaction delay after dash start
HEX_EVADE_CHANCE = 0.6
HEX_EVADE_TIME = 0.18
HEX_EVADE_SPEED = 500.0
HEX_EVADE_COOLDOWN = 1.2

# Iron Acolyte (§6.3)
ACOL_HP = 90
ACOL_RADIUS = 18.0
ACOL_COLOR = (255, 138, 61)  # #FF8A3D heavy-bot hazard accent
ACOL_WALK = 150.0
ACOL_CHARGE_SPEED = 420.0
ACOL_SLAM_CD = 1.4
ACOL_CHARGE_CD = 4.0
ACOL_STRAFE_BAND_HI = 150.0
ACOL_STRAFE_RADIUS = 100.0
ACOL_STRAFE_SPEED = 130.0
ACOL_FLIP = 2.0
ACOL_SLAM_RANGE = 70.0
ACOL_SLAM_WINDUP = 0.60
ACOL_SLAM_ACTIVE = 0.12
ACOL_SLAM_ARC = 90.0
ACOL_SLAM_RADIUS = 78.0
ACOL_SLAM_DAMAGE = 22.0
ACOL_SLAM_KB = 240.0
ACOL_SLAM_RECOVER = 0.50
ACOL_SLAM_SHAKE = (4.0, 0.10)
ACOL_CHARGE_RANGE_LO = 220.0
ACOL_CHARGE_RANGE_HI = 380.0
ACOL_CHARGE_ROLL = 0.35  # per THINK tick
ACOL_CHARGE_WINDUP = 0.45
ACOL_CHARGE_TIME = 0.55
ACOL_CHARGE_DAMAGE = 16.0
ACOL_CHARGE_KB = 240.0
ACOL_CHARGE_WALL_RECOVER = 0.60
ACOL_CHARGE_SELF_STAGGER = 0.25
ACOL_CHARGE_END_RECOVER = 0.35  # builder choice; doc pins only the wall stop
ACOL_WALL_SHAKE = (5.0, 0.15)
ACOL_EVADE_RANGE = 170.0
ACOL_EVADE_CHANCE = 0.45
ACOL_EVADE_TIME = 0.20
ACOL_EVADE_SPEED = 350.0
ACOL_EVADE_COOLDOWN = 0.8

# Stalker (§6.4)
STALK_HP = 26
STALK_RADIUS = 10.0
STALK_COLOR = (108, 255, 59)  # #6CFF3B toxic-green spider drone
STALK_ORBIT_SPEED = 190.0
STALK_CHASE_SPEED = 210.0
STALK_LUNGE_SPEED = 520.0
STALK_LUNGE_CD = 2.2
STALK_ORBIT_LO = 50.0  # orbit radius 70 ± 20 (§6.4)
STALK_ORBIT_HI = 90.0
STALK_FLIP_RANGE = (0.9, 1.5)
STALK_APPROACH_RANGE = 260.0
STALK_LUNGE_RANGE = 130.0
STALK_LUNGE_WINDUP = 0.35
STALK_LUNGE_TIME = 0.22
STALK_LUNGE_DAMAGE = 10.0
STALK_LUNGE_KB = 160.0
STALK_LUNGE_RECOVER = 0.45
STALK_EVADE_RANGE = 55.0
STALK_EVADE_CHANCE = 0.5
STALK_EVADE_TIME = 0.15
STALK_EVADE_SPEED = 267.0
STALK_EVADE_COOLDOWN = 0.7

# Elite variants (plan §3; rolled per enemy in rooms >= 2):
# +120% HP, +35% damage, +10% speed, larger chassis, aura ring.
ELITE_HP_MULT = 2.2
ELITE_DMG_MULT = 1.35
ELITE_SPEED_MULT = 1.10
ELITE_SIZE_MULT = 1.15

# The Warden — final-room skill check (plan §3): an oversized Iron
# Acolyte chassis with slam + charge, huge HP scaled by the boss_power
# slider, and an enrage phase below 50% HP.
WARDEN_HP_MULT = 6.0        # × ACOL_HP × status_mult × boss_power
WARDEN_SIZE_MULT = 1.7      # × ACOL_RADIUS
WARDEN_DMG_MULT = 1.2       # base × boss_power
WARDEN_ENRAGE_AT = 0.5      # fraction of max HP
WARDEN_ENRAGE_DMG = 1.3     # × on enrage
WARDEN_ENRAGE_SPEED = 1.25  # × on enrage
WARDEN_COLOR = (255, 96, 48)        # hot-iron accent
WARDEN_ENRAGE_COLOR = (255, 46, 46)  # enraged red
WARDEN_AURA_COLOR = (255, 150, 60)

# --- Colors (Night City retheme; spec §1-§5. Gameplay values above are
# untouched — these are presentation constants only.) ---
FLOOR_COLOR = (19, 24, 30)  # #13181E dark desaturated walkable asphalt
PILLAR_COLOR = (104, 110, 106)  # weathered concrete overpass pillar
PLAYER_COLOR = (232, 168, 56)  # #E8A838 amber-gold armored street jacket
DODGE_COLOR = (0, 229, 255)  # #00E5FF dash cyan
TELEGRAPH_RED = (255, 54, 54)  # #FF3636
PORTAL_COLOR = (255, 150, 60)  # spawn portal rune ring (§6.1)
PORTAL_CORE = (255, 233, 176)  # portal inner glyph
NUM_WHITE = (235, 242, 250)
NUM_GOLD = (255, 174, 43)  # #FFAE2B
NUM_ORANGE = (255, 150, 60)
NUM_RED = (255, 90, 80)