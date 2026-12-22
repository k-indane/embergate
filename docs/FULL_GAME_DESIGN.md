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
   on the opposite wall.
4. **Final room** — the Warden + reduced adds. Clearing it opens the
   doors; walking out ends the run in victory with the graded report.
5. **Death** — end screen, run report, grade.

## 2. Map generation (Cult-of-the-Lamb-ish)

- Nodes live on a 4×3 grid. A biased random walk from the start cell
  carves the room tree (connected by construction); side-branch edges
  (p = 0.30 per candidate pair) give rooms 2-4 doors. Start = first
  cell; end = full-graph BFS-farthest cell (the boss room).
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
  hexcallers and acolytes gain weight per room.
- Soft cap (6 alive) still gates spawn starts.
- **Elites** (rooms ≥ 2, per-enemy roll at `elite_chance`): +120% HP,
  +35% damage, +10% speed, larger chassis, gold aura ring.
- **Status ramp**: enemy HP × (1 + ramp × 0.25 × room_index) on top of
  the global HP slider; enemy damage runs through the global damage
  slider. Later rooms hit harder and take longer, gradually.
- **The Warden** (final room): an oversized Iron Acolyte chassis —
  slam + charge inherited, no dodging. HP = ACOL_HP × status ramp ×
  6 × `boss_power`; damage × `boss_power`. At 50% HP it **enrages**:
  +30% damage, +25% speed, red shift, stinger. The HUD shows a boss
  bar (enrage tint) and the FINAL ROOM label.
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
| RUN | rooms | 4-8 | 6 |
| GENERATION | obstacle_density | 0-100% | 55% |
| GENERATION | deco_density | 0-100% | 60% |
| GENERATION | room_size_variance | 0-100% | 50% |
| ENCOUNTERS | enemies_room1 | 2-10 | 4 |
| ENCOUNTERS | enemies_per_room | 0-3 | 0.8 |
| ENCOUNTERS | waves_per_room | 1-3 | 2 |
| ENCOUNTERS | elite_chance | 0-100% | 20% |
| ENCOUNTERS | boss_power | 50-300% | 120% |
| DIFFICULTY | difficulty_ramp | 0-100% | 40% |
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
| `game/dungeon.py` | room graph, per-room specs, keep-outs, flood-fill |
| `game/systems/encounters.py` | budgets, composition, elites, boss plan |
| `game/world.py` | Arena from spec: any-side doors, circle+rect collision |
| `game/systems/scene.py` | procedural bake: gaps, themes, dressing, gates |
| `game/settings.py` | RunSettings + slider specs + session instance |
| `game/core.py` | start_run, _load_room, transitions, boss bar source |
| `game/systems/waves.py` | room director (demo + generated modes) |

## 8. Verification

- `pytest tests/ -q` — 188 tests: demo gates unchanged plus dungeon,
  encounters, run-flow, settings suites.
- `tools/bot.py` — demo gate (victory, frozen room) and
  `--full --easy` (whole dungeon, Warden included, victory gate).
- `tools/visual_pass.py --out DIR` — 13 frames including generated
  rooms, the Warden, non-right doors, the transition fade, and the
  run-report end screen.
- Determinism: same seed + settings → identical state across room
  transitions (`tests/test_determinism.py`, `tests/test_run_flow.py`).