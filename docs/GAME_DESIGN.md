# EMBERGATE — Trial Room: Game Design (Synthesized)

Top-down 2D action roguelite demo. Python + pygame-ce. Windows 11. Procedural art only (no asset files).
Target: one demo room, 4–6 minutes, challenging but fair for a seasoned gamer.
Source of truth for all numbers: this document. All times in seconds, distances in px, speeds in px/s.
Synthesized from arena candidate-1 (base) with grafts from candidates 2 and 3.
Provenance: docs/arena/SYNTHESIS.md. Working title: Embergate.

---

## 1. Core fantasy and demo loop

**Fantasy:** you are an ember-knight breaching a sealed hall. One room, three waves, one door out.
The skill axis is the **dodge**: enemy attacks are long and committal so they are readable; the reward
for reading them is i-frames, a riposte damage bonus, and punish windows. Weapons are tools for
different problems: gun for poke and punish, blade for spacing and burst, spell for zone control.

**Demo loop (single run):**

| Step | Trigger | What happens |
|---|---|---|
| 1. Start | Game boot | Player spawns center-left (200, 360). Door locked (red seal). HUD appears. |
| 2. Wave 1 | Auto after 1.5 s | 3 Stalkers + 1 Hexcaller spawn via portals. |
| 3. Wave 2 | 2.5 s after wave 1 clear | 2 Iron Acolytes + 2 Hexcallers. |
| 4. Wave 3 | 2.5 s after wave 2 clear | Tranche A: 1 Acolyte + 2 Hexcallers. Tranche B (6 s later or when A ≤ 1 alive): 5 Stalkers. |
| 5. Clear + loot | Wave 3 cleared | Coin burst from remains; **Ember Cache** spawns center: 3 runes, walk over one to pick (only one is chosen). |
| 6. Door opens | Rune picked | 1.2 s door animation (slide + light + rumble). |
| 7. Walk through | Player center crosses x ≥ 1244 inside door y-range | 0.6 s fade → end screen. |
| 8. End screen | Fade complete | Stats + grade. R = restart, Esc = quit. |

No meta-progression, no saves, no second room. Restart resets everything deterministically from seed.

---

## 2. Controls

| Input | Action |
|---|---|
| WASD | Move (8-directional, normalized diagonals) |
| Mouse | Aim (player always faces cursor; all attacks fire along facing) |
| LMB | Light attack (3-hit combo per weapon; holding chains within combo window) |
| RMB | Heavy attack (per weapon; own windup, unique effect, own cooldown) |
| Shift | Dodge dash with i-frames |
| Space | Weapon-specific ability (one per weapon, own cooldown) |
| 1 / 2 / 3, wheel | Switch weapon (instant; 0.15 s raise animation blocks attacking; 0.25 s switch lockout) |
| Esc | Pause overlay (resume / restart / quit) |
| R | Restart (end screen and pause only) |

---

## 3. Player specification

### 3.1 Stats

| Property | Value |
|---|---|
| Max HP | 50 (hearts heal +25, capped at 50) |
| Radius | 14 |
| Max move speed | 340 |
| Acceleration | 9600 (toward input direction) |
| Friction (no input) | 5600 deceleration |
| Mercy i-frames after taking damage | 0.40 (no dodge, no stack with dodge) |
| Knockback received when hit | 180 impulse, decays at 600/s² |

Movement integration (fixed 60 Hz step, dt = 1/60):

```
input = normalized(WASD vector)            # diagonal magnitude == 1
if input != 0:  vel += input * ACCEL * dt;  clamp |vel| <= MAX_SPEED
else:           speed = max(0, |vel| - FRICTION * dt);  vel = unit(vel) * speed  # linear decay toward 0
pos += vel * dt;  resolve vs walls/pillars (push-out)
```

Time to max speed from standstill: 340/9600 ≈ **0.035 s**. Time to full stop: ≈ 0.061 s.
Facing angle = atan2(mouse − player center), updated every frame regardless of movement.

### 3.2 Dodge (Shift) — the core skill axis

| Property | Value |
|---|---|
| Direction | Current move input; if no input, current facing |
| Duration | 0.18 |
| Speed during dodge | 720 (fixed; input ignored) → distance ≈ 130 px |
| I-frames | Entire 0.18 duration (player takes 0 damage; enemy hitboxes pass through) |
| Parry | Dodging into a `ricochet`-flagged enemy projectile (ranged orb — today the Hexcaller Soul Orb, §6.2) reflects it back at the enemies instead of consuming it (§3.3 dash parry) |
| Cooldown | 0.55 from dodge **end** (Rune of Timing: 0.42) |
| Cost | None (cooldown only; no stamina/mana anywhere in the demo) |
| Cancel rules | LMB/RMB/Space input during first 0.12 of dodge is **buffered** and fires at dodge end. Attack input after t = 0.12 **cancels** the dodge early, ending i-frames immediately. The 0.55 cooldown starts at the cancel tick; the dodge duration is spent, not refunded. Dodge cannot be canceled by weapon switch. |
| Visual | 1 ghost afterimage every 0.03 (alpha 0.45 → 0 over 0.25), cyan trail particles |

### 3.3 Perfect dodge (riposte)

Condition: any enemy **damage event** overlaps the player circle while player i-frames are active, and the
event instance has not already been consumed. A damage event is a melee active hitbox or an enemy projectile.
A projectile that overlaps an i-frame player is consumed with no damage — unless it is `ricochet`-flagged and
the player is actively **dodging**, in which case the dash parry below reflects it instead; its owner is
credited the perfect dodge and the whiff-punish below either way.

Effect (all at once):

- 0 damage to player, spark burst at overlap point, chime SFX.
- Slow-mo: timescale 0.35 for 0.12 real seconds.
- Dodge cooldown refund −0.15.
- **Riposte buff:** next player hit that lands deals **+30 %** damage (gold damage number). Buff expires 1.5 s after the perfect dodge or on consumption. One stack max.
- **Whiff-punish (universal):** the dodged event's owner has its recovery extended by **+0.25 s**. If the owner of a dodged projectile is already past recovery, its next attack cooldown grows by 0.25 instead. Dodging away is safe; dodging through is scoring.
- Counted in `perfect_dodges` stat.

**Dash parry (orb ricochet).** Ranged enemies opt in per kind (`Enemy.RICOCHET_PROJECTILES`; today only the
Hexcaller Soul Orb, §6.2). A `ricochet`-flagged projectile that overlaps a **dodging** player is not consumed:
it reflects back at the enemies, and the perfect-dodge rewards above still fire for its owner. Mercy i-frames
do not parry — outside an active dodge the orb is consumed as usual.

Return direction (the parry vector) — `out = normalize(-travel_unit + 0.6 * dash_unit)`, the orb's travel
reversal blended with the dodge direction (`RICOCHET_DASH_BLEND = 0.6`):

- A dash along the orb's travel axis (head-on into it) returns the orb a full **180°**, straight back down
  its inbound path.
- A dash across the orb's path tilts the return toward the dash direction by atan(0.6) ≈ 31° off the
  reversal — e.g. an orb traveling −x parried by a −y→+y dash returns toward +x, tilted under 90° off the
  pure reversal. The dash direction and the orb's travel angle both feed the result.
- Blend < 1 keeps the parry vector's component along the reversal positive: an orb is never sent onward
  past the player.

The parried orb keeps its speed and damage, flips to the player side (damages enemies through the normal
projectile pipeline; pierce 0 — it dies on its first enemy hit), turns cyan like a player tracer, and its
lifetime resets for the return trip. Counted in the `ricochets` stat; a cyan 6-spark burst (life 0.2, §8.3)
marks the parry point.

This is the interaction between dodge and enemy AI: enemies telegraph long (see §6), so a well-timed
dodge both negates damage and converts it into offense. Enemies also react to dodges (§6.5).

---

## 4. Weapons

Global combat rules:

- Each hit resolves at its own timestamp with its own hit shape. **No weapon resolves its whole combo
  in one frame.** Combo hits differ in shape, timing, knockback, or effect (tabled per weapon).
- Damage is deterministic (no variance). Pipeline: `final = base × rune_mult × riposte_mult × sunder_mult`,
  where rune_mult = 1.20 with Rune of Edge, riposte_mult = 1.30 while the riposte buff is active, and
  sunder_mult = 1.25 while the target is Sundered. No other modifiers exist.
- Knockback is a velocity impulse on the enemy, decaying at 600 px/s².
- Enemy "hit registered" = shape overlap AND enemy not already hit by this hit instance (per-hit IDs).
- Combo chaining: input for hit N+1 is accepted from the moment hit N's active phase starts until
  hit N's recover phase ends **+ 0.45** (chain window). A 0.25 input buffer stores an early press and
  fires it at the earliest legal moment. Outside the window, combo resets to hit 1.
- Whiffing does not reset the combo (timing-only gate), except Stalker punish rules apply to enemies, not players.

### 4.1 Weapon 1 — "Repeater" (ranged, mouse-aimed)

**Identity:** burst poke and punish. Low per-hit damage, fastest cadence, recoil-free movement
(only hit-1 micro-recoil). Rewards tracking a moving target and spending dodges to close distance.

Projectile stats (all hits): radius 4, speed 900, lifetime 0.69 (range ≈ 620), destroyed on wall/pillar.

| Hit | Windup | Active | Recover | Chain window | Damage | Knockback | Extra |
|---|---|---|---|---|---|---|---|
| 1 | 0.04 | instant (spawn projectile) | 0.10 | → hit 2 at 0.14 | 11 | 60 | recoil impulse 20 backward on player |
| 2 | 0.04 | instant | 0.12 | → hit 3 at 0.16 | 12 | 60 | — |
| 3 | 0.08 | instant | 0.30 | reset | 17 | 160 | **pierces 1 enemy** (passes through first target) |

Burst total: 40 damage over ≈ 0.60 s + 0.30 recover ≈ 44 dps if every shot lands.

**Heavy — "Scattershot" (RMB), cooldown 1.5:**

| Phase | Time | Details |
|---|---|---|
| Windup | 0.35 | Player speed × 0.5 during windup |
| Fire | instant | 7 pellets in a 30° cone centred on facing: radius 4, speed 900, lifetime 0.6 (reach ≈ 540 px), damage 8 each, knockback 30 along travel; every pellet applies **Sunder** (+25 % damage taken, 3 s) on hit. Pellets **do not pierce** — each dies on its first target |
| Recover | 0.20 | — |

Effect identity: **close-range burst + Sunder mark**. Point-blank the cone lands 5 of 7 pellets and
out-damages any single light hit; past ≈ 300 px the 30° spread widens beyond enemy radii and lands
0–1 pellets (≤ 8 damage), below the weakest light hit (11). Still opens a damage-amplification
window for the mage's Comet.

**Ability — "Fan of Shots" (Space), cooldown 5.5:** fires 5 bolts in a 44° spread centered on facing
(11° apart), each 8 damage, speed 820, radius 3, lifetime 0.5. No movement effect. Effect identity:
**spread coverage** for crowds at mid range.

### 4.2 Weapon 2 — "Ember Blade" (melee, forward-moving)

**Identity:** spacing + burst. Every combo hit lunges the player forward (requirement: attacks that move
the character). Hit 3 is a stagger tool; heavy is the crowd-clear.

Lunge implementation: during the active phase, player velocity is set to `lunge_distance / active_duration`
along facing (input steering is suspended during lunge; dodge can cancel nothing — lunge is committed).

| Hit | Windup | Active | Recover | Shape | Radius / size | Damage | Knockback | Lunge | Extra |
|---|---|---|---|---|---|---|---|---|---|
| 1 slash | 0.10 | 0.08 | 0.10 | sector 100° forward, inner r 18 | 62 | 14 | 140 | 46 px | — |
| 2 reverse slash | 0.08 | 0.08 | 0.12 | sector 110° forward | 66 | 16 | 140 | 40 px | — |
| 3 thrust | 0.12 | 0.14 | 0.22 | rotated rect 90 × 26 from blade tip | — | 26 | 260 | 84 px | **stagger 0.30** (enemy can't act) |

Combo total: 56 damage over ≈ 1.10 s. Hit 3 stagger is the opening for heavy or ability.

**Heavy — "Spin Cleave" (RMB), cooldown 2.5:**

| Phase | Time | Details |
|---|---|---|
| Windup | 0.42 | Gold ring grows r 0 → 84 around player (player's own telegraph); blade glow; player speed × 0.35 |
| Active | 0.30 | Full circle r 84, 30 damage per enemy (once each), radial knockback 300, **stagger 0.20**; player drifts 30 px toward facing during active |
| Recover | 0.35 | — |

Effect identity: **360° AoE + radial knockback** (creates space; opposite of the Repeater's line).

**Ability — "Dash Slash" (Space), cooldown 4.5:** dash 160 px along facing over 0.14 (≈ 1143 px/s).
Enemies whose center is within 30 px of the path segment take 22 damage + knockback 180.
**No i-frames** (deliberately distinct from Shift dodge — it is an offensive reposition, not defense).

### 4.3 Weapon 3 — "Arcane Focus" (mage spell weapon)

**Identity:** zone control and chain damage at short-mid range. Movement × 0.85 while casting combo
hits. Weakest single-target burst, strongest group answer.

| Hit | Cast | Effect | Delay/shape | Damage | Cadence | Extra |
|---|---|---|---|---|---|---|
| 1 Arcane Bolt | 0.05 | Projectile: r 6, speed 640, lifetime 0.55 (range ≈ 352) | circle hit r 6 | 10 | 0.16 | — |
| 2 Spark Chain | 0.09 | Instant chain: nearest enemy ≤ 180 from player, then jumps ≤ 140 from previous target, max 3 targets; lightning polyline visual 0.12 | per-target circle r 12 at target | 9 each | 0.20 | — |
| 3 Flame Burst | 0.10 | Ground circle at mouse point, clamped to range ≤ 240 from player | r 56, **delay 0.25** (growing red circle telegraph), then detonate | 18 | 0.38 | **Burn:** 3 dmg per 1.0 s tick × 3 ticks (9 total); refreshes duration, does not stack |

**Heavy — "Comet" (RMB), cooldown 3.5:**

| Phase | Time | Details |
|---|---|---|
| Aim/windup | 0.70 | Target circle r 90 at mouse point, clamped to range ≤ 300; circle grows + shadow particles gather; rising SFX; player speed × 0.3 |
| Impact | instant | r 90, 44 damage, radial knockback 200, stagger 0.30; shake 7 px / 0.22 |
| Residue | 4.0 | Burning zone r 70 at impact: 2 dmg per 0.5 s tick (16 total if standing in it) |

Effect identity: **big AoE + persistent zone** (area denial; opposite of the Blade's instant knockback ring).

**Ability — "Blink" (Space), cooldown 3.5:** teleport to mouse point clamped to range ≤ 260 and inside
walls (if blocked, land at nearest valid position along the ray). 0.08 cast with spark at both ends.
No damage. Effect identity: **pure mobility + repositioning behind enemies**.

### 4.4 Distinctness check (requirement 3)

| | Repeater | Blade | Mage |
|---|---|---|---|
| Hit shapes | 3 projectiles (hit 3 pierces) | 2 sectors + 1 rect | projectile + chain + delayed ground circle |
| Rhythm | 0.14/0.16/0.30 | 0.28/0.28/0.48 | 0.16/0.20/0.38+delay |
| Heavy effect | close-range pellet cone | radial AoE + stagger | AoE + persistent burn zone |
| Mobility | recoil only | lunges on every hit | blink teleport |
| Role | poke/punish | spacing/burst | zone control |

No two weapons share a hit shape or a heavy effect. Each hit resolves at a distinct timestamp with a
distinct shape — never "everything in one block".

---

## 5. Status effects and shared combat rules

| Effect | Source | Rule |
|---|---|---|
| Burn | Mage hit 3, Comet zone | 3 dmg / 1.0 s tick, 3 s duration; refresh on reapply; ember particles |
| Sunder | Repeater heavy (Scattershot) | +25 % damage taken, 3 s; refresh on reapply; violet crackle |
| Stagger | Blade hit 3 (0.30), Spin Cleave (0.20), Comet (0.30), Acolyte wall-stop (self, 0.25) | Enemy cannot act (AI halts, velocity keeps decaying); white flash |
| Riposte | Perfect dodge | Next landing player hit +30 %, expires 1.5 |
| Mercy i-frames | Player taking damage | 0.40 invulnerability, red vignette pulse |

Intended synergy window: Repeater heavy applies Sunder, then Comet detonates it for × 1.25. This is the
ranged → mage interlock. No upgrade system is involved.

Damage numbers float up 0.5 s: white = normal, gold = riposte, orange = burn tick, grey = 0 (blocked by i-frames, shown as "MISS" only for perfect dodges).

---

## 6. Enemy roster

Three types: one ranged (Hexcaller), one melee bruiser (Iron Acolyte), one fast melee (Stalker).
All share a common FSM skeleton; per-enemy parameters differ.

### 6.1 Shared FSM skeleton

States: `SPAWN` → `THINK` (decision tick every 0.15, staggered by enemy id offset) → one of
`APPROACH`, `STRAFE`, `RETREAT`, `WINDUP`, `ATTACK` (active), `RECOVER`, `EVADE`, `FLINCH`, `DEAD`.

| Rule | Value |
|---|---|
| Separation steering | Allies closer than (r_self + r_other + 12): steer away, force 260 px/s², applied in APPROACH/STRAFE/RETREAT |
| Wall/pillar avoidance | Same push-out as player; if stuck > 0.5 s, add perpendicular jitter 60 px/s for 0.3 |
| Threat scanning (per THINK tick) | Player projectiles within 90 px and closing (dot(vel_to_enemy, proj_vel) > 0); player dash (|vel| > 480) within 260 px; player attack windup (phase == WINDUP) within per-enemy range |
| FLINCH | Only from stagger sources; 0.18 minimum |
| Spawn | Portal telegraph 0.8 (growing rune circle) → enemy materializes in SPAWN 0.4 (cannot act, **can** be hit) |
| Attack tokens | At most **2 enemies** may be in WINDUP at once (global cap). A THINK tick with no token available defers the attack decision; the enemy keeps moving. Stacked waves stay readable as duels. |
| Dodge rate limit | Each enemy triggers EVADE at most **twice per 4 s** window. Reactive dodges cannot erase every punish window. |

### 6.2 Hexcaller — ranged

| Property | Value |
|---|---|
| HP / radius / color | 40 / 13 / violet #9B5CFF, floating skull, bobbing idle |
| Speeds | walk 120, retreat 150, strafe orbit 95 |
| Distance bands | engage 240–400; retreat < 220; approach > 420 |

| State | Entry condition | Behavior |
|---|---|---|
| APPROACH | dist > 420 | Move toward player at 120 + separation |
| RETREAT | dist < 220 | Back away at 150 until dist > 300, then STRAFE; if cornered (wall within 40), switch to STRAFE |
| STRAFE | 220 ≤ dist ≤ 420 | Orbit player tangentially at 95; orbit direction flips every rand(1.6, 2.4) |
| WINDUP → ATTACK | In STRAFE/APPROACH, dist ∈ [240, 400], orb cooldown ready | **Soul Orb:** windup 0.55 (orb charges overhead, glow ring shrinks, thin aim line alpha 0.35). Tracks player until 70 % of windup, then **angle locks** (the dodge window). Fires orb: r 7, speed 380, damage 12, knockback 120. Cooldown 1.8. The orb is `ricochet`-flagged: a dodge parries it back at the caster (§3.3) |
| EVADE | Player dash detected within 240 (reaction delay 0.12 after dash start), evade cooldown ready | Perpendicular dash 90 px over 0.18 at 500; cooldown 1.2. 60 % chance; otherwise holds position |
| Hold-fire rule | Player i-frames active and windup progress < 0.60 | Delay windup start by 0.25 and re-evaluate (enemies do not fire into dodges that haven't committed) |

Read: the Hexcaller forces spacing discipline; its locked-angle orb is dodgeable by stepping perpendicular
after the 70 % lock point — and parryable: a dash into the orb bats it back at the caster (§3.3).

### 6.3 Iron Acolyte — melee bruiser

| Property | Value |
|---|---|
| HP / radius / color | 90 / 18 / rust #C46A3C, heavy armored knight silhouette |
| Speeds | walk 150, charge 420 |
| Attack cooldowns | slam 1.4, charge 4.0 |

| State | Entry condition | Behavior |
|---|---|---|
| APPROACH | dist > 110 and slam not ready | Move toward player at 150 + separation |
| STRAFE | dist ∈ [70, 150] and slam cooldown > 0 | Orbit at radius ≈ 100, speed 130, flip every 2.0 |
| WINDUP(slam) → ATTACK | dist < 70, slam ready | **Overhead Slam:** windup 0.60 (weapon raised, red arc sector marker on ground pulsing at 33/66/100 % of windup), active 0.12 (sector 90° forward, r 78, damage 22, knockback 240), recover 0.50. Shake 4 px / 0.10 on active start |
| WINDUP(charge) → ATTACK | dist ∈ [220, 380], charge ready, 35 % roll per THINK tick | **Charge:** windup 0.45 (ground scrape, dust particles, red line telegraph along locked direction), then dash 0.55 at 420 in **locked** direction; contact = 16 damage + knockback 240, once per charge; stops on wall → RECOVER 0.60 + **self-stagger 0.25** + shake 5 px (big punish window); cooldown 4.0 |
| EVADE | Player **heavy** windup detected within 170 | 45 % chance: side-step dash 70 px over 0.20 at 350 (perpendicular to player facing); cooldown 0.8; else commits (windups are never canceled — fairness through commitment) |
| RECOVER | After any attack | Vulnerable; cannot change direction |

Read: slam is the close-range duel threat (dodge perpendicular during 0.60 windup); charge is the
long-range threat (dodge sideways after lock, or bait into a wall for the self-stagger punish).

### 6.4 Stalker — fast melee

| Property | Value |
|---|---|
| HP / radius / color | 26 / 10 / acid green #7FE84A, skittering tick |
| Speeds | orbit 190, chase 210, lunge 520 |
| Lunge cooldown | 2.2 |

| State | Entry condition | Behavior |
|---|---|---|
| STRAFE | Default | Orbit at radius 70 ± 20, speed 190, flip every rand(0.9, 1.5); this is its "duel footsies" state |
| APPROACH | dist > 260 | Chase at 210 |
| WINDUP(lunge) → ATTACK | dist < 130, cooldown ready | **Lunge:** windup 0.35 (body compresses; red line telegraph 114 px drawn at windup start, direction **locked at windup start**), dash 0.22 at 520 along locked line (114 px), damage 10, knockback 160, recover 0.45. If the dash passes through the player without hitting (player dodged through it): recover +0.25 (universal whiff-punish, §6.5) |
| EVADE | Player projectile within 55 px and closing | 50 % chance: perpendicular hop 40 px over 0.15 at 267; cooldown 0.7 |

Read: Stalkers swarm and circle; each lunge is a committed, dodgeable line. Dodging through a lunge opens
a 0.70 punish window (0.45 recover + 0.25 whiff-punish) and feeds riposte.

### 6.5 Dodge ↔ AI interaction summary (requirement 5)

1. Enemy windups are long (0.35–0.70) and **locked/committed** — never canceled once started. This makes
   i-frames the reliable answer.
2. Hexcaller holds fire while the player is dodging and its windup is < 60 % (no unfair trade).
3. Acolyte side-steps player heavies 45 % of the time (heavies are not free damage).
4. Perfect dodge (i-frame through an active hitbox) grants riposte +30 %, slow-mo, cooldown refund.
5. Universal whiff-punish: any enemy attack dodged through (melee hitbox or projectile) extends its
   owner's recovery by 0.25 s. Every successful dodge opens a punish window.
6. Enemies read player dash velocity to trigger EVADE repositioning — dodging changes enemy behavior,
   it is not just a "no-damage button".
7. Attack tokens cap concurrent WINDUP entries at 2, and the EVADE rate limit is 2 per 4 s per enemy,
   so stacked waves stay readable and punishes stay available.
8. Ranged orbs parry off a dodge (§3.3 dash parry): dodging into a `ricochet`-flagged projectile reflects
it back at the enemies — dodging through a ranged attack converts it into offense.

### 6.6 Interpretation notes (resolved during build)

Ambiguities in this section, resolved in game/entities/enemies.py:

- Stagger never cancels WINDUP, ATTACK, or RECOVER (committed sequences, §6.5.1). It blocks decide()
  transitions instead, and a RECOVER that ends while staggered enters FLINCH.
- Whiff-punish (§6.5.5) routes through combat.damage_player into Enemy.extend_recovery. Mid-swing it
  banks into the recover the attack is about to enter. In RECOVER it extends the running recover.
  Idle, such as an orb in flight, it lengthens the cooldown of the attack just used.
- Acolyte movement overlap: dist in (110, 150] with slam cooling matches both the APPROACH and STRAFE
  rows. Band specificity wins: STRAFE is the footsies state, and APPROACH closes from above 150 or when
  slam is ready.
- The Hexcaller orb has no ATTACK phase of its own: the projectile is the active phase, so the sequence
  is windup, fire, RECOVER.

---

## 7. Room, waves, loot, door, end screen

### 7.1 Arena layout

Canvas 1280 × 720. Camera fixed (whole arena visible; shake only, no follow/zoom).

```
+------------------------------------------------------------+
|  wall (40 px)                                               |
|   P1(110,110)                              P2(1170,110)     |
|              (360,210)o              o(920,230)             |
|                                        ══╡DOOR╞═  x=1240    |
|   (420,510)o     player start (200,360)   y∈[312,408]      |
|              (860,490)o             P4(1170,610)            |
|   P3(110,610)                                              |
+------------------------------------------------------------+
   o = pillar, circle r 24 (blocks movement + projectiles)
```

- Play area: x ∈ [40, 1240], y ∈ [40, 680]. Walls are solid; pillars are solid circles r 24.
- Door: right wall center, opening y ∈ [312, 408] (96 px tall). Locked state: red seal glow.
- Spawn portals: P1–P4 (corners), 0.8 s rune-circle telegraph before materialization.
- Ember Cache spawn point: (640, 360); runes at (560, 300), (720, 300), (640, 430).

### 7.2 Wave plan and difficulty curve

Enemy stats are constant; difficulty rises through **count, simultaneity, and threat mixing**.

| Wave | Composition | Spawn schedule | Teaches / demands |
|---|---|---|---|
| 1 | 3 Stalker + 1 Hexcaller | Stalkers at P1, P2, P3 staggered 0.4; Hexcaller P4 | Lunge dodging, orbit footsies, orb sidestep |
| 2 | 2 Acolyte + 2 Hexcaller | Acolytes P1, P3; Hexcallers P2, P4 simultaneous | Charge reading (slam dodge + wall bait), heavy usage vs groups |
| 3A | 1 Acolyte + 2 Hexcaller | Acolyte P2, Hexcallers P1, P4, t = 0 | Maintains pressure from wave 2 |
| 3B | 5 Stalker | All 4 portals, staggered 0.3, triggers at t = 6 or when 3A alive ≤ 1 | Swarm control: Fan/Spin/Comet payoff, dodge cooldown management |

Soft cap: no spawn starts while ≥ 6 enemies are alive; pending spawns wait. Tranche B respects the cap.

Between waves: 2.5 s breather with "WAVE n / 3" banner (0.8 s). No enemies spawn during breather.
Tranche B announces with a "FINAL TRANCHE" sub-banner (0.8 s); the wave counter stays at 3.
Estimated pacing for a seasoned player: wave 1 ≈ 45 s, wave 2 ≈ 70 s, wave 3 ≈ 90 s, total run ≈ 4–6 min.

### 7.3 Loot and money

| Source | Drop |
|---|---|
| Stalker death | 2 coins × value 1 |
| Hexcaller death | 3 coins × value 2 |
| Acolyte death | 4 coins × value 3 |
| Wave 1 clear | 1 heart (+25 HP) at a random pillar-adjacent point |
| Wave 2 clear | 1 heart (+25 HP) |
| Wave 3 clear | Coin burst (all remaining drops) + **Ember Cache** |

Coins: magnet radius 100 (accelerate toward player at 900 px/s²), pickup radius 18, blip SFX,
coin counter in HUD. Total available ≈ 82.

**Ember Cache (the loot choice):** three runes appear in a triangle around center; walking over one
picks it instantly (0.2 s glow, others fade out). Door opens only after a pick.

| Rune | Effect (run-permanent) |
|---|---|
| Rune of Edge | All player damage +20 % (rune_mult stage of the §4 damage pipeline; stacks with riposte and Sunder) |
| Rune of Haste | Move speed +15 % (340 → 391), dodge speed +10 % |
| Rune of Timing | Dodge cooldown 0.55 → 0.42 |

### 7.4 Door and end screen

- Door opens 1.2 s after rune pick: slide animation, light spill particles, rumble SFX, shake 3 px / 0.6.
- Walk-through trigger: player center x ≥ 1244 and 312 ≤ y ≤ 408 → 0.6 s fade → end screen.
- End screen shows: time, kills (per weapon), coins collected, perfect dodges, hits taken, weapons used,
  and a grade:

| Grade | Condition |
|---|---|
| S | time ≤ 210 s and hits taken ≤ 2 |
| A | time ≤ 300 s and hits taken ≤ 5 |
| B | time ≤ 420 s |
| C | otherwise |

"hits taken" counts damage events outside mercy/dodge i-frames. R restarts (same seed option), Esc quits.

### 7.5 Interpretation notes (resolved during build)

- **Banner timing**: §7.2 pins 0.8 s per banner; §9's "fades after 1.2 s"
  loses to the twice-stated 0.8 s (`BANNER_TIME = 0.8`).
- **Soft cap semantics**: the cap gates spawn *starts* — an order whose
  delay has passed waits while ≥ 6 enemies are alive and starts when the
  count drops; materialization is never blocked mid-portal.
- **Tranche B "3A alive ≤ 1"**: counts only once the 3A portals have
  materialized (t ≥ 0.8 s), so B cannot fire before 3A exists. The 6 s
  trigger is measured from the 3A start.
- **Coin burst**: "all remaining drops" collects every coin still on the
  ground (value added, sparkle burst) when wave 3 clears.
- **Pillar positions**: the §7.1 diagram wins — pillars are the interior
  ring (360,210) (920,230) (420,510) (860,490); the corners are spawn
  portals P1-P4. (build-core had them swapped; config fixed.)
- **Door slide duration**: the doc pins the 1.2 s open *delay*, not the
  slide; `DOOR_SLIDE_TIME = 0.6` matches the shake duration.
- **Heart placement**: "random pillar-adjacent point" = one rng-chosen
  pillar, offset toward the arena center by pillar radius + 18.
- **Player death**: runs the same 0.6 s fade to the end screen as the
  walk-through, titled "TRIAL FAILED" (victory false).
- **Rune pickup**: "walked over" = 18 px center distance, the coin
  pickup radius.

---

## 8. Game feel

### 8.1 Hitstop (global freeze timer; entities/AI/projectiles paused, particles + shake + UI keep running)

| Event | Freeze |
|---|---|
| Light hit lands | 0.040 |
| Heavy hit lands | 0.090 |
| Enemy kill | 0.070 |
| Player takes damage | 0.060 |
| Perfect dodge | slow-mo timescale 0.35 for 0.12 real (not a freeze) |

Stacking rule: a new freeze extends the current one up to a 0.09 cap (no runaway stalls).

### 8.2 Screen shake (offset = magnitude × random unit vector, exponential decay τ = 0.06)

| Event | Magnitude | Duration |
|---|---|---|
| Light hit lands | 2.5 px | 0.08 |
| Heavy hit lands | 5 px | 0.14 |
| Acolyte slam active start | 4 px | 0.10 |
| Comet impact | 7 px | 0.22 |
| Charge wall-stop | 5 px | 0.15 |
| Player damaged | 8 px | 0.25 (+ red vignette 0.3) |
| Door open | 3 px | 0.60 |

### 8.3 Particles (pool 512, ring-buffer overwrite; top-down: no gravity, drag 0.9/frame)

| Event | Count | Color | Life |
|---|---|---|---|
| Muzzle flash | 6 | #FFD27A | 0.12 |
| Impact sparks | 8 | #FFE9B0 | 0.25 |
| Enemy death burst | 14 + 3 slow wisps | enemy color | 0.40 |
| Dodge afterimage | ghost sprite / 0.03 | cyan, alpha 0.45 → 0 | 0.25 |
| Parry burst | 6 | #00E5FF (dash cyan) | 0.2 |
| Burn ember (per tick) | 2 | #FF7A2A | 0.5 |
| Comet impact | 24 + expanding shockwave ring | #FF9A3C | 0.5 |
| Coin sparkle | 4 | #FFD700 | 0.3 |
| Door light motes | 1 / s | #FFE9B0 | 1.0 |

### 8.4 Telegraph visual language

- **Enemy windups:** red-orange #FF4A3C ground indicators (arc sector / line / shrinking glow ring),
  pulsing 3 times at 33 / 66 / 100 % of windup, synced to a rising audio cue.
- **Player-favorable signals:** gold #FFD27A (own heavy ring, riposte flash, door light).
- **Dodge-ready pip:** cyan under the HP bar; grey while on cooldown.
- Locked-direction attacks (charge, lunge) draw the full locked line at windup start — the dodge window
  is visually explicit.

### 8.5 Audio (all synthesized at runtime: 22050 Hz, 16-bit mono PCM via `array`; no asset files;
max 24 concurrent voices, oldest dropped; M toggles ambient drone)

| Trigger | Sound spec |
|---|---|
| Repeater fire | noise burst 40 ms, highpass 2 kHz |
| Blade swing | noise 90 ms, bandpass sweep 800 → 300 Hz |
| Hit lands (any) | square 110 Hz 50 ms + noise click |
| Heavy lands | sine 70 Hz 120 ms + noise |
| Enemy kill | saw 220 → 60 Hz, 150 ms |
| Dodge | noise whoosh 120 ms, bandpass 1.5 kHz |
| Perfect dodge | chime 880 + 1320 Hz, 200 ms |
| Orb windup | sine 300 → 600 Hz over windup length |
| Slam windup | low rumble 80 Hz, 0.6 s |
| Charge windup / wall-stop | scrape noise / thud + rumble |
| Comet windup → impact | rising sine → noise 300 ms lowpass + sine drop 120 → 40 Hz |
| Burn tick | soft crackle (noise 30 ms) |
| Coin pickup | blip 990 → 1480 Hz, 60 ms |
| Heart pickup | warm triad 440/550/660, 200 ms |
| Wave clear | 3-note arpeggio 523/659/784 Hz |
| Rune pick | glass chime 1046 Hz |
| Door open | rumble 400 ms + mechanical slide |
| Player hurt | distorted square 90 Hz + noise |

---

## 9. HUD

| Element | Position | Content |
|---|---|---|
| HP bar | bottom-left (24, 664), 220 × 16 | fill #E84A4A, mercy flash white |
| Dodge pip | right of HP bar | cyan ready / grey cooldown arc |
| Ability icon + cooldown | bottom-center | Space ability, radial cooldown |
| Weapon slots 1/2/3 | bottom-right | active highlighted, heavy cooldown arc |
| Coin counter | top-left | icon + total |
| Wave banner | top-center | "WAVE n / 3", fades after 1.2 s |
| Timer | top-right | mm:ss |
| Rune prompt | center, on cache spawn | "Choose your ember" + rune labels on hover |

---

## 10. pygame-ce implementation plan

### 10.1 Module layout

```
second_game/
  main.py              # bootstrap, fixed-timestep loop, game states: PLAY, PAUSE, END
  config.py            # every tunable from this doc, grouped in dicts (SINGLE SOURCE)
  mathx.py             # Vec2 helpers, angle/sector/rect overlap, clamp, rand helpers
  assets.py            # procedural surface generation (player/enemy/pillar/tile/door/rune/coin)
  audio.py             # synth SFX bank (section 8.5), voice manager, playback
  entities/
    player.py          # Player: movement, dodge, riposte, weapon switching, attack state machine
    weapons.py         # Weapon/HitDef dataclasses, combo resolver, per-weapon attack logic
    enemies.py         # Enemy base + Hexcaller/Acolyte/Stalker subclasses + per-enemy FSM
    projectiles.py     # Projectile pool (bullets, beams, orbs), lifetime + wall/pillar checks
    pickups.py         # Coin, Heart, Rune, Cache, Door
  systems/
    combat.py          # damage application, knockback, statuses, hitstop/shake queues, damage numbers
    particles.py       # particle pool + emitters
    camera.py          # shake offset accumulation/decay
    waves.py           # wave director: schedules, portals, breather, cache/door sequence
    ui.py              # HUD, banners, end screen, pause overlay
  tools/
    bot.py             # scripted autopilot for headless verification
    visual_pass.py     # deterministic scenario renderer → PNGs for visual review
  tests/
    test_math.py test_movement.py test_dodge.py test_weapons.py test_combat.py
    test_ai.py test_waves.py test_loot.py test_determinism.py
```

### 10.2 Entity approach

Plain classes + lists (no ECS; < 60 entities worst case). `Game` holds: player, enemies[], projectiles[],
pickups[], particles, camera, wave director, audio, rng (`random.Random(seed)`, seed fixed = 7 for
reproducibility, overridable by env `EMBERGATE_SEED`).

Update order per fixed step: input snapshot → player (movement/dodge/attacks) → weapons resolve →
enemies (FSM) → projectiles → statuses/pickups → particles → camera → wave director → HUD state.

### 10.3 Fixed timestep

```
STEP = 1/60
frame = clock.tick(); acc += min(frame_dt, 0.1)
while acc >= STEP:
    if freeze_timer > 0: freeze_timer -= STEP; update_particles_shake_only(STEP)
    else: update_all(STEP * timescale)   # timescale = 1.0 or 0.35 during perfect-dodge slow-mo
    acc -= STEP
render()  # latest state, no interpolation (60 Hz logic is the render rate)
```

Headless mode: `SDL_VIDEODRIVER=dummy`, `SDL_AUDIODRIVER=dummy`; `main.py --headless --seed N --bot`
runs the scripted bot, prints stats JSON, exit code 0 on completion.

### 10.4 Collision approach

| Case | Test |
|---|---|
| Entity vs entity / projectile vs enemy / pickup | circle-circle |
| Melee sector (slash) | `d² ≤ r²` and `d ≥ 18` and `dot(normalize(enemy − player), facing) ≥ cos(arc/2)` |
| Thrust rect | transform enemy offset into blade frame; `|x| ≤ 45 and |y| ≤ 13` |
| Spin / Comet / Flame / nova | circle-circle at cast point (once per enemy per cast id) |
| Chain lightning | nearest-enemy scan + jump scan (pure geometry, no overlap test) |
| vs walls | clamp position to play AABB |
| vs pillars | circle-circle push-out (player, enemies, blocked projectiles) |
| Separation | pairwise within THINK tick, O(n²), n ≤ 12 — fine |

### 10.5 Data shapes

```python
Vec2 = tuple[float, float]

@dataclass(frozen=True)
class HitDef:
    windup: float; active: float; recover: float
    damage: int; knockback: float
    shape: str            # 'projectile' | 'sector' | 'rect' | 'circle' | 'chain' | 'ground'
    radius: float = 0.0; arc_deg: float = 0.0; lunge: float = 0.0
    effect: str = ''      # 'stagger:0.30' | 'burn' | 'pierce:1' | 'pierce:all' | ''

@dataclass(frozen=True)
class WeaponDef:
    name: str
    hits: list[HitDef]            # exactly 3
    heavy: HitDef; heavy_cooldown: float
    ability_cooldown: float
    cast_speed_mult: float = 1.0  # mage 0.85

@dataclass
class EnemyDef:
    kind: str; hp: int; radius: float; speed_walk: float; speed_dash: float
    bands: dict; cooldowns: dict; fsm: dict   # all numbers from §6

@dataclass
class SpawnOrder:
    kind: str; point: Vec2; delay: float
```

Wave defs are `list[list[SpawnOrder]]`; all tunables live in `config.py` mirroring this doc's tables.

### 10.6 Performance targets

60 FPS with ≤ 12 enemies, ≤ 60 projectiles, 512 particles; all sprites pre-rendered to surfaces in
`assets.py`; particle pool is a preallocated array; no per-frame surface creation.

---

## 11. Verification plan

Headless: pytest with `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy`; synthetic input injection
(key/mouse state dicts fed to the player); deterministic RNG (seed 7).

| Mechanic | Test(s) | Method |
|---|---|---|
| Movement | `test_movement.py` | 60-step sim: reaches 340 ± 2 in ≈ 0.035 s; friction stops in ≈ 0.061 s; diagonal input magnitude = 1 |
| Dodge | `test_dodge.py` | i-frames cover [0, 0.18]; damage during window = 0; cooldown 0.55 from end; attack after 0.12 cancels i-frames; buffered attack fires at end |
| Perfect dodge | `test_combat.py` | overlapping active hitbox during i-frames → 0 dmg, riposte flag, +30 % on next landed hit, cooldown refund 0.15 |
| Combo timing | `test_weapons.py` | hit 2 accepted only inside window else reset; 0.25 buffer fires at legal moment; per-hit damage/knockback match tables |
| Hit shapes | `test_math.py` | sector/rect/circle/chain unit cases with synthetic positions/angles |
| Statuses | `test_combat.py` | burn ticks 3 × 3 over 3 s, refresh not stack; stagger blocks AI transitions |
| Enemy FSM | `test_ai.py` | synthetic distances → APPROACH/STRAFE/RETREAT thresholds exact; Hexcaller hold-fire during player dodge < 60 % windup; Acolyte charge wall-stop self-stagger; Stalker lunge dodged through → +0.25 recover |
| Waves | `test_waves.py` | spawn schedule/delays; wave advance on clear; cache → rune pick → door → walk-through → END sequence |
| Loot | `test_loot.py` | coin magnet homes on the player (no orbit), pickup increments counter; hearts cap at 50; rune effects apply (Edge +20 % dmg measured via test hit) |
| Determinism | `test_determinism.py` | same seed → identical state hash after 600 simulated steps |
| Attack tokens | `test_ai.py` | 3 enemies ready to wind up at once → exactly 2 enter WINDUP; the third defers and keeps moving |
| Dodge rate limit | `test_ai.py` | forced EVADE three times within 2 s → the third is suppressed |
| Universal whiff-punish | `test_combat.py` | dodged Acolyte slam → recover +0.25; dodged Hexcaller orb → shooter recover +0.25, or next cooldown +0.25 when already recovering |
| Orb ricochet (dash parry) | `test_ricochet.py` | head-on dash returns the orb 180°; cross dash tilts the return atan(0.6) toward the dash, under 90° off the reversal; the parried orb flips player-side, damages an enemy through the riposte pipeline, dies on first hit; unflagged projectiles and standing-player hits consume as before |
| Damage pipeline | `test_combat.py` | Rune of Edge + riposte + Sunder on one hit = base × 1.20 × 1.30 × 1.25; identical across two seeded runs |
| Dodge cancel cooldown | `test_dodge.py` | attack cancel at t > 0.12 → 0.55 cooldown starts at the cancel tick |
| Full-run bot | `tools/bot.py` via pytest | autopilot (aim nearest, fire in range, dodge when enemy windup > 0.5 and dist < 150) completes 3 waves in ≤ 400 s sim time without crash; stats JSON emitted |

Visual pass: `tools/visual_pass.py` renders deterministic frames (portal spawn, slam telegraph at 66 %,
dodge-through with spark, Comet impact + zone, cache runes, door open, end screen) to PNGs in the
scratch dir; reviewer/vision checks telegraph readability, hit feedback, HUD legibility at 1280 × 720.
Manual play check: one human run confirming "demanding but fair" (no unavoidable damage sources;
every enemy attack has a visible telegraph and a dodge answer).

---

## 12. Rationale (summary)

The design centers one verb — the dodge — and every system feeds it: enemy windups are long and
committed so dodging is readable; perfect dodges convert defense into riposte damage; cooldown-based
abilities keep pressure on positioning instead of resource micromanagement. Three weapons cover the
Ember Knights pillars (gun, blade, spell) with disjoint hit shapes and heavy effects so combos never
blur. One room, three waves, a rune choice, and a door keep the demo under six minutes while ramping
skill demand: spacing → charge reading → swarm control. Deterministic numbers throughout make the
whole thing testable headless.

### Alternatives considered

1. Stamina/mana resource economy vs pure cooldowns.
2. Impulse-based dash (single velocity spike) vs fixed-speed dodge.
3. Two enemy types (minimum) vs three.
4. ECS architecture vs plain classes.
5. Auto-fire ranged weapon vs click-to-fire.
6. Camera follow with zoom vs fixed full-arena view.
7. Procedural sprite atlas vs vector-drawn shapes.
8. Riposte/dodge-reward system vs plain i-frames only.

### Rejected

- **Mana/stamina economy** — HUD noise without depth in a 5-minute demo; cooldowns already gate usage and keep the dodge as the only resource.
- **Auto-fire ranged** — removes aim skill and contradicts the mouse-aim twin-stick contract.
- **ECS** — under 60 entities; plain classes are faster to build, debug, and test.
- **Randomized room layout** — contract mandates one room; RNG adds risk with no payoff.
- **Physics/ragdoll knockback** — impulse + friction is deterministic, testable, and sufficient.
- **Long post-hit i-frames (≈ 1 s)** — punishes aggression and turns the demo into turtling; 0.40 mercy only.
- **Fourth weapon / more rooms** — scope dilution; three weapons and one room satisfy the contract with depth.
- **Meta-progression** — explicitly out of scope.

---

## 13. Acceptance checklist (maps to REQUIREMENTS.md)

| # | Requirement | Where satisfied |
|---|---|---|
| 1 | Top-down 2D, WASD + mouse aim | §2, §3.1 |
| 2 | 3 unique weapons (ranged / melee w/ forward attack + combos / mage) | §4.1–4.3 (lunges: §4.2) |
| 3 | 3-hit combo + distinct heavy per weapon; no one-block hits | §4.1–4.4 tables |
| 4 | Movement: acceleration, responsiveness | §3.1 (9600/5600/340) |
| 5 | Shift dodge i-frames, interacts with AI | §3.2, §3.3, §6.5 |
| 6 | ≥ 2 enemy types (ranged + melee), moving/attacking/dodging AI | §6.2–6.4 (3 types, FSMs, EVADE states) |
| 7 | Room → waves → loot → door → walk through → end screen | §1, §7 |
| 8 | Challenging but fair for seasoned gamer | §7.2 curve, §6.5 fairness rules, §11 manual check |
| 9 | Game feel: hitstop, shake, particles, telegraphs, audio | §8 |
| 10 | Design-first via arena run | this document |
| 11–12 | Build/verification process | §10, §11 (implementation plan for the builder) |
