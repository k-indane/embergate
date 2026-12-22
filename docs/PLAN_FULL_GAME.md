# EMBERGATE — Full Game Plan (demo → procedural run-based roguelite)

Date: 2026-12-21. Source: operator ask — expand the Trial Room demo into a
full game: procedurally generated rooms per run, a connected room map with
doors on any wall, gradual difficulty, a skill-check final room, and a
pre-run settings screen with sliders for every major tunable.

This plan is the build contract. REQUIREMENTS.md stays the demo contract;
the operator addendum in REQUIREMENTS.md supersedes its "one room" scope.

---

## 1. What changes vs the demo

| Demo (current) | Full game |
|---|---|
| One frozen room (SEC-04 street) | 4–8 procedurally generated rooms per run (default 6) |
| One door, right wall only | Doors on top/left/right/bottom; rooms connect via matching wall doors; some rooms have 2–4 doors |
| Fixed wave plan (3 waves) | Per-room procedural wave plans; enemy count/placement generated; count grows slightly per room |
| Fixed enemy stats | Enemy HP/damage scale with room index (difficulty ramp slider) + elite variants + final-room boss |
| Fixed player stats | Player HP/speed/dodge-cd, weapon damage, enemy damage all slider-adjustable before the run |
| Rune cache once, then end | Rune cache after EVERY room (runes stack, cap 3 levels); final room = boss room |
| End screen grade (fixed times) | Grade scales with rooms cleared; end screen shows the full run report |

Unchanged (the demo's proven core): twin-stick controls, dodge/riposte/
ricochet skill axis, 3 weapons + combos/heavies/abilities, 3 enemy archetypes
with telegraphed committed attacks, hitstop/shake/particles/audio juice,
fixed-timestep determinism, procedural art + synthesized audio only.

## 2. Run structure

1. **Menu** — weapon select (unchanged) + new SETTINGS PANEL: sliders for
   every tunable below, grouped RUN / GENERATION / ENCOUNTERS / DIFFICULTY /
   COMBAT. Keyboard + mouse. Values persist across restarts within the
   session; `R` resets to defaults.
2. **Run start** — seed (env `EMBERGATE_SEED`, default 7) + settings →
   `dungeon.generate_dungeon()` builds the room graph and every RoomSpec.
   Deterministic: same seed + same settings → identical run.
3. **Room flow** — enter through the entry door → wave plans spawn via
   portals → clear all waves → Ember Cache (choose 1 of 3 runes; runes
   stack up to level 3) → ALL exit doors open → walk through any open door
   → fade → next room. Player re-enters through the matching door.
4. **Final room** — boss room: "The Warden" (elite acolyte chassis, large
   HP/damage, enrage phase at 50%) plus adds. Clearing it opens the exit
   door; walking through ends the run in victory with the graded report.
5. **Death** — end screen, run report, grade.

### Map generation (Cult-of-the-Lamb-ish, grid walk)

- Nodes live on a small grid (up to 4×3). A random walk from the start cell
  carves the room tree (connected by construction); occasional side branches
  give rooms multiple doors; one optional extra loop edge (p≈0.35) when the
  graph allows it.
- Start = first cell; **end = BFS-farthest cell** (the boss room).
- Each edge becomes a door pair: a shared wall fraction (0.30–0.70 along the
  wall, per-edge RNG) so both rooms' gaps align relative to the wall.
- Door gap width 96 px (demo value), min separation enforced per wall.

### Room generation (every element, every room)

Per-room RNG streams seeded from (run seed, node index) — never the game RNG:

- **Size**: window-fitting variance slider (0–240 px narrower, 0–140 shorter,
  minimum play area 880×500).
- **Theme**: 4 palettes (Street / Night Market / Transit / Foundry) — floor
  tint, wall dressing kit, neon colours, sign text, prop weights. Consecutive
  rooms avoid the same theme when possible.
- **Obstacles**: density slider. Circles (pillars r18–30) + rects (cover
  blocks). Rejection placement with keep-outs: door approaches, spawn
  points, prop/obstacle spacing, outer-ring bias (fight centre stays open).
  A coarse flood-fill validates every door is reachable from the entry;
  blocking obstacles are removed and re-rolled.
- **Floor dressing**: asphalt patches, cracks, manholes, puddles, decals,
  vents, lane paint, road vignettes — all seeded, all from the existing kit.
- **Spawn points**: 4–6 per room near walls/corners, away from doors and
  the entry.

## 3. Encounters & difficulty

- Enemy budget per room: `enemies_room1 + enemies_per_room × room_index`
  (±1 jitter), split into `waves_per_room` waves.
- Composition shifts with depth: stalkers dominate early; hexcallers and
  acolytes gain weight per room.
- Spawn points picked procedurally from the room's point list; staggered
  delays; the soft cap (6 alive) still gates spawn starts.
- **Elite roll** (settings `elite_chance`, rooms ≥ 2): +120% HP, +35%
  damage, +10% speed, larger chassis, aura ring.
- **Status ramp**: enemy HP ×(1 + ramp×0.25×room_index) where ramp is the
  difficulty slider; enemy damage × `enemy_dmg_mult` (global) — the ramp
  makes later rooms hit harder and take longer, gradually, as asked.
- **Boss room**: Warden + reduced adds; `boss_power` scales its HP/damage.
- Grade: per-room time budgets (S ≤ 45 s/room & ≤ 2 hits, A ≤ 65, B ≤ 95)
  so grading scales with run length.

## 4. Settings (the slider contract)

Every field lives in `game/settings.py::RunSettings` with a slider spec
(label, range, step, default, group). Menu edits a session-global instance;
`Game` snapshots it at run start.

| Group | Key | Range | Default | Applies |
|---|---|---|---|---|
| RUN | rooms | 4–8 | 6 | dungeon size |
| GENERATION | obstacle_density | 0–100% | 55 | obstacles per room |
| GENERATION | deco_density | 0–100% | 60 | floor/prop dressing count |
| GENERATION | room_size_variance | 0–100% | 50 | room size spread |
| ENCOUNTERS | enemies_room1 | 2–10 | 4 | room-1 budget |
| ENCOUNTERS | enemies_per_room | 0–3 (step .5) | 0.8 | budget growth per room |
| ENCOUNTERS | waves_per_room | 1–3 | 2 | waves per room |
| ENCOUNTERS | elite_chance | 0–100% | 20 | elite roll per enemy (rooms ≥2) |
| ENCOUNTERS | boss_power | 50–300% | 120 | Warden HP/damage |
| DIFFICULTY | difficulty_ramp | 0–100% | 40 | per-room HP growth |
| DIFFICULTY | enemy_hp | 50–200% | 100 | global enemy HP |
| DIFFICULTY | enemy_dmg | 50–200% | 100 | global enemy damage to player |
| COMBAT | weapon_dmg | 50–200% | 100 | all player damage dealt |
| COMBAT | player_hp | 25–150 | 50 | player max HP |
| COMBAT | player_speed | 70–140% | 100 | move speed |
| COMBAT | dodge_cd | 60–150% | 100 | dodge cooldown |

Application points (single funnel each, no scattered reads):
- weapon dmg → `combat.hit_enemy` / `combat.tick_damage`
- enemy dmg → `combat.damage_player`
- enemy HP/ramp → enemy constructors via `game.settings` + `game.room_index`
- player stats → `Player` (hp, speed, dodge cd)
- everything else → generators read `settings` directly

## 5. Code layout

| File | Change |
|---|---|
| `game/settings.py` | NEW — RunSettings, slider specs, session instance |
| `game/dungeon.py` | NEW — map graph, room specs, obstacle/spawn placement, flood-fill validation |
| `game/world.py` | REWRITE — Arena from spec: doors on any side, circle+rect obstacle collision, per-side trigger |
| `game/systems/scene.py` | REWRITE bake — fully procedural per spec (wall gaps at doors, seeded dressing, theme palettes, per-side gates) |
| `game/systems/props.py` | UPDATE — keep-outs read spec doors/obstacles |
| `game/systems/encounters.py` | NEW — per-room wave plans, composition weights, elites, boss |
| `game/systems/waves.py` | GENERALIZE — room director: wave plans → cache → open all doors → hand off to Game |
| `game/entities/enemies.py` | ADD — settings-scaled HP, elite flag/aura, Warden boss class |
| `game/core.py` | UPDATE — dungeon load, room transitions (fade), HUD room counter + boss bar, menu settings mode |
| `game/systems/ui.py` | UPDATE — settings panel + sliders, room/boss HUD, end-screen run report |
| `game/entities/player.py`, `systems/combat.py` | small — settings application points |
| `tools/bot.py`, `tools/visual_pass.py` | UPDATE — multi-room autopilot + new verification scenes |
| `tests/` | UPDATE + NEW (settings, dungeon, encounters, transitions, menu sliders) |

## 6. Milestones (each lands green: pytest + bot; visuals gated on frames)

1. **M0** plan doc (this file) + baseline gates recorded. ✔
2. **M1** settings system + menu slider panel + application points + tests.
3. **M2** world/scene generalization: any-side doors, obstacles, procedural
   bake, themes. Demo room becomes generated room 0; game stays playable.
4. **M3** dungeon map + encounters + room director + boss/enemies.
5. **M4** core run flow: transitions, HUD, end screen, restart; bot + tests.
6. **M5** visual pass (frames + vision critique), docs (README, REQUIREMENTS
   addendum, FULL_GAME_DESIGN), final gates, commits per milestone.

## 7. Validation (more than once, per operator ask)

- `pytest tests/ -q` green after every milestone.
- `tools/bot.py` multi-room autopilot: clears rooms with default settings;
  full-run victory on an easy-settings profile (proves the whole loop,
  boss included, end to end).
- `tools/visual_pass.py` frames: menu+sliders, two different generated
  rooms, boss room, non-right door open, transition fade, end screen →
  vision critique per the pygame-visual-iteration skill.
- Determinism: same seed+settings → identical state hash (test_determinism
  extended across a room transition).
- Negative probes: obstacle flood-fill (no sealed rooms), door keep-outs,
  settings clamping, elite/boss scaling actually applied.

---

## 8. The 20-room addendum — build history (2026-12-21)

Operator ask (second addendum): ~20 rooms per run, supply shops at
rooms 7 / 14 / 19, and a room-20 ultra-hard unique boss — a designed
character with detailed art, extensive dialogue against the player
character, unique moves, an entry cutscene, and enough HP for a
decently long fight. Contract: REQUIREMENTS.md "20-room addendum";
design: FULL_GAME_DESIGN.md §10.

| Milestone | Scope | Verification | Commit |
|---|---|---|---|
| M1 | 20-room runs: 5×5 grid, rooms slider 4-24 (default 20), numbered rooms + kinds (shops 7/14/19, gatekeeper at midpoint, boss last), side-branch cap + guaranteed boss dead end, growth defaults retuned for long runs | pytest 219 green; bot `--full --easy` clears 20/20 rooms (victory) | `cb1c230` |
| M2 | Supply posts: FENCE-9 stall, deterministic stock (run seed + room index, one rune line per post), trade panel with frozen sim, run-long bonuses (`bonus_max_hp` / `bonus_dmg_mult`), door-open delay, shop cues, `purchases` counter in the bot JSON | pytest green incl. the 15-test shop suite; bot gate asserts ≥ 1 purchase per full run | `aca4a64` |
| M3 | The Emberwright: unique chassis (furnace torso, crucible core, forge-hammer, orbiting gate-frames), 3 acts at 66%/33%, 7 moves (slam, parryable shard volley, temper strike + wall-stagger punish, forge nova, capped shard call, meteor forge + ember pools, The Making hammer chain), dialogue (taunts, act breaks, death line), intro cutscene (fixed 6-beat script, letterbox, skip, frozen sim), cutscene-owned boss spawn, ~1.5× Warden HP | pytest 257 green (23-test Emberwright suite); bot `--full --easy` victory in 198.7 s with stats byte-identical to the pre-boss baseline (no RNG drift) | this commit |
| M4 | Docs ripple (REQUIREMENTS addendum, FULL_GAME_DESIGN §10, README, this table), visual frames 15-18 + vision critique, final gates | pytest 257; bot victory; frames reviewed: detailed smith reads at zoom, cutscene clean (letterbox + caption + anvil glow), act 3 reads white-hot | this commit |

Build notes (findings, not tuning):

- The bot's easy profile was retuned for 20 rooms (player_hp 150,
  enemy hp/dmg ×0.7/×0.5, ramp 0.12, boss_power 0.7): the old curves
  were calibrated on 4-8 room runs. The gate stays the balance
  contract — the profile is the verification tool, and no assertion
  was weakened to force green.
- Bot robustness fixes came from probes, not tuning: a progress-based
  stuck breaker with a committed perpendicular detour, a flank breaker
  for foes pinned behind cover, and game-side keep-out tightening
  (centre 70→100 px; rect keep-out = ring radius + half-diagonal) so
  the rune ring is genuinely obstacle-free. Side-branch shortcuts that
  let the bot surf past the intended run length were closed by the
  branch cap + boss dead end.
- Phase-3 white-hot readability iterated against pixel probes + zoomed
  vision crops: the base floor bloom buried the aura halo (heat rings
  moved into the chassis draw path, over the bloom), and a pale hull
  fill read as "grey plating" — the final read is dark iron + burning
  rim + radiating rings + wide white core, per the dark-chassis /
  bright-accents rule.
- The cutscene owns the final room's entrance: `final_plan` returns
  one empty wave, so the director's CLEARING → cache → doors flow
  still runs after the kill, and the boss bar's PHASE_MARKS ticks are
  exactly the act-break thresholds.