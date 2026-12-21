# EMBERGATE — Design Candidate 3
Top-down 2D action roguelite demo. Python + pygame-ce, Windows 11, procedural art only (no asset files).
Working title: **EMBERGATE — Trial Room**. One arena room, four waves, three weapons, dodge-centric combat.

---

## 1. Core fantasy and demo loop

**Fantasy:** You are the last Ember Knight holding all three disciplines at once — repeater, blade, staff.
Nothing in the room respects your armor: enemy windups are read, dodged *through*, and punished.
Weapon swapping is tactical (each discipline owns a different range/shape), but the universal skill
axis is the **Shift dodge**: i-frames, cancel rules, and a whiff-punish rule that rewards dodging
*through* attacks rather than away from them.

**Demo loop (target 3–6 min for a seasoned gamer):**

| Step | What happens | Duration |
|---|---|---|
| 0 | Title screen (one key: start) | — |
| 1 | Player spawns center-left of arena; HUD shows wave 1 | 1.0 s |
| 2 | Waves 1–4: spawn portals telegraph 0.6 s, enemies materialize and duel | ~40–70 s/wave |
| 3 | Wave 4 cleared → loot burst at arena center (60 money + 1 heart), door opens (0.8 s anim) | 2.0 s |
| 4 | Player walks into door rect, holds 0.3 s | — |
| 5 | End screen: time, kills, damage taken, dodges, perfect dodges, money, rank S/A/B/C; `R` restarts | — |

**Rank thresholds:** S: time ≤ 240 s AND damage taken ≤ 20. A: ≤ 320 s AND ≤ 45. B: ≤ 480 s. Else C.

---

## 2. Controls

| Input | Action |
|---|---|
| WASD | Move (8-directional, acceleration-based) |
| Mouse | Aim (all attacks fire/face the aim vector; movement is independent — twin-stick) |
| LMB | Light attack (3-hit combo per weapon) |
| RMB | Heavy attack (per weapon, cooldown-gated) |
| Q | Weapon-specific ability (per weapon, cooldown-gated) |
| Shift | Dodge (i-frames, cooldown 0.55 s) |
| 1 / 2 / 3, wheel | Swap weapon (0.25 s swap, cancels current action) |
| R | Restart (end screen only) |

No contact damage from enemies — all damage comes from specified attacks. Player–enemy and
player–pillar collisions are soft push-apart.

---

## 3. Player

### 3.1 Movement model (all units px, s)

| Parameter | Value |
|---|---|
| Max speed | 340 |
| Acceleration (input held) | 2600 |
| Deceleration (no input) | 3200 |
| Time 0→max speed | ≈ 0.131 s |
| Time max→0 | ≈ 0.106 s |
| Radius (hitbox/collision) | 14 |
| HP | 100 (no regen; hearts only) |
| Mercy i-frames after being hit | 0.5 s (blink render) |
| Speed multiplier while firing light attack | × 0.85 (repeater), × 0.55 (blade/mage light phases) |
| Speed multiplier during blade active frames | × 0.35 |

Velocity is a 2D vector clamped to max speed; acceleration applied along normalized WASD input;
deceleration applied opposite velocity when no input. Diagonal input normalized (no speed cheat).

### 3.2 Mouse aim
`aim_angle = atan2(mouse_y - player_y, mouse_x - player_x)`. All weapon hitboxes, projectiles,
melee arcs, and the mortar target use this vector. Aim is instant (no turret lag).

### 3.3 Dodge (core mechanic)

| Parameter | Value |
|---|---|
| Key | Shift |
| Cooldown | 0.55 s (starts on dodge start; HUD pip under player) |
| Dash speed | 640 for 0.18 s (≈ 115 px travel) |
| Direction | Current WASD input if held, else aim vector |
| I-frames | Entire 0.18 s + 0.04 s tail = **0.22 s invulnerable** |
| Cancel rules | Cancels any light combo, ability, or heavy **recovery**. Cancels heavy **windup** too, but the heavy cooldown is NOT refunded (starts when the heavy would have fired) — prevents dodge-spam cheese. |
| Lockout | Light/ability fire locked for 0.22 s after dodge start |
| Visual | 3 ghost afterimages (every 30 ms, alpha fade 0.25 s), whoosh SFX, 2 px trail shake |

**Interaction with enemy AI (the duel contract):**
1. Enemies have *reactive dodge* states (§5) triggered only by telegraphed/active player attacks — never randomly.
2. **Whiff-punish rule:** if an enemy's active attack hitbox overlaps the player while the player is
   in dodge i-frames, that enemy's recovery is extended by +0.25 s and the player earns a
   "perfect dodge" counter entry. Dodging away is safe; dodging *through* is scoring.
3. Enemy windups are super-armored (no flinch) but fully telegraphed (0.4–0.7 s) — the read→dodge→punish loop.

---

## 4. Weapons

Each weapon is defined as an explicit **timeline of phases** (windup / active / recovery), evaluated
per logic tick. No attack is "one block that hits everything": every hit has its own shape, timing,
damage, and knockback. Combo window: pressing LMB within `combo_window` of the previous hit's active
end queues the next hit (input buffer 0.2 s); otherwise the combo resets to hit 1.

### 4.1 Ember Repeater (ranged) — weapon 1
**Identity:** sustained pressure, rhythm combos, bullet-hose. Weakest per-hit, best DPS at range.

**Light combo (LMB):** min interval between clicks 0.15 s; `combo_window` 0.45 s.

| Hit | Windup | Active | Recovery | Shape | Damage | Knockback | Spread |
|---|---|---|---|---|---|---|---|
| 1 | 0.02 | instant | 0.10 | projectile r=4, speed 900, life 0.9 s | 8 | 60 | ±2° |
| 2 | 0.02 | instant | 0.10 | projectile r=4, speed 900, life 0.9 s | 8 | 60 | ±4° |
| 3 | 0.04 | instant | 0.16 | projectile r=5, speed 950, life 0.9 s | 12 | 140 | ±7° |

Hitstop on hit 3 only: 15 ms. Muzzle flash particle every shot.

**Heavy (RMB) — "Rail Lance":** cooldown 3.5 s.
- Windup 0.45 s: player speed × 0.4, visible charge line along aim (length grows to 400 px), rising SFX.
- Active: hitscan beam, width 10 px, length 520 px, damage 30, **pierces all enemies in the line**,
  applies **Sunder** (+25% damage taken, 3 s) to every enemy hit. Knockback 200.
- Recovery 0.25 s. Shake 4 px/0.15 s on connect.

**Ability (Q) — "Scatter Charge":** cooldown 6 s.
- Instant 7-pellet cone: 50° spread, range 260 px, damage 5/pellet, knockback 320/pellet,
  strong radial shake 5 px/0.12 s. Defensive disengage tool.

### 4.2 Ember Blade (melee) — weapon 2
**Identity:** commitment and spacing. Every hit moves you forward; you pay with recovery if you whiff.

**Light combo (LMB):** `combo_window` 0.5 s. Arcs are sectors centered on aim; sector test =
distance ≤ radius AND |angle diff| ≤ arc/2. Pillars do NOT block melee sectors (they block projectiles).

| Hit | Windup | Active | Recovery | Arc | Radius | Damage | Knockback | Forward lunge |
|---|---|---|---|---|---|---|---|---|
| 1 "Slash" | 0.08 | 0.06 | 0.14 | 100° | 52 | 14 | 180 | 26 px during active |
| 2 "Cross" | 0.08 | 0.06 | 0.14 | 100° (offset +25°) | 56 | 14 | 180 | 26 px |
| 3 "Cleave" | 0.14 | 0.08 | 0.22 | 160° | 64 | 24 | 420 | 40 px |

Lunge is velocity-driven along aim (total displacement per table), capped by walls.
Hit 3: shake 3 px/0.12 s, hitstop 25 ms on connect.

**Heavy (RMB) — "Earthbreaker Slam":** cooldown 5 s.
- Windup 0.55 s: player rooted, growing red ring telegraph (radius → 110 px), ground-glow particles.
- Active: instant AoE circle r=110 centered on player, damage 34, knockback 500, **Stun 0.7 s**,
  and leaves a **crack zone** (r=90, 2.5 s): enemies inside move × 0.65.
- Recovery 0.3 s. Shake 7 px/0.25 s, hitstop 45 ms per enemy hit (cap 3 enemies).

**Ability (Q) — "Razor Step":** cooldown 5 s.
- Dash 220 px at 900 px/s over 0.16 s along movement input (aim if idle). **No i-frames** (that is
  the dodge's job) but passes *through* enemies, dealing 12 damage + 120 knockback to each passed.
  Bleed-free; pure mobility + chip damage.

### 4.3 Ashen Staff (mage) — weapon 3
**Identity:** zone control and damage amplification windows. Sets up Burn/Sunder, then punishes.

**Light combo (LMB):** `combo_window` 0.55 s. Hits 1–2 are fast casts (0.18 s apart); hit 3 is a slow mortar.

| Hit | Windup | Active | Recovery | Shape | Damage | Effect |
|---|---|---|---|---|---|---|
| 1 "Ember Bolt" | 0.06 | instant | 0.12 | projectile r=6, speed 620, life 1.2 s | 10 | **Burn** (3 dmg/s, 2 s, refreshes) |
| 2 "Twin Bolt" | 0.06 | instant | 0.12 | 2 parallel projectiles, ±8 px offset, speed 620 | 7 each | Burn |
| 3 "Mortar" | 0.30 | launch | 0.20 | lobbed shot to mouse point clamped to 380 px range, speed 500 arc travel; explodes on arrival | 18 AoE r=70 | Burn + **Slow** (× 0.65, 1.5 s) in blast |

**Heavy (RMB) — "Nova":** cooldown 6 s.
- Windup 0.5 s: player rooted, ring telegraph grows to 150 px, staff glow, rising SFX.
- Active: expanding ring 0 → 150 px over 0.25 s; each enemy hit **once** by the wavefront: damage 26,
  knockback 350 (radial), **Burn** (4 dmg/s, 3 s).
- Recovery 0.35 s. Shake 8 px/0.30 s, hitstop 45 ms.

**Ability (Q) — "Blink Rune":** cooldown 4 s.
- Teleport 180 px toward cursor (clamped to arena). Leaves a burning rune at departure point:
  r=60, 2 s, Burn 3 dmg/s to enemies inside. Mobility + zone in one button.

### 4.4 Status effects (shared table)

| Status | Effect | Duration | Source |
|---|---|---|---|
| Burn | 3–4 dmg/s tick every 0.5 s | 2–3 s | Staff hits, Nova, rune |
| Sunder | +25% damage taken | 3 s | Rail Lance |
| Slow | speed × 0.65 | 1.5 s | Mortar blast |
| Crack zone | speed × 0.65 while inside | 2.5 s | Earthbreaker |
| Stun | cannot act, gray render | 0.7 s | Earthbreaker |

Sunder + Nova is the intended damage window: Rail Lance (Sunder) → Nova (Burn burst) teaches
weapon synergy without any upgrade system.

---

## 5. Enemy roster

All enemies: circle hitboxes, soft push-apart vs player and allies, **separation** steering when an
ally is within 44 px (push force 200 px/s²), flinch rules per type. Windup phases are
**super-armored** (no flinch) but fully telegraphed. Enemy projectiles die on walls/pillars.
Decision ticks run every 0.2 s with a seeded RNG (deterministic for tests).

### 5.1 Stalker (melee) — fast dagger skirmisher
HP 60 · speed 260 · radius 13 · loot: 8 money, 20% heart.

**Attacks:**

| Attack | Windup | Active | Recovery | Cooldown | Damage | Notes |
|---|---|---|---|---|---|---|
| Lunge Slash | 0.40 s (crouch + red line telegraph, vector locked at windup start, length 144 px) | 0.30 s at 480 px/s, front sector r=34, arc 90° | 0.35 s | 1.2 s | 12, KB 220 | Whiff-punish applies (§3.3) |

**State machine:**

| State | Behavior | Transition |
|---|---|---|
| SEEK | Move toward player at full speed | dist < 220 → ORBIT |
| ORBIT | Strafe: tangential velocity 55 px/s around player at radius 140 ± 30; flip direction every 1.0–1.8 s | dist < 150 AND lunge ready AND rng < 0.65 → WINDUP; dist < 90 → back off 0.4 s |
| WINDUP | Rooted, telegraph drawn, super-armored | timer end → LUNGE |
| LUNGE | Locked vector, 480 px/s, active hitbox | timer end → RECOVER |
| RECOVER | Stationary, vulnerable | timer end → ORBIT |
| DODGE | Perpendicular dash 180 px over 0.18 s, **i-frames 0.18 s**, cooldown 1.4 s | Trigger: player's active melee/heavy hitbox within 100 px AND not in WINDUP/LUNGE AND rng < 0.45 → dash → ORBIT |
| FLINCH | 0.12 s interrupt | Any hit with damage < 20 AND not super-armored |
| SEPARATE | Steering away from ally < 44 px | Overlaid on all moving states |

### 5.2 Hexer (ranged) — floating caster
HP 45 · speed 150 (flee 190) · radius 12 · loot: 12 money, 20% heart.

**Attacks:**

| Attack | Windup | Active | Recovery | Cooldown | Damage | Notes |
|---|---|---|---|---|---|---|
| Seeker Bolt burst | 0.50 s (orb charge glow + faint aim line; target = player pos + player vel × 0.25 s, locked at windup end) | 3 bolts, 0.18 s apart, projectile r=6 speed 420 life 2.2 s | 0.60 s | 2.2 s | 10 each | Predictive lead forces movement |
| Blink Step | 0.30 s (flash telegraph) | instant teleport 180–240 px away (angle = away-from-player ± 30°, arena-clamped) | 0.10 s | 4.0 s | — | Anti-melee escape |

**State machine:**

| State | Behavior | Transition |
|---|---|---|
| KEEP_AWAY | Desired band 240–340 px; back away at flee speed if player < 170 px | In band → STRAFE |
| STRAFE | Tangential 40 px/s orbit, flip every 1.5–2.5 s | Bolt ready AND LOS AND rng < 0.70 → WINDUP; player < 110 AND blink ready → BLINK |
| WINDUP | Rooted, charge visuals, super-armored | Timer end → FIRE |
| FIRE | 3-round burst | Burst end → RECOVER |
| RECOVER | Stationary, vulnerable | Timer end → KEEP_AWAY |
| DODGE | Sidestep 120 px over 0.15 s, **i-frames 0.15 s**, cooldown 1.2 s | Trigger: player projectile within 100 px, heading toward Hexer (dot(vel, to_player) > 0.7), rng < 0.40 |
| FLINCH | 0.10 s interrupt, cancels burst | Any hit, not super-armored |

### 5.3 Iron Warden (elite melee) — wave 4 anchor
HP 220 · speed 110 · radius 20 · loot: 60 money, guaranteed heart.
**Armor:** knockback taken × 0.25; flinches only on hits ≥ 20 damage AND not super-armored.

| Attack | Windup | Active | Recovery | Cooldown | Damage | Notes |
|---|---|---|---|---|---|---|
| Hammer Slam | 0.70 s (ring telegraph r=130 fills, hammer raised) | 0.10 s AoE r=130 | 0.50 s | 3.0 s | 22 + Stun 0.6 s | Shake 10 px/0.35 s, shockwave ring FX |
| Charge | 0.60 s (line telegraph, rumble) | 420 px/s up to 0.9 s, contact r=20 | 0.40 s | 6.0 s | 18 + KB 400 | Hits wall → **self-stun 0.9 s** + shake 10 px/0.30 s (free punish window) |

**State machine:** APPROACH (walk at player, 110 px/s; dist > 300 AND charge ready AND rng < 0.5 → CHARGE_WINDUP;
dist < 150 AND slam ready → SLAM_WINDUP) → WINDUP (super-armored) → ACTIVE → RECOVER → APPROACH.
No dodge reaction (too slow — the player out-positions it; that is the difficulty shape).
Separation applies vs allies.

### 5.4 Difficulty tuning notes (seasoned gamer)
- Player HP 100; typical hit 10–12 → **8–10 mistakes = death**. Warden slam is 2 hits.
- Total wave HP ≈ 1030 (W1 180, W2 210, W3 330, W4 310). Estimated player DPS 60–80 → 15–25 s
  of pure combat per wave plus repositioning; whole demo ≈ 3.5–5 min.
- Soft cap: spawner waits if ≥ 6 enemies alive (prevents pile-on in W3).
- Fairness levers: every enemy attack is telegraphed ≥ 0.4 s; whiff-punish makes aggression pay;
  mercy i-frames 0.5 s after a hit; hearts drop at 20% + guaranteed W4.

---

## 6. Arena, waves, loot, door

### 6.1 Arena layout
- Window 1280×720; walls 36 px thick; playfield 1208×648. Single screen, no scrolling camera.
- 4 pillars 56×56 at (320,200), (960,200), (320,520), (960,520) — block movement and projectiles; melee ignores LOS.
- **Door:** right wall, center, 96 px wide, closed until wave 4 cleared; opens with 0.8 s animation
  (slabs split + light spill); player must overlap door rect for 0.3 s to trigger end.
- **Spawn portals:** 4 points inset 70 px from corners; each spawn shows a rotating rune telegraph
  0.6 s before the enemy materializes (0.2 s fade-in, vulnerable).
- Player start: (200, 360), facing right.

### 6.2 Wave plan

| Wave | Spawn plan (type × count @ t offset, s) | Total HP |
|---|---|---|
| 1 | Stalker ×3 @ 0.0 / 0.9 / 1.8 | 180 |
| 2 | Hexer ×2 @ 0.0 / 1.2; Stalker ×2 @ 1.2 / 2.1 | 210 |
| 3 | Stalker ×4 @ 0.0 / 0.7 / 1.4 / 2.1; Hexer ×2 @ 1.0 / 2.0 | 330 |
| 4 | Warden ×1 @ 0.0; Hexer ×2 @ 1.5 / 3.0 | 310 |

Between waves: 2.5 s breather with "WAVE N" sting + HUD banner. Wave 4 introduces the Warden with
a 1.5 s name plate ("IRON WARDEN") so the elite reads before it swings.

### 6.3 Loot and money
- Every enemy death drops coins = loot value (Stalker 8, Hexer 12, Warden 60); coins are pickups with
  magnet radius 120 px (fly to player), +value money each.
- 20% heart drop per enemy (+15 HP), magnet radius 160.
- Wave 4 clear: center loot burst — 60 money (coin fountain FX) + 1 heart + door opens simultaneously.
- Money is score-only (no shop — out of scope: meta-progression).

### 6.4 End screen
Stats: clear time, kills (per weapon), damage taken, dodge count, perfect dodges, money collected,
rank (thresholds in §1). `R` restarts the demo from wave 1 (fresh state, same seed policy: new seed per run).

---

## 7. Game feel

### 7.1 Hitstop (logic freeze; FX + render continue; cap 80 ms)

| Event | Freeze |
|---|---|
| Light hit connects | 15 ms |
| Heavy hit connects | 45 ms |
| Kill | 60 ms |
| Player takes a hit | 50 ms |
| Warden slam / charge wall crash | 70 ms |

### 7.2 Screen shake (linear decay; offset = rand × magnitude × remaining/total)

| Event | Magnitude | Duration |
|---|---|---|
| Player hit | 6 px | 0.25 s |
| Heavy connects | 4 px | 0.15 s |
| Cleave (hit 3) connects | 3 px | 0.12 s |
| Nova | 8 px | 0.30 s |
| Warden slam | 10 px | 0.35 s |
| Charge wall crash | 10 px | 0.30 s |
| Kill | 2 px | 0.10 s |

### 7.3 Particles (all procedural, pooled, cap 400 live)

| Emitter | Count | Speed | Life | Notes |
|---|---|---|---|---|
| Hit sparks | 6 | 120–260 | 0.30 s | Orange/white, at impact point |
| Death burst | 14 + flash circle (r 8→30, 0.15 s) | 100–320 | 0.40 s | Enemy color |
| Dodge trail | 1 ghost/30 ms | — | 0.25 s | Alpha fade |
| Burn status | 1 ember/0.2 s on affected enemy | 20–60 up | 0.5 s | Only when Burn active |
| Muzzle flash | 3 | 200–300 | 0.08 s | Along aim |
| Coin/heart pickup | 4 sparkle | 60–140 | 0.25 s | On collect |

### 7.4 Telegraph visuals
- Enemy windups: warning color `#FF5533` at 60% alpha — Stalker: line + crouch squash; Hexer: orb
  glow + faint aim line; Warden: filling ring (slam) / rumbling line (charge). Pulse scale 1.0→1.08
  at 6 Hz during windup.
- Player heavy windups: charge line (Rail Lance), growing ring (Earthbreaker/Nova), staff glow.
- Spawn portals: rotating rune, 0.6 s.
- Damage numbers: float up 40 px over 0.5 s; white (light), orange (heavy), red (player damage taken).

### 7.5 Audio (procedural synthesis — no asset files; `pygame.mixer` from generated PCM buffers)

| Cue | Trigger | Sound spec |
|---|---|---|
| Shot | Repeater hit 1–3 | 880 Hz square blip, 40 ms, vol 0.3 |
| Melee swing | Blade active start | Noise sweep 400→150 Hz, 80 ms |
| Heavy charge | Any heavy windup start | Rising saw 110→440 Hz over windup |
| Heavy release | Heavy active | 110 Hz thump + noise, 150 ms |
| Hit connect | Any damage event | 220 Hz noise burst, 50 ms |
| Kill | Enemy death | Descending square 660→220 Hz, 120 ms |
| Dodge | Shift press | Noise whoosh sweep, 120 ms |
| Player hurt | Player damage | 90 Hz buzz + shake, 200 ms |
| Enemy telegraph | Windup start (any) | Rising tone 330→490 Hz, windup length |
| Heart/coin | Pickup | 1320 Hz sine, 60 ms |
| Door open | Wave 4 clear | Major chord stab, 400 ms |
| Wave start | Wave banner | Sting, 300 ms |
| BGM | Always (low vol 0.15) | 132 BPM, 16-step bass + hat loop, generated |

SFX cap: 12 simultaneous voices; hitstop ducks BGM by 30% for the freeze duration.

---

## 8. pygame-ce implementation plan

### 8.1 Module layout

```
src/
  main.py            # bootstrap, state machine (TITLE/PLAY/END), loop driver
  config.py          # ALL tunables as named constants (every table above)
  math_utils.py      # vec2 ops, angle diff, lerp, clamp, SeededRandom wrapper
  entities/
    player.py        # Player: movement, dodge state, statuses, HP
    weapons.py       # WeaponDef dataclasses + phase timelines + attack executor
    enemies.py       # Enemy base + Stalker, Hexer, Warden state machines
    projectiles.py   # Projectile + swept collision
    pickups.py       # Coin, Heart, loot burst
  systems/
    collision.py     # circle-circle, circle-AABB, sector test, spatial hash (cell 64 px)
    ai.py            # decision tick helpers: separation, orbit, reactive dodge triggers
    fx.py            # particle pool, hitstop timer, shake, floating text
    audio.py         # PCM synth + mixer wiring + voice cap
  world/
    arena.py         # walls, pillars, door, spawn portals, geometry queries
    waves.py         # wave definition table + spawner
  ui/
    hud.py           # HP bar, weapon icons + cooldown radials, money, wave banner, dodge pip
    screens.py       # title, end screen
tests/               # pytest, SDL_VIDEODRIVER=dummy (§9)
run.py               # `python run.py` entry; `--smoke` headless mode
```

### 8.2 Entity approach
- Plain classes with dataclass config objects (`EnemyDef`, `WeaponDef`, `AttackPhase`).
- **Attacks are timelines, not blocks:** `AttackPhase = {name, windup, active, recover, hitbox: {kind, ...}, damage, knockback, fx}`;
  a `list[AttackPhase]` per combo; the executor advances a phase timer each logic tick and emits
  hitbox events exactly once per active phase (per-target hit tracking set).
- Enemies: base `Enemy` with a `State` enum + per-type policy functions; all randomness via an
  injected `random.Random(seed)` — zero global RNG in logic (determinism requirement).
- Systems are functions over a `World` snapshot (entities, grid, fx queues) — no hidden globals.

### 8.3 Fixed timestep
- `LOGIC_DT = 1/120 s`. Accumulator loop: `acc += frame_dt (clamped to 0.1 s)`; while `acc ≥ LOGIC_DT`:
  step logic, `acc -= LOGIC_DT`. Render every display frame; **no interpolation** (120 Hz logic is
  smooth; interpolation adds risk for little gain).
- Hitstop: while freeze timer > 0, skip entity/enemy/projectile updates but still step fx, shake,
  and render; accumulator keeps draining (freeze is consumed in logic ticks).
- Determinism check: same seed + same input schedule ⇒ identical positions after N ticks (test §9).

### 8.4 Collision approach
- All entities are circles (player r14; Stalker 13; Hexer 12; Warden 20; projectiles per table).
- **Spatial hash grid**, cell 64 px, rebuilt each tick for enemies + pickups; broad-phase only.
- Melee: sector test (distance + angle delta). Projectiles: **swept segment-vs-circle** (closest
  point on segment) so a 1600 px/s Rail Lance or 950 px/s bolt never tunnels a r12 target.
  Sub-step if `speed × dt > target_radius`.
- Pillars/walls: circle-vs-AABB resolution (push out along min penetration); projectiles die on
  impact with spark FX.
- Knockback: impulse velocity added, decays at 800 px/s²; Warden × 0.25.

### 8.5 Tunables and data shapes (config.py excerpts)

```python
PLAYER = dict(hp=100, radius=14, max_speed=340, accel=2600, decel=3200,
              dodge=dict(speed=640, dur=0.18, iframes=0.22, cooldown=0.55),
              mercy_iframes=0.5)
WEAPONS = [ RepeaterDef(...), BladeDef(...), StaffDef(...) ]   # full numbers from §4
ENEMIES = dict(stalker=dict(hp=60, speed=260, radius=13, ...),
               hexer=dict(hp=45, speed=150, radius=12, ...),
               warden=dict(hp=220, speed=110, radius=20, ...))
WAVES = [ [ ("stalker", 0.0), ("stalker", 0.9), ("stalker", 1.8) ], ... ]  # §6.2
ARENA = dict(w=1280, h=720, wall=36, pillars=[(320,200),(960,200),(320,520),(960,520)],
             pillar_size=56, door=dict(side="right", w=96))
FEEL = dict(hitstop=dict(light=0.015, heavy=0.045, kill=0.060, player_hurt=0.050),
           shake=[...], particles=[...])
```

Every number in §3–§7 lives in `config.py`; no magic numbers in entity code.

---

## 9. Verification plan

Headless: `SDL_VIDEODRIVER=dummy`, `SDL_AUDIODRIVER=dummy`, pytest, seeded RNG, synthetic input
events. Target ≈ 30 tests. Visual pass: PNG screenshots + one human playtest checklist.

| Mechanic | Headless test (pytest) | Visual check |
|---|---|---|
| Movement physics | Sim 120 ticks: assert speed curve hits 340 in ≈ 0.131 s, decel to 0 in ≈ 0.106 s, diagonal no-cheat | — |
| Dodge i-frames | Spawn enemy bolt aimed at player; Shift at tick T → assert no damage; Shift 1 tick late → assert damage (window boundary exact) | Dodge trail screenshot |
| Dodge cancel rules | Start heavy, Shift mid-windup → assert attack canceled, heavy cooldown consumed; light buffered within 0.2 s | — |
| Combo timing | Clicks inside/outside `combo_window` → assert hit 2/3 damage vs reset to hit 1; input buffer works | — |
| Per-hit distinctness | Unit-assert every weapon's timeline data: shapes, damage, knockback, timing all differ across hits and vs heavy | — |
| Heavy effects | Stun prevents enemy actions 0.7 s; Sunder adds +25% damage taken; Burn ticks 3 dmg/s; crack zone slows | Nova/Earthbreaker FX frames |
| Enemy AI: approach/orbit | Stalker at 400 px → assert distance shrinks then holds 110–170 band; orbit direction flips | — |
| Enemy AI: attack selection | Player at 140 px, seeded → assert Stalker lunges within N decision ticks; Hexer fires bursts when in band | Telegraph frames (line, orb, ring) |
| Enemy AI: reactive dodge | 100 trials with player projectile near Hexer (fixed seeds) → assert dodge fires ≥ 40 trials; i-frames active during dash | — |
| Whiff-punish | Player in i-frames during Stalker lunge overlap → assert recovery extended +0.25 s and perfect-dodge counter +1 | — |
| Separation | Two allies within 44 px → assert gap grows | — |
| No tunneling | 950/1600 px/s projectiles vs r12 target at 20 offsets → all connect (swept test) | — |
| Determinism | Same seed + input schedule, 1200 ticks → identical positions/HP | — |
| Fixed timestep | Inject variable frame times (8–50 ms) → logic tick count unchanged; hitstop freezes entities but not fx | — |
| Waves/door/end | Debug kill-all hook: assert wave progression 1→4, door opens after W4, 0.3 s overlap → END state; end-screen stats nonzero | End screen screenshot |
| Smoke playthrough | Bot policy (approach nearest, fire, dodge on active telegraph) runs full demo headless to END within tick budget, seeded | — |
| Loot | Kill enemy → coin pickup spawns, magnet collects, money increments; heart heals +15 capped at 100 | — |

**Visual pass checklist (human):** screenshots of title, W1 combat, each enemy windup telegraph,
dodge-through punish moment, Nova, Warden slam ring, loot burst + open door, end screen.
Playtest targets: seasoned gamer clears in 3–6 min, ≤ 3 deaths, uses all 3 weapons, at least one
perfect dodge per wave feels achievable.

---

## 10. Rationale (≤ 120 words)

Three fixed disciplines beat one upgradeable weapon for a 4-minute demo: swapping is instantly
tactical, and each weapon owns a distinct shape (line, arc, zone) so encounters force swaps.
Dodge is the only universal defense, and the whiff-punish rule turns i-frames from panic button
into offense — that is the seasoned-gamer skill ceiling. Enemy super-armored windups create a
readable dodge-through-punish loop without HP sponges. Rejected: mana economy (HUD noise, slows
loop), scrolling arena (scope), more enemy types (2.5 types already fill 4 waves; roster breadth
dilutes AI quality), procedural rooms (out of scope).

---

## 11. Alternatives considered and rejected

| Alternative | Why rejected |
|---|---|
| Mana/energy resource gating weapons | Adds HUD + pacing overhead; cooldowns alone give the same rhythm in a 4-min demo |
| Single weapon with in-run upgrades | Upgrades need meta/save scope; fixed 3-weapon kit satisfies the contract with zero systems |
| Scrolling camera / larger arena | Single-screen duel reads better for telegraphs and keeps collision/AI simple |
| 4+ enemy types | 2 core + 1 elite already yields 16 enemies across 4 waves; breadth would halve AI tuning depth |
| Fixed-direction dodge roll | Input-direction dash is the genre-standard twin-stick feel; fixed roll punishes WASD players |
| Flinch on every enemy hit | Removes enemy commitment; super-armored windups + whiff-punish create the duel instead |
| Interpolated rendering at 60 Hz | 120 Hz logic without interpolation is simpler and already smooth; interpolation is bug surface |