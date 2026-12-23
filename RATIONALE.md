# Rationale — Embergate "Ember & Flame" addendum (2026-12-22 operator request).

Five features on top of HEAD 9330b83, built on the registry +
event-dispatch design path. Decisions D1-D8 from SHARED_BRIEF.md are
binding; the operator's 2026-12-22 D5 correction (0:50 offset for
V.mp3 only; run tracks loop from 0:00) is implemented as written.

Design path: registry + event dispatch
--------------------------------------
- game/systems/events.py — one small typed EventBus on Game. Six
  named events fire at hook points that already existed: dash start
  (Player.try_dodge), dodge end (natural end AND the press_attack
  cancel — both set the cooldown), hit landed (combat.hit_enemy, the
  single damage funnel), perfect dodge (combat.damage_player's
  i-frame branch), room start (Game._load_room, every kind), and
  flame crafted (the shop craft path). No hook logic was duplicated;
  each site fires and moves on.
- game/systems/flames.py — the catalog: one frozen-dataclass row per
  flame (id, rune_key, name, desc, listened events, handler function,
  passive charge bonus). Behavior is data plus small handlers
  referenced by the table; nothing re-checks ownership with if-chains
  because subscription IS ownership (attach on craft, unsubscribe
  owner on run reset). 10 flames, 3+ per rune type per D6.
- game/systems/music.py — explicit SILENT/RUN/BOSS state machine with
  a named TRANSITIONS table, driven from start_run, _load_room
  (kind == "boss"), and run end. Manual loop per D5 (corrected).
- The rune prompt progression and the 9-slot HUD tracker are pure
  functions of game.runes (ui.progression_segments /
  ui.rune_slot_states), drawn from lazy-cached surfaces.
- The shop FLAMES section derives its three offers from the catalog +
  owned set + the post's private _rng (one per rune type preferred).

Why this shape won
------------------
Rejected alternative A — per-feature conditionals at the hook sites
(e.g. `if "fleetfoot" in owned:` inside try_dodge, burn checks inside
hit_enemy): every future flame would touch combat.py, player.py and
core.py again, and the owned-set checks would scatter exactly the way
the brief forbids. The registry deletes those branches: hook sites
fire events unconditionally; only subscribed flames run.
Rejected alternative B — a full reactive framework (signals with
priorities, weak refs, async dispatch): the seam has six events, ten
subscribers, and one owner group; a dict of lists is boring and the
shape is clear, so it stays boring.
Rejected alternative C — music as loose flags (a `_music_playing`
bool + volume ducking): the brief demands an explicit state machine
with named transitions and per-track loop offsets; a TRANSITIONS
table plus one armed (track, offset) pair is the smallest thing that
expresses D4/D5, including the "never restart after an explicit
stop" guard.

Interpretation flags (undoable choices, recorded per worker rules)
-------------------------------------------------------------------
1. D5 correction honored over the pre-correction reading: RUN tracks
   start/loop at 0:00; only V.mp3 uses 0:50 (start and loop
   restart). Verified against the updated brief text.
2. `assests/` stays untracked (17 MB of copyrighted mp3s; the brief
   notes the folder is untracked). Music degrades to silence when the
   folder or a file is missing; headless Games never touch the mixer.
3. Crafted flames are excluded from future offers (D2) AND show a
   "CRAFTED" stamp in the slot they were forged in during that post
   visit — that is the operator's "shop UI shows the already-purchased
   item". A compact FORGED n/10 readout covers the run-wide view.
4. The six-row coin catalog is untouched (test_shop's layout locks
   it); the FLAMES section is additive below it, panel 470 -> 600 px.
   Keys 1-6 still buy; 7-9 forge; rows stay the hit-test source of
   truth via row_rects()/flame_row_rects().
5. dodge_end fires on the cancel path too (press_attack), not just
   the natural end — both are dodge ends that start the cooldown, and
   flames like FEATHER STEP should see both.
6. HIT_LANDED fires only from hit_enemy (direct hits), not from
   tick_damage (burn/zone DoT) — otherwise EMBER BRAND would re-trigger
   on its own burn ticks.
7. Music volume is a fixed 0.45 constant; the pause slider remains
   the SFX master (audio.set_volume) per its documented contract.
8. VELOCITY/CLOCKWORK ride existing cues (dodge / perfect_dodge play
   at the same instant); every other flame gets its own cue
   (flame_proc / flame_boom / flame_craft added to audio.py).

Known gaps / risks
------------------
- pygame.mixer.music has no loop-offset API, so looping is poll-based
  (tick() in the run loop, once per frame). A track ending during
  PAUSE restarts on resume — acceptable, documented in music.py.
- The 0:50 offset assumes V.mp3 is at least ~50 s long; a shorter
  file degrades to silence on load/play failure (never a crash).
- Flame offers are drawn from the post's private _rng AFTER the
  stock/enter-line draws, so the existing economy RNG sequence is
  byte-identical to baseline (test_shop locks it).
- Fleetfoot's second charge makes double-dashing possible; the orb
  shows charge pips only while the flame is owned, so the base HUD is
  pixel-identical to baseline.

Gate evidence (tails)
---------------------
All gates run from the worktree cwd with the repo venv interpreter
(`C:/Users/custu/Documents/Second Game/.venv/Scripts/python.exe`):

- pytest: `330 passed in 12.83s` — the 257-test baseline at 9330b83
  (re-verified green before the change: `257 passed in 11.87s`) plus
  73 new tests: test_events (13), test_flames (19), test_shop_flames
  (15), test_hud_runer (8), test_taunts (5), test_music (13).
- visual_pass: `tools/visual_pass.py --out screenshots` → exit 0, all
  18 PNGs saved. One tool fix along the way: scene_roster_parade set
  `taunt_left = TAUNT_TIME`, which is the caption's spawn instant —
  the fade-in starts at alpha 0, so the scene's own stated intent
  ("the caption system reads in the frame") never actually rendered.
  Changed to `TAUNT_TIME / 2.0` (mid-caption, full fade). Frame check
  confirms the boxless outlined captions + chevron markers.
- bot: `tools/bot.py` → exit 0 (demo trial, 2926 ticks, victory).
- bot full: `tools/bot.py --full --easy` → exit 0 (15043 ticks,
  rooms_cleared 20/20, victory; the shop economy fires under real
  play).

Frame checks (vision pass over the saved PNGs):
- 16_trade_panel: FLAMES header + FORGED 0/10 + three forge rows
  (7/8/9) with rune-colored "3× <KEY>" costs and 0/3 stack reads;
  footer hint "1-6 buy · 7-9 forge · click rows · E / Esc close";
  no overlap, everything inside the panel.
- 05_cache_runes: hover label carries the "Level 1 -> 2 -> 3"
  progression (at level 0 the "1" is the highlighted hot number);
  bottom-left shows the 9-slot tracker (3+3+3, edge/haste/timing
  rims) above the HP tray.
- 14_roster_parade: two captions render as floating outlined text
  with chevrons — no plate, no background rect.

## Integration notes (2026-12-22, post-arena)

The operator's five asks ran through the arena: three parallel
candidates on three design paths, a cross-judge that re-ran every
gate in each worktree, then a base pick and grafts.

- **Base: this candidate** (registry + event dispatch). It won the
  c1-vs-c2 tiebreak on §10.6 surface-caching discipline, the
  73-test behaviour net, and the music state machine with test
  seams; the judge re-ran all four gates green here. Merged into
  main as a fast-forward of arena/ember-c1.
- **Grafts onto the base** (each its own commit on main):
  - c2 — held boss/phase taunt lines show at once through the
    overshoot (adapted to `elapsed < 0` so the fire instant still
    fades in).
  - c2 — always-visible 'KEY Level 1 -> 2 -> 3' chips under the
    ember prompt, re-baked through the per-level cache here.
  - c2 — 250 ms start-window guard on the music loop.
  - c3 — `reset_taunt_cache()` wired into Game init.
  - c3 — leader line + dot speaker marker (replaces the baked
    chevron; the tie tracks the actual enemy).
  - c3 — sticky per-post FLAMES offers on run state (a crafted
    flame keeps its slot showing FORGED; other posts never offer
    an owned flame).
- **Rejected:** c2's per-frame font.render caption/chip path, c2's
  polling music as the base architecture, c3's AbilityKit/RunModel
  aggregate wholesale, c3's dead AbilityKit.reset path.
- **Frame-review fixes** (vision passes over the saved PNGs):
  hover labels flip below top-ring runes (chip-row collision);
  caption marker brightened and lengthened; eight-offset caption
  outline; opaque chip backing plate (a saw blade behind the row
  washed out the TIMING numbers at lower opacity).
- **Verification on main:** pytest 338 green; visual_pass 18 PNGs;
  bot + bot --full --easy exit 0 (victory, 20/20 rooms); live-run
  music probe: run track from 0:00, V.mp3 at 0:50 on boss-room
  entry, 600-tick loop clean; frames 05/14/16 vision-confirmed.