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
LOOT_COINS = {
    "stalker": (2, 1), "hexcaller": (3, 2), "acolyte": (4, 3),
    "cinder": (3, 2), "bulwark": (6, 4), "siphon": (4, 3),
    "splitter": (2, 1), "shardling": (1, 1), "hookline": (3, 2),
    "deadbolt": (3, 2), "nexus": (5, 3),
    # The final boss pays like one (2026-12-21 addendum); the room-clear
    # coin burst sweeps it up with everything else on the floor.
    "emberwright": (8, 5),
}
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
# --- Supply posts (rooms 7/14/19) + the gatekeeper (long-run addendum) ---
SHOP_DOOR_DELAY = 1.2         # a post opens its doors this long after entry
SHOP_INTERACT_RANGE = 120.0   # player must be this close to trade
WARDEN_GATEKEEPER_HP_MULT = 0.5   # the mid-run Warden is a scaled check
WARDEN_GATEKEEPER_DMG_MULT = 0.7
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

# --- The Emberwright — the final boss (room 20; 2026-12-21 addendum) ---
# The smith who forged every gate in the run. Unique chassis (furnace
# torso, crucible core, forge-hammer, orbiting gate-frames), three
# acts, seven moves, a spoken intro cutscene, and far more HP than the
# Warden: the run's ultimate check, harder than any boss before it.
# HP: × ACOL_HP × status_mult × EMBERWRIGHT_HP_MULT × boss_power
# (~1.5× the Warden at default settings — a deliberately long fight).
EMBERWRIGHT_HP_MULT = 9.0
EMBERWRIGHT_SIZE_MULT = 1.9       # × ACOL_RADIUS (~34 px hull)
EMBERWRIGHT_DMG_MULT = 1.15       # base × boss_power
EMBERWRIGHT_WALK = 95.0
EMBERWRIGHT_STRAFE_SPEED = 110.0
EMBERWRIGHT_STRAFE_RADIUS = 210.0
# Acts: phase 2 at 66% (the reforging: summons + nova), phase 3 at
# 33% (white-hot: meteors, faster cooldowns, hammer chains). The boss
# bar shows the thresholds as PHASE_MARKS ticks.
EMBERWRIGHT_PHASE2_AT = 0.66
EMBERWRIGHT_PHASE3_AT = 0.33
EMBERWRIGHT_PHASE3_CD_MULT = 0.65   # cooldowns in the last act
# Move 1 — Anvil Slam: the hammer sweep (sector melee).
EMBERWRIGHT_SLAM_RANGE = 105.0
EMBERWRIGHT_SLAM_WINDUP = 0.62
EMBERWRIGHT_SLAM_ACTIVE = 0.12
EMBERWRIGHT_SLAM_ARC = 100.0
EMBERWRIGHT_SLAM_RADIUS = 112.0
EMBERWRIGHT_SLAM_DAMAGE = 17.0
EMBERWRIGHT_SLAM_KB = 280.0
EMBERWRIGHT_SLAM_CD = 2.6
EMBERWRIGHT_SLAM_RECOVER = 0.55
# Move 2 — Gate-Shard Volley: a parryable fan of forge shards (the
# run's ricochet mechanic answers it: a dodge bats them back).
EMBERWRIGHT_SHARD_COUNT = (5, 7, 9)   # per phase
EMBERWRIGHT_SHARD_WINDUP = 0.50
EMBERWRIGHT_SHARD_SPEED = 380.0
EMBERWRIGHT_SHARD_RADIUS = 6.0
EMBERWRIGHT_SHARD_DAMAGE = 9.0
EMBERWRIGHT_SHARD_KB = 140.0
EMBERWRIGHT_SHARD_LIFETIME = 1.7
EMBERWRIGHT_SHARD_CD = 3.4
EMBERWRIGHT_SHARD_SPREAD = 64.0       # total fan arc, degrees
# Move 3 — Temper Strike: a committed dash that trails fire; the wall
# stop staggers him (the punish window, same contract as the charge).
EMBERWRIGHT_STRIKE_RANGE_LO = 240.0
EMBERWRIGHT_STRIKE_RANGE_HI = 520.0
EMBERWRIGHT_STRIKE_WINDUP = 0.45
EMBERWRIGHT_STRIKE_SPEED = 520.0
EMBERWRIGHT_STRIKE_TIME = 0.50
EMBERWRIGHT_STRIKE_DAMAGE = 14.0
EMBERWRIGHT_STRIKE_KB = 260.0
EMBERWRIGHT_STRIKE_CD = 5.0
EMBERWRIGHT_STRIKE_TRAIL_EVERY = 0.14  # s between trail scorch drops
EMBERWRIGHT_TRAIL_RADIUS = 34.0
EMBERWRIGHT_TRAIL_LIFE = 2.2
EMBERWRIGHT_TRAIL_TICK = 0.5
EMBERWRIGHT_TRAIL_DAMAGE = 3.0
# Move 4 — Forge Nova (phase 2+): the crucible vents; an expanding
# ring bands the room. Dodge i-frames pass through it (perfect-dodge
# showcase); the windup is the tell.
EMBERWRIGHT_NOVA_WINDUP = 0.80
EMBERWRIGHT_NOVA_TIME = 0.95
EMBERWRIGHT_NOVA_MAX = 330.0
EMBERWRIGHT_NOVA_BAND = 26.0
EMBERWRIGHT_NOVA_DAMAGE = 15.0
EMBERWRIGHT_NOVA_KB = 300.0
EMBERWRIGHT_NOVA_CD = 6.5
# Move 5 — Shard Call (phase 2+): the orbiting gate-frames give birth
# to shard sentinels. Capped so the duel stays a duel.
EMBERWRIGHT_SUMMON_CD = 9.0
EMBERWRIGHT_SUMMON_COUNT = 2
EMBERWRIGHT_SUMMON_ALIVE_CAP = 3
# Move 6 — Meteor Forge (phase 3): the sky of the hall rains forged
# metal; telegraphed impacts leave ember pools.
EMBERWRIGHT_METEOR_WINDUP = 0.70
EMBERWRIGHT_METEOR_COUNT = 6
EMBERWRIGHT_METEOR_FUSE = (0.9, 2.4)   # stagger window, seconds
EMBERWRIGHT_METEOR_RADIUS = 55.0
EMBERWRIGHT_METEOR_DAMAGE = 12.0
EMBERWRIGHT_METEOR_KB = 220.0
EMBERWRIGHT_METEOR_SCORCH_RADIUS = 42.0
EMBERWRIGHT_METEOR_SCORCH_LIFE = 2.6
EMBERWRIGHT_METEOR_SCORCH_TICK = 0.5
EMBERWRIGHT_METEOR_SCORCH_DAMAGE = 3.0
EMBERWRIGHT_METEOR_CD = 7.5
# The Making (<15% HP, once): the last-act hammer chain — after a
# slam there is a chance to wind up immediately again.
EMBERWRIGHT_MAKING_AT = 0.15
EMBERWRIGHT_MAKING_CHAIN_CHANCE = 0.6
# Palette: forge gold over dark iron; white-hot in the last act.
EMBERWRIGHT_COLOR = (255, 176, 58)        # forge-gold accent
EMBERWRIGHT_CORE_COLOR = (255, 214, 120)  # crucible core
EMBERWRIGHT_PHASE3_COLOR = (226, 238, 255)  # white-hot shift
EMBERWRIGHT_AURA_COLOR = (255, 190, 90)
EMBERWRIGHT_SHARD_COLOR = (255, 205, 110)
# The intro cutscene: fixed schedule, no RNG. Beats are (speaker,
# line, seconds); the hammer strike and the rise land inside them.
CUTSCENE_DARK_TIME = 1.4          # doors seal, the hall goes dark
CUTSCENE_RISE_TIME = 1.8          # the Emberwright rises from the anvil
CUTSCENE_STRIKE_TIME = 1.0        # the hammer falls: flash + shake
CUTSCENE_REVEAL_TIME = 1.6        # name card + boss bar
CUTSCENE_SKIP_KEYS = "e"          # documented on-screen: "E — skip"

# --- Taunt captions (operator ask: small text above an enemy's head) ---
# Each kind owns a personality line pool (enemies.py TAUNTS). A first
# caption lands a couple of seconds after materialization, then one
# every TAUNT_GAP_RANGE seconds; at most TAUNT_MAX_ACTIVE captions are
# on screen at once so the floor never walls of text. The taunt RNG is
# a private per-enemy Random seeded off the run seed — it never draws
# from game.rng, so simulation determinism is untouched.
TAUNT_TIME = 2.4               # caption on-screen seconds
TAUNT_FIRST_RANGE = (2.0, 5.0)  # first greeting after materialization
TAUNT_GAP_RANGE = (7.0, 13.0)   # gap between later captions
TAUNT_MAX_ACTIVE = 2            # global simultaneous-caption cap
TAUNT_RETRY = 1.0                # defer when another caption is live
TAUNT_ELITE_INTERVAL_MULT = 0.75  # elites talk more

# --- Cinder: unstable suicide racer (melee / exploder) ---
CINDER_HP = 30
CINDER_RADIUS = 11.0
CINDER_COLOR = (255, 84, 54)      # ember crimson
CINDER_WALK = 205.0
CINDER_FUSE_RANGE = 62.0
CINDER_FUSE_WINDUP = 0.50
CINDER_BLAST_RADIUS = 74.0
CINDER_BLAST_DAMAGE = 18.0
CINDER_BLAST_KB = 260.0
CINDER_DEATH_RADIUS = 40.0        # the dead-man's switch is smaller AND
CINDER_DEATH_DAMAGE = 10.0        # shorter than blade reach: a melee
                                  # kill at full extension stays safe
CINDER_SCORCH_RADIUS = 46.0
CINDER_SCORCH_LIFE = 3.0
CINDER_SCORCH_TICK = 0.5
CINDER_SCORCH_DAMAGE = 3.0
CINDER_RECOVER = 0.40

# --- Bulwark: shielded line-bot (tank melee) ---
BULWARK_HP = 120
BULWARK_RADIUS = 20.0
BULWARK_COLOR = (96, 160, 255)    # steel blue
BULWARK_WALK = 92.0
BULWARK_SHIELD_REDUCTION = 0.55   # frontal damage cut while shielded
BULWARK_SHIELD_FRONT_DOT = -0.20  # kb_dir·shield_dir at/below = frontal
BULWARK_SHIELD_BREAK = 3.0        # stagger drops the shield this long
BULWARK_SHOVE_RANGE = 84.0
BULWARK_SHOVE_WINDUP = 0.55
BULWARK_SHOVE_ACTIVE = 0.10
BULWARK_SHOVE_ARC = 110.0
BULWARK_SHOVE_RADIUS = 92.0
BULWARK_SHOVE_DAMAGE = 16.0
BULWARK_SHOVE_KB = 320.0
BULWARK_SHOVE_CD = 1.7
BULWARK_SHOVE_RECOVER = 0.55
BULWARK_STRAFE_RADIUS = 110.0
BULWARK_STRAFE_SPEED = 80.0

# --- Siphon: leech caster (ranged drain beam) ---
SIPHON_HP = 45
SIPHON_RADIUS = 12.0
SIPHON_COLOR = (255, 63, 164)     # neon pink
SIPHON_WALK = 115.0
SIPHON_RETREAT = 140.0
SIPHON_STRAFE = 90.0
SIPHON_RETREAT_BELOW = 210.0
SIPHON_RETREAT_STOP = 280.0
SIPHON_APPROACH_ABOVE = 470.0
SIPHON_ENGAGE_LO = 230.0
SIPHON_ENGAGE_HI = 430.0
SIPHON_CORNERED_WALL = 40.0
SIPHON_DRAIN_WINDUP = 0.55
SIPHON_DRAIN_LOCK_AT = 0.60       # beam angle locks here (dodge window)
SIPHON_BEAM_TIME = 1.4
SIPHON_BEAM_LEN = 430.0
SIPHON_BEAM_HW = 9.0
SIPHON_BEAM_TICK = 0.35
SIPHON_BEAM_DAMAGE = 5.0
SIPHON_LEECH = 0.8                # healed per point of damage drained
SIPHON_DRAIN_CD = 3.4
SIPHON_DRAIN_RECOVER = 0.30
SIPHON_EVADE_CHANCE = 0.55
SIPHON_EVADE_RANGE = 200.0
SIPHON_EVADE_TIME = 0.16
SIPHON_EVADE_SPEED = 460.0
SIPHON_EVADE_COOLDOWN = 1.3

# --- Splitter: mitosis bruiser (melee, divides on death) ---
SPLIT_HP = 55
SPLIT_RADIUS = 15.0
SPLIT_COLOR = (0, 255, 210)       # turquoise membrane
SPLIT_WALK = 140.0
SPLIT_ORBIT_SPEED = 150.0
SPLIT_ORBIT_LO = 46.0
SPLIT_ORBIT_HI = 84.0
SPLIT_LASH_RANGE = 62.0
SPLIT_LASH_WINDUP = 0.32
SPLIT_LASH_ARC = 95.0
SPLIT_LASH_RADIUS = 60.0
SPLIT_LASH_DAMAGE = 9.0
SPLIT_LASH_KB = 150.0
SPLIT_LASH_CD = 1.3
SPLIT_LASH_RECOVER = 0.35
SPLIT_CHILDREN = 2
SPLIT_CHILD_OFFSET = 26.0

# --- Shardling: Splitter offspring (tiny fast melee; never in plans) ---
SHARD_HP = 12
SHARD_RADIUS = 8.0
SHARD_COLOR = (140, 255, 230)
SHARD_CHASE = 235.0
SHARD_ORBIT = 205.0
SHARD_ORBIT_LO = 34.0
SHARD_ORBIT_HI = 64.0
SHARD_FLIP_RANGE = (0.7, 1.2)
SHARD_APPROACH_RANGE = 220.0
SHARD_NIP_RANGE = 110.0
SHARD_NIP_WINDUP = 0.22
SHARD_NIP_SPEED = 430.0
SHARD_NIP_TIME = 0.16
SHARD_NIP_DAMAGE = 6.0
SHARD_NIP_KB = 110.0
SHARD_NIP_CD = 1.6
SHARD_NIP_RECOVER = 0.30

# --- Hookline: chain grappler (mid-range pull + bash) ---
HOOK_HP = 60
HOOK_RADIUS = 14.0
HOOK_COLOR = (255, 208, 48)       # signal yellow
HOOK_WALK = 135.0
HOOK_STRAFE = 100.0
HOOK_HOOK_LO = 150.0
HOOK_HOOK_HI = 340.0
HOOK_HOOK_WINDUP = 0.40
HOOK_HOOK_RECOVER = 0.35
HOOK_PROJ_SPEED = 480.0
HOOK_PROJ_RADIUS = 6.0
HOOK_PROJ_DAMAGE = 3.0
HOOK_PULL_KB = 380.0              # the reel-in: strong pull toward it
HOOK_PROJ_LIFETIME = 0.75
HOOK_CD = 2.6
HOOK_BASH_RANGE = 105.0
HOOK_BASH_REACH = 32.0            # bash radius = chassis + reach
HOOK_BASH_WINDUP = 0.42
HOOK_BASH_ACTIVE = 0.12
HOOK_BASH_DAMAGE = 14.0
HOOK_BASH_KB = 230.0
HOOK_BASH_CD = 1.8
HOOK_BASH_RECOVER = 0.50
HOOK_COMBO_WINDOW = 1.0           # bash follows a landed hook
HOOK_EVADE_RANGE = 180.0
HOOK_EVADE_CHANCE = 0.35
HOOK_EVADE_TIME = 0.16
HOOK_EVADE_SPEED = 300.0
HOOK_EVADE_COOLDOWN = 1.0

# --- Deadbolt: long-range marksman (ranged sniper) ---
DEAD_HP = 34
DEAD_RADIUS = 12.0
DEAD_COLOR = (63, 224, 255)       # ice cyan
DEAD_WALK = 105.0
DEAD_RETREAT = 130.0
DEAD_STRAFE = 85.0
DEAD_RETREAT_BELOW = 290.0
DEAD_RETREAT_STOP = 360.0
DEAD_APPROACH_ABOVE = 560.0
DEAD_CORNERED_WALL = 40.0
DEAD_SCOPE_WINDUP = 0.95
DEAD_SCOPE_LOCK_AT = 0.55         # laser lock; the rest is the dodge window
DEAD_SHOT_RANGE = 640.0
DEAD_SHOT_SPEED = 760.0
DEAD_SHOT_RADIUS = 5.0
DEAD_SHOT_DAMAGE = 15.0
DEAD_SHOT_KB = 150.0
DEAD_SHOT_LIFETIME = 1.1
DEAD_SCOPE_CD = 3.2
DEAD_SCOPE_RECOVER = 0.35
DEAD_EVADE_CHANCE = 0.25
DEAD_EVADE_RANGE = 220.0
DEAD_EVADE_TIME = 0.15
DEAD_EVADE_SPEED = 420.0
DEAD_EVADE_COOLDOWN = 1.4

# --- Nexus: summoner cantor (caster, chants Stalkers out of portals) ---
NEXUS_HP = 50
NEXUS_RADIUS = 13.0
NEXUS_COLOR = (255, 240, 200)     # warm-white robe, gold halo
NEXUS_WALK = 100.0
NEXUS_RETREAT = 125.0
NEXUS_STRAFE = 85.0
NEXUS_RETREAT_BELOW = 230.0
NEXUS_RETREAT_STOP = 300.0
NEXUS_APPROACH_ABOVE = 480.0
NEXUS_SUMMON_WINDUP = 0.70
NEXUS_SUMMON_CD = 6.5
NEXUS_SUMMON_OFFSET = (70.0, 130.0)
NEXUS_SUMMON_MIN_DIST = 140.0     # never chant in the player's face
NEXUS_ZAP_RANGE = 190.0
NEXUS_ZAP_WINDUP = 0.40
NEXUS_ZAP_SPEED = 340.0
NEXUS_ZAP_RADIUS = 6.0
NEXUS_ZAP_DAMAGE = 8.0
NEXUS_ZAP_KB = 90.0
NEXUS_ZAP_CD = 2.2
NEXUS_ZAP_RECOVER = 0.25
NEXUS_ZAP_LIFETIME = 1.2
NEXUS_EVADE_CHANCE = 0.30       # the cantor warps a hop off a rusher
NEXUS_EVADE_RANGE = 160.0
NEXUS_EVADE_TIME = 0.16
NEXUS_EVADE_SPEED = 430.0
NEXUS_EVADE_COOLDOWN = 1.4

# --- Crafted flames (Embergate "Ember & Flame" addendum) ---
# The catalog lives in game/systems/flames.py (registry + event
# handlers); these are the numeric effects the handlers apply.
FLAME_REAPER_RADIUS = 46.0    # pyre reaper: ember pool size
FLAME_REAPER_LIFE = 2.5       # ...pool lifetime
FLAME_REAPER_TICK = 0.5       # ...tick interval
FLAME_REAPER_DAMAGE = 3.0     # ...damage per tick
FLAME_SLIPSTREAM_MULT = 1.25  # dodge end: move-speed burst
FLAME_SLIPSTREAM_DUR = 1.2
FLAME_HEAD_START_MULT = 1.20  # room entry: move-speed warm-up
FLAME_HEAD_START_DUR = 3.0
FLAME_VELOCITY_MULT = 1.30    # dash start: dodge-speed boost
FLAME_CLOCKWORK_RIPOSTE = 0.6  # perfect dodge: extra riposte window
FLAME_FEATHER_STEP_MULT = 0.75  # dodge end: cooldown cut multiplier
FLAME_GEAR_GRIND_CD = 0.08    # landed hit: dodge-cooldown shave
FLAME_FLEETFOOT_CHARGES = 1   # passive: extra dash charge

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