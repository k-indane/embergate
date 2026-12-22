# EMBERGATE — Full-Game Design

Date: 2026-12-21. The design of the full game built on the Trial Room
demo. Build history and milestone contract:
[PLAN_FULL_GAME.md](PLAN_FULL_GAME.md); demo combat design (weapons,
dodge economy, enemy archetypes, game feel) stays in
[GAME_DESIGN.md](GAME_DESIGN.md) and is unchanged.

---

## 1. Run structure

1. **Menu** — weapon select (unchanged) + a SETTINGS panel (TAB):
   sliders for every tunable, grouped RUN / GENERATION / ENCOUNTERS /
   DIFFICULTY / COMBAT. Keyboard + mouse. R resets; values persist
   across restarts within the session.
2. **Run start** — seed (`EMBERGATE_SEED`, default 7) + settings →
   `dungeon.generate_dungeon()` builds the room graph and every room's
   RoomSpec. Deterministic: same seed + settings → identical run. Each
   restart advances the run number (seed + n), so consecutive runs
   differ while the first run reproduces the seed exactly.
3. **Room flow** — enter through the entry door → waves spawn from
   portals → clear all waves → Ember Cache (pick 1 of 3 runes; the same
   rune stacks, cap level 3) → all exit doors open → walk through any
   → fade → next room. The player re-enters through the matching door
   on the opposite wall. Rooms are numbered and typed (§10): supply
   posts skip waves entirely — their doors open a moment after entry —
   and the run's midpoint carries a gatekeeper.
4. **Final room** — the Emberwright (§10): the doors seal, an intro
   cutscene plays, and the smith himself spawns when it ends. Clearing
   him opens the doors; walking out ends the run in victory with the
   graded report.
5. **Death** — end screen, run report, grade.

## 2. Map generation (Cult-of-the-Lamb-ish)

- Nodes live on a 5×5 grid (up to 24 rooms). A biased random walk from
  the start cell carves the room tree (connected by construction);
  side-branch edges (p = 0.30 per candidate pair, capped at
  max(2, rooms//6) extras) give rooms 2-4 doors — and no side branch
  may touch the boss cell, so the final gate is a guaranteed dead end.
  Start = first cell; end = full-graph BFS-farthest cell (the boss
  room). Every node carries its 1-based room number and kind (§10.1);
  numbers order rooms by BFS depth from the start.
- Each edge becomes a door pair sharing one wall fraction (0.30-0.70,
  per-edge RNG) so both rooms' gaps sit at the same point along their
  wall. Gap width 96 px (demo value), clamped clear of corner modules.
- Every wall carries at most one door (grid geometry), so gaps never
  collide.

## 3. Room generation

Per-room RNG streams derive from (run seed, node index) — the game RNG
is never touched, so baking can never drift the simulation.

- **Size**: window-fitting variance slider (0-240 px narrower, 0-140
  shorter; minimum fight area 880×500). Rooms center in the window;
  margins stay night-colored.
- **Theme**: four palettes — Street / Night Market / Transit / Foundry
  — floor tint, wall dressing kit, neon colors, sign text, prop
  weights. Consecutive rooms avoid repeats.
- **Obstacles**: density slider. Circles (pillars r 18-30) + rects
  (cover blocks). Rejection placement with keep-outs: door approaches,
  spawn points, the fight centre, mutual spacing. A coarse flood-fill
  validates every door, spawn point and the centre are reachable;
  blocking obstacles are removed until valid.
- **Dressing**: asphalt patches, cracks, manholes, puddles, decals,
  vents, lane paint, wall-band storefronts, road vignettes — all
  seeded, all from the existing kit, density-scaled.
- **Spawn points**: 4-6 per room near walls/corners, clear of doors.

## 4. Encounters and difficulty

- Budget per room: `enemies_room1 + enemies_per_room × room_index`
  (±1 jitter, floor 2), split into `waves_per_room` waves (big waves
  first, 0.4 s stagger inside each wave).
- Composition shifts with depth: stalkers dominate early rooms;
  hexcallers and acolytes gain weight per room. The roster expansion
  (§9) staggers seven new kinds in from room 2; room 1 stays the
  proven duel.
- Soft cap (6 alive) still gates spawn starts.
- **Elites** (rooms ≥ 2, per-enemy roll at `elite_chance`): +120% HP,
  +35% damage, +10% speed, larger chassis, gold aura ring.
- **Status ramp**: enemy HP × (1 + ramp × 0.25 × room_index) on top of
  the global HP slider; enemy damage runs through the global damage
  slider. Later rooms hit harder and take longer, gradually.
- **The Warden** (gatekeeper room, §10.1): an oversized Iron Acolyte
  chassis — slam + charge inherited, no dodging. The mid-run slot
  scales him to half HP and 0.7× damage (`WARDEN_GATEKEEPER_*`) — a
  check, not the run's end. At 50% HP it **enrages**: +30% damage,
  +25% speed, red shift, stinger. The HUD shows a boss bar (enrage
  tint).
- **The Emberwright** (final room, §10.3): three acts, seven moves,
  ~1.5× the Warden's HP at default settings — the run's ultimate
  check. The final room's wave plan carries no orders; the intro
  cutscene spawns him (§10.4).
- **Grade** scales with run length: S ≤ 45 s/room and ≤ 2 hits,
  A ≤ 65 s/room, B ≤ 95 s/room, else C. The end screen reports rooms
  cleared, time, kills, coins, dodges, hits, weapons.

## 5. Settings (the slider contract)

Every field lives in `game/settings.py::RunSettings` with a slider
spec (label, range, step, default, group). The menu edits a
session-global instance; `Game` snapshots it at run start, so a
mid-run menu edit can never leak into a live simulation.

| Group | Key | Range | Default |
|---|---|---|---|
| RUN | rooms | 4-24 | 20 |
| GENERATION | obstacle_density | 0-100% | 55% |
| GENERATION | deco_density | 0-100% | 60% |
| GENERATION | room_size_variance | 0-100% | 50% |
| ENCOUNTERS | enemies_room1 | 2-10 | 4 |
| ENCOUNTERS | enemies_per_room | 0-3 | 0.35 |
| ENCOUNTERS | waves_per_room | 1-3 | 2 |
| ENCOUNTERS | elite_chance | 0-100% | 20% |
| ENCOUNTERS | boss_power | 50-300% | 120% |
| DIFFICULTY | difficulty_ramp | 0-100% | 30% |
| DIFFICULTY | enemy_hp_mult | 50-200% | 100% |
| DIFFICULTY | enemy_dmg_mult | 50-200% | 100% |
| COMBAT | weapon_dmg_mult | 50-200% | 100% |
| COMBAT | player_hp | 25-150 | 50 |
| COMBAT | player_speed_mult | 70-140% | 100% |
| COMBAT | dodge_cd_mult | 60-150% | 100% |

Application funnels (one each): weapon damage → `combat.hit_enemy` /
`tick_damage`; enemy damage → `combat.damage_player` (owner `dmg_mult`
for elites/Warden included); enemy HP/ramp → enemy constructors via
`enemies.status_mult`; player stats → `Player`; everything else → the
generators read the snapshot directly.

## 6. Runes stack

One cache per room. Picking the same rune levels it up (cap 3):
Edge +20% damage per level, Haste +15% move / +10% dodge speed per
level, Timing dodge-cooldown cut at level 1 plus 40 ms per extra
level.

## 7. Code map (full-game additions)

| File | Role |
|---|---|
| `game/dungeon.py` | room graph, per-room specs, keep-outs, flood-fill, room numbers + kinds (§10.1) |
| `game/systems/encounters.py` | budgets, composition, elites, boss plans, final-room kind |
| `game/world.py` | Arena from spec: any-side doors, circle+rect collision |
| `game/systems/scene.py` | procedural bake: gaps, themes, dressing, gates |
| `game/settings.py` | RunSettings + slider specs + session instance |
| `game/core.py` | start_run, _load_room, transitions, boss bar source, cutscene freeze |
| `game/systems/waves.py` | room director (demo + generated + room-kind modes) |
| `game/systems/shop.py` | supply posts: FENCE-9, deterministic stock, trade panel (§10.2) |
| `game/systems/cutscene.py` | final-room intro: fixed dialogue script, letterbox, skip (§10.4) |

## 8. Verification

- `pytest tests/ -q` — 257 tests: demo gates unchanged plus dungeon,
  encounters, run-flow, settings, roster, shop, and Emberwright suites.
- `tools/bot.py` — demo gate (victory, frozen room) and
  `--full --easy` (whole 20-room dungeon: supply posts, gatekeeper
  and the Emberwright included; victory + purchase gate).
- `tools/visual_pass.py --out DIR` — 18 frames including generated
  rooms, the supply post + trade panel, the intro cutscene, the
  Emberwright (acts 1 and 3), non-right doors, the transition fade,
  the run-report end screen, and the roster parade.
- Determinism: same seed + settings → identical state across room
  transitions (`tests/test_determinism.py`, `tests/test_run_flow.py`).

## 9. Enemy roster expansion (2026-12-21)

Operator ask: at least 10 distinct enemies — more than the three demo
archetypes — each with unique abilities and attacks (mixed ranged /
casting / melee), quick synthesized voice trills, and occasional small
taunt captions above their heads with per-kind personality dialogue,
cohesive with the game's style. Larger chassis variants may serve as
bosses: the Warden remains the oversized Iron Acolyte.

### 9.1 The roster

| Kind | Role | Signature ability | Enters by |
|---|---|---|---|
| stalker | fast melee | orbit footsies + committed lunge | room 1 |
| hexcaller | ranged caster | parryable Soul Orb | room 1 |
| acolyte | heavy melee | overhead slam + wall-stopping charge | room 1 |
| cinder | suicide racer | fuse windup → blast + scorch pool; dies detonating | room 2 |
| splitter | melee swarm | divides into 2 Shardlings on death | room 2 |
| deadbolt | ranged sniper | laser-sight scope, fast parryable shot | room 3 |
| hookline | grappler | chain reel-in, then a 360° bash | room 3 |
| siphon | ranged drainer | drain beam that heals itself | room 4 |
| bulwark | tank | frontal shield (stagger breaks it) + shove | room 4 |
| nexus | summoner caster | chants Stalkers (soft-cap gated) + zap | room 5 |
| warden | boss | the oversized acolyte, enrage phase | final room |
| shardling | offspring | Splitter mitosis only; never planned | — |

Room-1 composition is unchanged (the proven duel); each new kind joins
on a slower depth curve (`encounters.composition_weights`). Elites and
the status ramp apply to every kind; loot tables cover all eleven.

### 9.2 Signature mechanics

- **Cinder** — weaving sprint, one-way fuse windup (0.5 s, expanding
  ring telegraph): blast r74 / 18 dmg + a 3 s scorch pool ticking 3
  dmg (quiet DoT ticks — they never count as `hits_taken`, so grading
  stays fair). Killing it detonates a smaller dead-man blast
  (r40 / 10) that stays inside blade reach at full extension.
- **Bulwark** — front shield cuts damage arriving from the player side
  to ×0.45 (frontal test: `kb_dir · shield_dir ≤ -0.2`); stagger drops
  it for 3 s — flank or break it. Shove: r92 / 110° wedge, 16 dmg,
  heavy knockback. It does not dodge; the wall does not dodge.
- **Siphon** — committed drain beam (angle locks at 60% of the
  windup, clipped at cover): 5 dmg per 0.35 s tick while the player
  stands in it, healing Siphon ×0.8 per point drained. Hold-fire rule
  applies (no cast into dodge i-frames).
- **Splitter** — membrane lash; on death divides into 2 Shardlings
  (tiny, fast, committed nip-dashes). Shardlings never divide.
- **Hookline** — hook projectile with the shared `pull` flag: a landed
  hit reels the player toward it (knockback aims at the owner),
  enabling the follow-up 360° bash within the combo window.
- **Deadbolt** — 0.95 s scope windup, laser locks at 55%, then a fast
  (760 px/s) parryable shot. Keeps the lane long (retreats below
  290 px, cornered exception).
- **Nexus** — chant windup queues a Stalker portal (soft-cap gated,
  never within 140 px of the player); point-defence zap when crowded;
  warps away from rushers.

### 9.3 Personality: taunt captions + voice trills

Every kind owns a `TAUNTS` line pool and a `VOICE` synth cue (12 trills
total, one per kind). A caption lands 2-5 s after materialization,
then every 7-13 s (elites ×0.75), rendered as a small digital-face
bubble above the head with the kind's accent rim; at most 2 captions
are live at once (others defer a second). The voice trill plays on
materialization and with each caption; attack cues are per-kind.
Caption timing uses a private per-enemy `random.Random` seeded off the
run seed — it never draws from `game.rng`, so simulation determinism
and the state hash are untouched (`tests/test_roster.py` pins this).

### 9.4 Code map (roster additions)

| File | Role |
|---|---|
| `game/entities/enemies.py` | the 8 new kinds + Shardling; base taunt/caption system, `ATTACK_SOUNDS` / `ATTACK_FLASH` / overlay / `on_death` hooks |
| `game/config.py` | per-kind tunables, taunt timing, `LOOT_COINS` entries |
| `game/audio.py` | 12 voice trills + 14 attack cues (all synthesized) |
| `game/systems/encounters.py` | `ROOM_KINDS` + the depth curve |
| `game/systems/combat.py` | directional shield cut; scorch zone ticks |
| `game/entities/projectiles.py` | `pull` flag for the hook weight |
| `tools/visual_pass.py` | frame 14: the roster parade |
| `tests/test_roster.py` | per-kind contract tests + caption lifecycle |

## 10. The 20-room addendum (2026-12-21)

Operator ask: ~20 rooms per run, supply shops at rooms 7 / 14 / 19,
and a room-20 ultra-hard unique boss — harder than any boss before —
with a designed character, extensive dialogue against the player
character, unique moves, an entry cutscene, and enough HP for a
decently long fight.

### 10.1 Numbered rooms and kinds

`dungeon._assign_labels` is a pure function of the graph (no RNG): it
numbers every node 1-based by BFS depth from the start (visit index
breaks ties; the boss room is forced to the final number) and assigns
each room a kind:

| Kind | Default-20 slot | Slot rule | Content |
|---|---|---|---|
| start | 1 | always | the proven duel (unchanged) |
| shop | 7, 14, 19 | `round(f × rooms)` for f ∈ {0.35, 0.70, 0.95}, clamped to [2, n−1] | supply post (§10.2) — no waves, no cache |
| gatekeeper | 10 | `round(rooms / 2)`, clamped to [2, n−1], only when the slot is free | the Warden at half strength (§4) |
| boss | 20 | the BFS-farthest cell | the Emberwright (§10.3) |
| combat | the rest | — | waves → cache → doors |

Slots compute from the run length, so short runs still read as runs:
a 4-room run gets one shop, one gate, one boss (clamped to distinct
interior cells). The graph grew to a 5×5 grid (up to 24 rooms), side
branches cap at `max(2, rooms//6)`, and no side branch may touch the
boss cell — the final gate is a guaranteed dead end (§2). The HUD
shows the room number and kind; shop doors open `SHOP_DOOR_DELAY`
(1.2 s) after entry, boss rooms seal for the cutscene (§10.4).

### 10.2 Supply posts (rooms 7 / 14 / 19)

FENCE-9, the fence bot, holds court at the room centre: a striped
awning stall (pink/steel stripes on 5 px poles), a rim-lit hooded
vendor, a backed SUPPLY sign, goods on the counter. Safe room — no
waves, no cache; the doors open 1.2 s after entry. E inside 120 px
opens the trade panel; the sim clock freezes (State.SHOP); 1-6 / click
buys, E / Esc closes.

Fixed six-row catalog (layout stability); stock is assigned per post
by `make_shop` from a private stream seeded off (run seed, room
index) — never game.rng:

| Row | Item | Cost | Effect | Base stock |
|---|---|---|---|---|
| 1 | EMBER TONIC | 15 | restore 30 HP | 2 |
| 2 | ASH PLATING | 30 | +10 max HP (run-long), restore 10 | 1 |
| 3 | FORGE WHETSTONE | 35 | +8% weapon damage (run-long) | 1 |
| 4 | EMBER SHARD | 25 | +1 Edge rune (cap 3) | one rune row |
| 5 | HASTE COIL | 25 | +1 Haste rune (cap 3) | per post, |
| 6 | TIMING GEAR | 25 | +1 Timing rune (cap 3) | rotating by seed |

Run-long bonuses funnel through single points — `game.bonus_max_hp`
(player max HP) and `game.bonus_dmg_mult` (combat damage) — the same
discipline as the settings sliders. Every purchase increments
`stats["purchases"]`, surfaced in the bot JSON: a zero count is
positive evidence the economy cannot drift the baseline, and the gate
asserts ≥ 1 purchase across a full run.

### 10.3 The Emberwright — the final boss

The smith who forged every gate in the run. A unique chassis (not a
reskin): furnace torso over a crucible core, pulsing molten veins,
anvil pauldrons with gold top edges, a smith's helm with a vertical
slit of fire-light, the forge-hammer with an animated swing (raised
through windups, fallen through slams), and the orbiting gate-frames
of every door the runner broke. Forge-gold over dark iron; the last
act runs white-hot — heated hull tint, burning rim, radiating heat
rings, wide white core.

HP = ACOL_HP × status ramp × 9 × `boss_power` (~1.5× the Warden at
default settings — a deliberately long fight); damage × 1.15 ×
`boss_power`. He does not dodge (evade 0) — he tanks. Three acts:
**THE REFORGING** at 66%, **WHITE-HOT** at 33% (cooldowns ×0.65,
speed ×1.15); the boss bar shows both thresholds as PHASE_MARKS
ticks. Act breaks land as stingers (burst + ring + shake + toll) with
a spoken line.

| # | Move | Act | Shape | Numbers |
|---|---|---|---|---|
| 1 | Anvil Slam | 1+ | hammer sweep — sector melee | 0.62 s windup; r112 / 100° arc; 17 dmg; KB 280; cd 2.6 |
| 2 | Gate-Shard Volley | 1+ | parryable fan of forge shards — a dodge bats them back (§3.3) | 0.50 s windup; 5/7/9 shards per act; 64° fan; 380 px/s; 9 dmg |
| 3 | Temper Strike | 1+ | committed dash trailing fire; the wall stop staggers him (the charge's punish contract) | 240-520 px trigger; 0.45 s windup; 520 px/s; 14 dmg; scorch trail r34, 3/0.5 s |
| 4 | Forge Nova | 2+ | the crucible vents: an expanding ring bands the room; dodge i-frames pass through | 0.80 s windup; r→330 over 0.95 s; 26 px band; 15 dmg |
| 5 | Shard Call | 2+ | the orbiting gate-frames give birth to shard sentinels | 2 per call; alive cap 3; cd 9 s |
| 6 | Meteor Forge | 3 | the hall's sky rains forged metal; telegraphed impacts leave ember pools | 0.70 s windup; 6 impacts; fuses 0.9-2.4 s; r55 / 12 dmg; scorch r42, 3/0.5 s, 2.6 s |
| 7 | The Making | <15% | once per fight: after a slam, 60% chance to wind up again immediately | the hammer chain |

Every meteor impact routes through the full `damage_player` funnel —
dodge i-frames eat it, a perfect dodge earns the whiff-punish.
Impacts and scorch pools are zone state (`combat.update_zones`),
drawn as forged-metal rings with fuse countdowns.

**Dialogue.** The smith's voice is scripture and workshop — measured,
respectful of strength, not cruel: the keeper of the last gate. An
8-line taunt pool, act-break lines ("I will reforge what you unmade."
/ "You have been very loud, runner. Let me make you quiet."), and a
death line ("carry it well. — the last gate opens.") ride the roster's
caption system (§9.3).

**RNG contract.** Committed AI rolls (the meteor chance, The Making's
chain) draw from the run's seeded RNG like every other enemy
commitment; the meteor spread and all dialogue/taunt lines draw from
the private per-enemy stream seeded off the run seed — visual spread
and chatter never shift the simulation's RNG timeline.

Loot: `LOOT_COINS["emberwright"] = (8, 5)` — the final boss pays like
one; the room-clear coin burst sweeps it up with the rest.

### 10.4 The intro cutscene

Walking into room 20 seals the doors: the hall darkens (veil ramp),
the anvil's glow rises at the centre, and the Emberwright speaks —
six fixed beats (no RNG) of dialogue against the runner. The runner,
silent for the whole run, gets one designed exchange with the final
boss:

| # | Speaker | Line | Seconds |
|---|---|---|---|
| 1 | EMBERWRIGHT | So. The little hand that unmade my gates. | 3.2 |
| 2 | RUNNER | You built these halls. | 2.4 |
| 3 | EMBERWRIGHT | I forged every door you walked through. Twenty rooms of fire and stubbornness — and you unwrote them with a repeater and nerve. | 4.6 |
| 4 | RUNNER | Doors are meant to open. | 2.4 |
| 5 | EMBERWRIGHT | Yes. That is what I love about them. And you, runner — you are my last gate. Walk through me, if you can. | 4.6 |
| 6 | EMBERWRIGHT | The anvil does not ask the metal. STAND. | 2.4 |

Then the hammer strike (white-gold flash + shake + toll), the name
card — "THE EMBERWRIGHT / Smith of the Last Gate — keeper of every
door you broke" — and the fight. Letterbox bars with forge-gold trim,
caption plates colour-keyed per speaker, an on-screen skip hint
(E / Space / Enter / Esc). The sim is frozen while the cutscene runs
(only cutscene, fx and camera tick), so beat timing is exact and
frames reproducible. The final room's wave plan carries no orders
(`final_plan` → one empty wave); `core._spawn_final_boss`
materializes the Emberwright at the anvil the moment the cutscene
ends, and the director's empty wave still drives the CLEARING → cache
→ doors flow after the kill.

### 10.5 Code map (addendum)

| File | Role |
|---|---|
| `game/dungeon.py` | 5×5 grid, room numbers + kinds, side-branch cap, boss dead end (§10.1) |
| `game/systems/shop.py` | supply posts: FENCE-9 stall, deterministic stock, trade panel (§10.2) |
| `game/systems/cutscene.py` | final-room intro: fixed script, letterbox, captions, skip (§10.4) |
| `game/entities/enemies.py` | the Emberwright: chassis, 3 acts, 7 moves, dialogue (§10.3) |
| `game/systems/encounters.py` | `FINAL_BOSS_KIND`, gatekeeper scaling, empty final plan |
| `game/systems/combat.py` | meteor/scorch zone state; run-long damage bonus funnel |
| `game/systems/waves.py` | room-kind director modes (shop door delay, kind banners) |
| `game/audio.py` | shop cues + Emberwright voice/move cues (all synthesized) |
| `tools/visual_pass.py` | frames 15-18: supply post, trade panel, cutscene, white-hot act |
| `tests/test_shop.py`, `tests/test_emberwright.py` | the addendum contract suites |