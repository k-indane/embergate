# Night City Street Theme (SEC-04)

Presentation retheme of the Trial Room (2026-12-21, operator spec).
Gameplay is untouched: combat logic, hitboxes, controls, arena geometry,
wave/loot/door rules, and the 1280x720 window are exactly as in
GAME_DESIGN.md. This doc maps the visual system. A follow-up detail
pass removed the cursor laser sight and added seed-driven edge clutter,
enemy armor accents, wall structure, and street wear — presentation only.

## Modules

| File | Role |
|---|---|
| `game/theme.py` | Palette, role-based fonts (industrial / digital / cjk), cached neon text, bevel/rivet/glow helpers |
| `game/systems/scene.py` | Modular street kit + `RoomSpec`; bakes the static room once; per-frame light pulses and the exit gate |
| `game/systems/props.py` | Procedural edge-prop kit: `PropSpec` + seeded `generate_props()` lining room edges/corners with crates, barrels, boxes, and more |
| `game/systems/atmosphere.py` | Rain, steam wisps, swaying cables, vignette — pure functions of game time |
| `game/systems/ui.py` | Steel HUD bars, widgets, banners, pause/end screens |
| `game/config.py` | Presentation constants live in the bottom block; gameplay values above are untouched |

## Kit structure (procedural readiness)

`Scene.bake()` consumes a `RoomSpec` (play rect, wall thickness, door,
pillars, seed, sector tag). `spec_from_config()` derives one from the
current arena; a future room generator emits specs instead. Kit
functions are composable and individually callable:

- **Floor tiles:** `asphalt_base`, `curb_ring`, `gutter_grates`,
  `lane_markings` (dashed lane line, turn arrows, SEC-04 stencils),
  `crosswalk`, `manhole`, `puddle` (baked neon reflection masks),
  `floor_decals` (cardboard, oil stains).
- **Perimeter:** `wall_band`, `pipes`, `awning`, `ac_unit`, `dumpster`,
  `noodle_stall`, `neon_sign` (CJK-safe), `tube_canopy`, `kiosk`,
  `cafe_set`, `corner_module`, cable anchors.
- **Cover/props with collision footprints:** `pillar_cover` (heavy
  circular; radius = `config.PILLAR_RADIUS`), `vehicle` (large
  rectangular, ~130x30 parked), `jersey_barrier` (medium), `cone`
  (low), `crate_stack`, `coolant_barrel` (destructible flavor).
  The frozen demo room keeps its existing hitboxes, so band-anchored
  furniture is decorative; generated rooms place these with real
  obstacles.
- **Edge clutter (procedural):** `game/systems/props.py` seeds a
  perimeter ring plus corner piles of crates, barrels, boxes, pallets,
  drums, tires, and jerrycans (10 kinds × S/M/L). `generate_props()`
  reads only the `RoomSpec`, so a generated room gets a different edge
  layout from the same kit; every kind documents a collision footprint
  so a generated room can promote props to real obstacles. In this
  frozen room they are decorative and hug the edges so the combat
  centre stays clear.

## Exit gate

Locked: pulsing crimson laser-grid barrier (`#FF3636`) with a soft
radial light pool across the crosswalk. Open (room cleared): the grid
switches off — warm light beyond, green energy slab during the slide,
green trim when fully open. The slide animation and trigger rules are
the original §7.4 door logic.

## Rules that keep frames honest

- Static art bakes once per room load onto an offscreen surface; the
  per-frame budget is one blit plus a few dozen primitives (spec §6).
- Decoration draws from the Scene's private `Random(seed)` — never the
  game RNG — so determinism and frame reproducibility are untouched.
- Atmosphere is pure functions of elapsed time: no RNG, no per-frame
  surface allocation (pre-rendered puff/vignette/glow surfaces only).
- Figure-ground: walkable asphalt stays in `#13181E`–`#1D242C`;
  entities, projectiles, optics, and neon pop against it.
- Theme font caches reset on every `Game` init (`theme.reset_cache()`);
  pygame font objects go stale across quit/init cycles. Kana renders
  through `pygame.font.match_font("yu gothic")`, never `SysFont(None)`.

## Verify

```bash
.venv/Scripts/python -m pytest tests/ -q                 # 84 headless tests
.venv/Scripts/python tools/visual_pass.py --out <dir>    # 7 §11 frames
.venv/Scripts/python tools/bot.py                        # autopilot gate
```

Frames are the review surface: capture, inspect, fix per unit. Pass
native Windows paths to `--out` (git-bash `/tmp/...` args land in
`C:\tmp` for native Python).