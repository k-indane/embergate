# ASHWAKE — Design Document (Candidate 2)

Top-down 2D action roguelite demo. Python 3.12 + pygame-ce, procedural art only (no asset files). One arena room, 4 waves, end screen. Target: seasoned gamers — fair but demanding; dodge i-frames are the core skill axis.

All times in seconds, distances in px, speeds in px/s. Ticks = 1/60 s fixed logic step.

---

## 1. Core fantasy & demo loop

You are an ember-knight clearing a sealed arena. Combat is a duel rhythm: read a telegraph, dodge through it with i-frames, punish during the enemy's recovery. Weapons are tools with distinct jobs (poke / duel / control); the heavy attack of each weapon answers a specific threat (crowd stagger, guard break, area denial).

Loop: **Start screen → Wave 1–4 → room clear → door opens + loot → walk through door → end screen (stats) → restart.**

- Room is 1280×720 canvas; playable arena rect (160, 90)–(1120, 630) i.e. 960×540, with 4 pillars (radius 22) at (400, 250), (880, 250), (400, 470), (880, 470). Door is a 90-px gap centered on the right wall at y=360.
- Player HP 100. Getting hit: 18–30 dmg per enemy hit + 0.3 s mercy invulnerability (blink). Death → restart from wave 1 (no meta systems).
- Enemy count on screen cap: 6; spawn queue trickles remainder so it never reads as a swarm-fest.

---

## 2. Player

### 2.1 Movement model

| Parameter | Value |
|---|---|
| Radius | 12 |
| Base speed | 260 |
| Acceleration toward desired velocity | 2600 |
| Deceleration (no input) | 3200 |
| Diagonal input normalization | yes |
| Collision | circle vs arena rect walls + pillars, resolved by axis-separated push-out |

Movement is velocity-approach: `desired = input_dir * 260`; current velocity moves toward desired at accel/decel rate. This gives a snappy but slightly weighty feel (~0.10 s to top speed).

### 2.2 Mouse aim

Aim vector = `mouse_pos - player_pos`, normalized. Aim does not affect movement (twin-stick). All weapon hitboxes/shapes resolve along the aim vector.

### 2.3 Dodge (Shift) — core mechanic

| Parameter | Value |
|---|---|
| Dash distance | 150 px over 0.18 s (constant-speed dash, not accel) |
| Direction | current input dir if held, else aim dir, else facing |
| I-frames | t = 0.02 → 0.20 of dodge start (0.18 s of invulnerability, covers full dash + 0.02 tail) |
| Cooldown | 0.85 s from dodge start (HUD ring shows it) |
| Cancel rules | Cancels any attack recovery/windup-in-progress EXCEPT a heavy attack's active frames (commitment: heavies can't be dodge-cancelled mid-swing, only after active frames end). Cannot be re-triggered during dodge. |
| Interaction with enemies | Enemy attacks do zero damage during i-frames; "perfect dodge" (i-frame active when an enemy attack's damage event would land within 40 px) grants +0.3 s cooldown refund and a 0.2 s slow-mo-free flash — reward signal only. |
| Interaction with attacks | Light attacks: dodge cancels recovery after the hit connects (animation-cancel window from first hit frame onward). Heavy: no cancel until active frames done. |

Design intent: dodge is off-cooldown more often than not (0.85 s vs typical enemy attack cadence 1.5–3 s), so skill = *timing* the dodge, not managing a resource. Perfect-dodge refund makes greedy punishes feel great.

---

## 3. Weapons

Input mapping: **LMB = light combo, RMB = heavy, E = weapon ability, Shift = dodge, 1/2/3 = swap weapon (Q cycles).** Each weapon is fully independent (its own combo state, cooldowns).

### 3.1 WEAPON 1 — "Repeater" (ranged, mouse-aimed)

Identity: fast poke weapon. Low damage per bullet, high uptime, rewards tracking moving targets.

**Light combo (3 hits, LMB, auto-chains while held or clicked):**

| Hit | Time from combo start | Damage | Shape | Notes |
|---|---|---|---|---|
| 1 | 0.00 | 7 | bullet r=4, speed 720 | single shot |
| 2 | 0.10 | 7 | bullet r=4, speed 720 | single shot, ±3° spread |
| 3 | 0.20 | 13 | bullet r=6, speed 760, **pierce (2 targets)** | combo finisher, 0.10 s recovery after |

Combo window: next light input within 0.35 s of previous hit advances the chain; else reset to hit 1. Knockback on hit: 40 px/s impulse.

**Heavy (RMB): "Breach Shot"** — 0.30 s windup (muzzle glow), then a 25° cone of 9 pellets, range 260 (fades), 6 dmg each, total knockback 220 px/s impulse, and applies **Guard Break**: staggers shielded/bracing enemies for 0.8 s and cancels any enemy windup hit by ≥3 pellets. Cooldown 2.5 s. Distinct feel: short-range burst that creates space, not a DPS button.

**Ability (E): "Overcharge"** — 8 s cooldown. For 1.5 s, light attacks fire at 2× rate as a 3-bullet spread (no combo chain, 5 dmg/bullet). Converts Repeater into suppression against a pushing brute.

### 3.2 WEAPON 2 — "Fang" (melee, forward-moving)

Identity: duel weapon. Every light hit steps the player forward; the combo is a spacing tool — you close distance on hits 1–2 and *choose* whether to commit hit 3.

**Light combo (3 hits, LMB):**

| Hit | Windup | Damage | Hitbox | Motion | Knockback |
|---|---|---|---|---|---|
| 1 "slash" | 0.06 s | 12 | arc r=46, ±55° around aim | +20 px lunge during active (0.08 s active) | 120 px/s |
| 2 "backhand" | 0.08 s | 12 | arc r=46, ±55°, mirrored swing visual | +20 px lunge | 120 px/s |
| 3 "thrust" | 0.14 s | 20 | rect 70×24 along aim (tip r=12) | +60 px lunge; hit stops player on target | 180 px/s + 0.4 s stagger on unarmored |

Each hit is a separate hitbox event (not one block). Chain window 0.40 s; after hit 3, 0.18 s recovery.

**Heavy (RMB): "Earthbreak"** — 0.40 s windup (overhead raise, red ground arc telegraph under player showing r=80), then slam: 30 dmg in r=80 circle centered 40 px ahead, radial knockback 300 px/s, and a lingering **shock ring** (expands 80→160 px over 0.25 s, 8 dmg + 0.6 s slow 40%). Cooldown 3.5 s. Distinct effect: area control + slow, answers crowds.

**Ability (E): "Whirl"** — 6 s cooldown. 360° spin: r=60, 16 dmg to all, pulls enemies 100 px toward player over 0.2 s, then 0.3 s recovery (dodge-cancellable). Escape tool when surrounded.

### 3.3 WEAPON 3 — "Emberweave" (mage spell weapon)

Identity: control weapon. No melee. Light hits each apply a *different status*; damage is the lowest of the three. Mana-free; instead each light hit has a small cast cost of recovery time.

**Light combo (3 hits, LMB) — three different spells:**

| Hit | Cast | Damage | Projectile/shape | Status effect |
|---|---|---|---|---|
| 1 "Ember orb" | 0.10 s | 9 | orb r=8, speed 380, explodes on hit/expire: r=40 splash | **Burn**: 4 dmg/s for 2.0 s (stacks refresh, not stack) |
| 2 "Frost shard" | 0.08 s | 8 | fast thin shard r=3, speed 900, range 420 | **Chill**: −35% enemy move/attack speed for 1.5 s |
| 3 "Spark lattice" | 0.16 s | 10 | instant beam r=4 line to first enemy ≤300 px, chains to 2 more within 140 px, 7 dmg per chain target | **Mark**: marked enemy takes +25% damage from all sources for 2.5 s |

Chain window 0.45 s. Distinct: splash vs slow-projectile vs instant chain — three shapes, three statuses.

**Heavy (RMB): "Cinder Nova"** — 0.50 s windup (player-centered r=110 telegraph ring pulses), then expanding ring 0→110 px over 0.15 s: 24 dmg, knockback 260 px/s, applies Burn to all hit. Cooldown 4.0 s. Distinct: self-centered AoE that creates space around the mage.

**Ability (E): "Blink"** — 4 s cooldown. Teleport 180 px toward cursor (clamped to arena), leaves a burn trail (r=20 segments, 3 dmg, 0.5 s). Mobility answer for the lowest-HP-ish playstyle (mage still has 100 HP but no melee escape).

**Weapon identity matrix (must not feel the same):**

| | Repeater | Fang | Emberweave |
|---|---|---|---|
| Range | long poke | medium lunge | mixed |
| Damage/hit | 7–13 | 12–20 | 8–10 |
| Heavy role | guard break/burst | crowd slow/shock | self-centered nova |
| Ability role | suppression DPS | anti-surround pull | repositioning |
| Status effects | none | stagger/slow | burn/chill/mark |

---

## 4. Enemy roster

All enemies: circle bodies, procedural shapes, HP bars above head, telegraph flashes in enemy color before attacks. Global rule: **enemies never deal damage during player i-frames, and their attack damage events check player i-frames at the moment the hitbox is active.**

### 4.1 "Stalker" (ranged) — r=13, HP 30, speed 150

Keeps a 260–380 px band from the player, strafes, fires aimed bolts.

Attack: **Aimed bolt** — windup 0.65 s with a visible thin aim line (red, alpha ramps 0→0.7) toward player position *locked at windup start* (not tracking — dodgeable by design), then bolt r=5 speed 480, 14 dmg. Cooldown between shots 1.4 s.

AI state machine:

| State | Entry | Behavior | Exit |
|---|---|---|---|
| IDLE | spawn | fade in 0.4 s, no action | player within 500 → CHASE |
| RANGE | player in band | move to keep dist 260–380; strafe perpendicular at 0.7×speed, direction flips every 1.2 s | dist >450 → CLOSE; shot ready + los clear + 0.5 s since last strafe flip → AIM |
| CLOSE | dist >450 | move directly toward player at full speed | dist ≤380 → RANGE |
| AIM | shot ready | 0.65 s windup, lock aim vector, stand still | windup done → FIRE |
| FIRE | windup done | spawn bolt | → EVADE |
| EVADE | after firing | 30% chance: 0.3 s perpendicular strafe-dash 60 px (cooldown 2.0 s); else drift | 0.5 s → RANGE |
| DODGE_REACT | player weapon windup detected within 220 px AND stalker's own shot not ready | 45% chance strafe-dash perpendicular 80 px over 0.25 s (cooldown 1.5 s); never dodges more than twice in 4 s | → previous state |
| STAGGER | hit by Breach Shot guard break / thrust stagger | no actions | 0.8 s → RANGE |
| DEAD | HP ≤0 | death burst, drop coins | — |

Separation: enemies repel each other with 120 px/s push when closer than 34 px (sum of radii + 8).

### 4.2 "Brute" (melee) — r=20, HP 70, speed 120 (170 when chasing far)

Charges in, telegraphs a wide slash, recovers visibly. Punish window is its long recovery.

Attacks:

| Attack | Range | Windup | Hitbox | Damage | Recovery | Cooldown |
|---|---|---|---|---|---|---|
| Slash | ≤60 px | 0.50 s — orange arc telegraph flashes under player showing the arc sector | arc r=70, ±65° | 18 | 0.70 s (vulnerable, defenseless pose) | 1.6 s |
| Charge | 180–420 px, 20% pick when slash out of range | 0.40 s — body crouch + dust particles | moving body r=20 at speed 420 for 0.55 s; hits on contact, 22 dmg, knockback 250; stops on wall/pillar hit (stuns itself 0.8 s) | 22 | 0.50 s | 4.0 s |

AI state machine:

| State | Entry | Behavior | Exit |
|---|---|---|---|
| IDLE | spawn | fade in | player within 550 → CHASE |
| CHASE | player in 60–550 px | move toward player at chase speed; if dist 180–420 and charge ready, 20% pick → CHARGE_WINDUP | dist ≤60 → SLASH_WINDUP; charge picked → CHARGE_WINDUP |
| SLASH_WINDUP | — | 0.50 s stand-still telegraph | done → SLASH |
| SLASH | — | active hitbox 0.10 s, slash toward locked aim | → RECOVER |
| CHARGE_WINDUP | — | 0.40 s crouch | done → CHARGE (locks direction) |
| CHARGE | — | move at 420 toward locked dir; contact hit once | 0.55 s elapsed or wall hit → RECOVER (wall hit → STUN 0.8 s) |
| RECOVER | after any attack | stand still, no actions, visible "open" pose | cooldown/timer done → CHASE |
| SIDESTEP | player melee windup detected ≤90 px | 35% chance (cooldown 2.0 s): perpendicular dash 70 px over 0.2 s; if player is *committing* a thrust (Fang hit-3 windup), chance rises to 55% — reads as "the brute respects the poke" | → CHASE |
| STAGGER | thrust stagger / guard break | stand still | 0.8 s → CHASE |
| DEAD | HP ≤0 | burst + coins | — |

Duel-read rule: only one Brute may be in SLASH_WINDUP/CHARGE at a time per 1.5 s window (attack tokens); others wait in CHASE/strafe. This keeps multi-brute fights legible.

### 4.3 Wave-4 elite — "Warden" (brute variant) — r=26, HP 220, speed 110

Same slash/charge with 1.3× radii and +40% damage, plus:

- **Frontal brace**: while not staggered, damage from the front 120° arc is reduced 60% and windups cannot be interrupted except by Breach Shot guard break (≥3 pellets) or two thrust staggers within 1.0 s. Teaches: use heavy / break the guard, then punish.
- Telegraph times unchanged (fairness), but slash arc r=90.

---

## 5. Room, waves, loot, door

### 5.1 Spawn plan (4 waves, on-screen cap 6)

| Wave | Composition | Spawn pattern | Target time |
|---|---|---|---|
| 1 | 4 Stalkers | 2 at once from 4 edge points, remaining 2 trickle at 4 s intervals | ~45 s |
| 2 | 3 Brutes + 2 Stalkers | Brutes from left/top edges in pairs (token rule applies), Stalkers from right | ~70 s |
| 3 | 5 Brutes + 3 Stalkers | Brutes staggered (max 2 attacking simultaneously enforced by tokens), Stalkers use pillars for cover positioning | ~90 s |
| 4 | Warden + 2 Stalkers | Warden center-top fade-in 1.0 s with roar SFX + shake; Stalkers flank | ~90 s |

Wave transition: 2.5 s breather, HUD banner "WAVE n", heal +10 HP per wave clear (capped 100).

Difficulty knobs for a seasoned gamer: enemy projectiles are dodgeable-but-fast, melee windups are readable but recovery windows are short (0.5–0.7 s), Warden forces weapon variety. Player never gets hit by more than one enemy attack event within 0.3 s (mercy i-frames).

### 5.2 Loot & door

- Every enemy death drops 2–4 coins (r=5, value 1/2/5 by enemy type: Stalker 1, Brute 2, Warden 20), magnet-attracted within 70 px of player, fly-to-player at 400 px/s.
- On room clear: door (right wall gap) slides open with SFX + shake; a **loot cache** spawns at arena center: 25 coins + one **Ember Flask** pickup (heals 40). Walking within 20 px auto-collects.
- Door is walkable only after clear; entering it triggers END state.

### 5.3 End screen

Stats panel over dimmed arena: time, kills by type, coins collected, damage taken, dodges performed, perfect dodges. Buttons: [R] Restart, [Esc] Quit. Restart re-seeds the room fresh (no persistence).

---

## 6. Game feel spec

| Effect | Trigger | Value |
|---|---|---|
| Hitstop | any player hit lands | freeze 0.06 s (logic pause, render continues) |
| Hitstop | heavy kill or Warden brace-break | 0.12 s |
| Screen shake | light hit | amp 3 px, 0.10 s |
| Screen shake | heavy/AoE/nova | amp 8 px, 0.22 s, decaying |
| Screen shake | player hit | amp 10 px, 0.30 s + red vignette flash 0.2 s |
| Screen shake | Warden spawn / door open | amp 6 px, 0.5 s |
| Particles | hit spark | 6 particles, enemy color, life 0.25 s, speed 120–260 |
| Particles | death burst | 18 particles + 1 ring flash |
| Particles | dash trail | 4 ghost afterimages at 0.04 s spacing during dodge |
| Particles | burn | 2 flame pixels/s per burning enemy |
| Telegraphs | melee windup | enemy-tinted sector/arc drawn under player, alpha pulse 4 Hz |
| Telegraphs | Stalker aim | thin red line, alpha 0→0.7 over windup |
| Telegraphs | player heavy windups | ground ring/arc showing heavy AoE before it fires |
| Audio (procedural, pygame.sndarray/mixer, no files) | shots/slashes/hits/explosions/dodge/coin/door/wave/roar | synthesized: square blips (shots), noise bursts w/ lowpass envelope (hits/slashes), sine sweep (dodge whoosh), triangle arpeggio (coin), low sawtooth (Warden roar). Master volume 0.6, each cue ≤0.3 s. |

---

## 7. pygame-ce implementation plan

### 7.1 Module layout

```
second_game/
  main.py            # entry, window, bootstrap
  config.py          # ALL tunables (tables below as dicts/constants)
  game.py            # Game class: state machine MENU/PLAY/WAVE_INTERMISSION/CLEAR/END
  entities.py        # Player, Enemy base, Stalker, Brute, Warden, projectiles, coins, pickups
  weapons.py         # Weapon defs (data), combo state machines, hitbox resolution
  ai.py              # Enemy AI state machines (data-driven per type)
  effects.py         # particles, hitstop manager, screen shake, floating damage text
  ui.py              # HUD (HP, dodge cooldown ring, weapon slots, wave banner), end screen
  audio.py           # procedural SFX synthesis + playback
  art.py             # procedural surfaces: player, enemies, pillars, floor grid, glow sprites
tests/
  test_physics.py test_dodge.py test_weapons.py test_ai.py test_waves.py test_collision.py test_smoke.py
```

### 7.2 Architecture

- **Fixed timestep**: accumulator loop, logic dt = 1/60, max 5 catch-up steps per frame; render once per present. Hitstop implemented as `Effects.freeze_until` — logic updates skip entity updates while frozen (particles/timers still tick on real time).
- **Entities**: plain classes with `update(dt, world)` and `radius/pos/vel`; no ECS. World object holds lists: `enemies, projectiles, coins, pickups, particles` and provides `circle_hits(pos, r)` query.
- **Collision**: circle-circle for entity/projectile hits; circle-vs-rect (walls, pillars) resolved by smallest-penetration axis push-out; bullets use swept segment-vs-circle (prev→cur position) so 720+ px/s projectiles never tunnel. Melee arcs = angle test + radius test against aim vector.
- **Data-driven weapons/enemies**: weapon and enemy stats live in `config.py` dicts; state machines are small dict-of-state tables `{state: (enter, update, exit_conditions)}` so tests can drive them directly.
- **Determinism for tests**: `random.Random(seed)` injected everywhere; tests seed it.

### 7.3 Tunables table (config.py, excerpt)

```python
PLAYER = dict(radius=12, speed=260, accel=2600, decel=3200, hp=100,
              dodge_dist=150, dodge_time=0.18, iframe=(0.02, 0.20),
              dodge_cd=0.85, mercy_invuln=0.30)
STALKER = dict(radius=13, hp=30, speed=150, bolt_speed=480, bolt_dmg=14,
               aim_time=0.65, shot_cd=1.4, band=(260, 380), dodge_cd=1.5)
BRUTE = dict(radius=20, hp=70, speed=120, chase_speed=170,
             slash=dict(windup=0.50, r=70, arc=65, dmg=18, recover=0.70, cd=1.6),
             charge=dict(windup=0.40, speed=420, dur=0.55, dmg=22, cd=4.0))
WARDEN = dict(radius=26, hp=220, speed=110, brace_arc=120, brace_reduction=0.6)
WEAPONS = {...}  # per-hit tables exactly as §3
WAVES = [...]    # spawn plan exactly as §5.1
```

### 7.4 Data shapes

- Projectile: `{pos, vel, radius, dmg, owner, pierce, on_hit: callable, life, status}`.
- Enemy AI state: enum string in `enemy.state`, timers as floats on the enemy.
- Damage events: `apply_damage(target, amount, source, knockback_vec)` — single funnel where i-frames, mercy invuln, brace reduction, Mark bonus, and hitstop/shake hooks all live.

---

## 8. Verification plan

All headless tests run with `SDL_VIDEODRIVER=dummy`, seeded RNG, and the fixed-timestep loop driven manually (no real clock).

| Mechanic | pytest approach |
|---|---|
| Movement physics | step N ticks with input dir; assert velocity approaches 260 within 8 ticks, decel to 0 in ~6 ticks, diagonal normalized (|v| ≤ 260·√2 tolerance) |
| Dodge i-frames | place enemy bolt overlapping player mid-dodge → assert 0 damage; outside i-frame window → assert damage; assert cooldown blocks re-dodge; assert heavy active frames not dodge-cancelled |
| Weapon timing | drive LMB/RMB input script; assert per-hit damage order (7,7,13), combo resets after 0.35 s gap, heavy windup delay honored, Breach Shot breaks Warden brace (assert brace reduction bypassed) |
| Enemy AI | scripted player positions; assert Stalker stays in band, fires only after 0.65 s windup with locked vector; assert Brute uses attack tokens (never 2 slashes in window); assert SIDESTEP triggers on detected melee windup with seeded probability |
| Waves/flow | simulate kill-all → assert door opens, cache spawns, walking into door → END state, stats populated |
| Collision | swept bullet vs circle at 900 px/s doesn't tunnel; pillar push-out leaves entity outside rect |
| Smoke | `main.py --smoke` boots game, runs 600 logic ticks with scripted input, exits 0 (CI gate) |

Visual pass (manual/scripted): capture screenshots at each wave + during telegraphs + end screen via a `--screenshot` debug hook; check telegraph readability, hitstop/shake presence (assert effects fired via effect manager counters in test mode).

---

## 9. Rationale (<120 words)

Dodge-first design: one cooldown (0.85 s) and generous i-frames make timing the only skill barrier, with perfect-dodge refunds rewarding aggression. Three weapons map to three combat jobs (poke/duel/control) with orthogonal heavy effects so weapon choice is situational, not cosmetic. Enemy AI uses locked-vector telegraphs and attack tokens so fights read as duels even at 6 entities. Rejected: mana/resource systems (adds bookkeeping, not skill), random rooms (scope), boss phases beyond Warden brace (demo length), tracking projectiles (undodgeable = unfair). Every number is tunable in config.py for playtest iteration.