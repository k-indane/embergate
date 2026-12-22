# EMBERGATE — Full Game

A top-down 2D action roguelite inspired by Ember Knights. Clear a
procedurally generated dungeon — a map of up to 24 connected rooms
(default 20) with doors on any wall — through gradual difficulty, a
10-enemy bestiary with elite variants, supply posts at rooms 7 / 14 /
19, a mid-run Warden gatekeeper, and the Emberwright: the smith who
forged every gate, waiting behind the last one.
Python + pygame-ce with procedural art and runtime-synthesized audio
only — the repo is self-contained. The street theme kit (modular
floor/perimeter/prop modules, baked-room rendering) is documented in
[docs/THEME_NIGHT_CITY.md](docs/THEME_NIGHT_CITY.md); the full-game
design is in [docs/FULL_GAME_DESIGN.md](docs/FULL_GAME_DESIGN.md).

The core verb is the **dodge**: every enemy attack is long, committed,
and telegraphed. Dodge *through* one and you get i-frames, slow-mo, a
+30% riposte buff, and a punish window on the attacker. Dash *into* a
Hexcaller's Soul Orb and it parries back at its caster — the ricochet
angle follows your dash direction.

## Run

Python 3.10+ (developed on 3.14.9, pygame-ce 2.5.8):

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python run_game.py
```

Windows 11. The `EMBERGATE_SEED` env var overrides the run seed
(default 7). Every restart advances the run number (seed + n), so
consecutive runs generate different dungeons while the first run
reproduces the seed exactly.

## Controls

| Input | Action |
|---|---|
| WASD | Move |
| Mouse | Aim |
| LMB | Light attack — 3-hit combo per weapon; hold to keep firing |
| RMB | Heavy attack — unique per weapon, own cooldown |
| Shift | Dodge (i-frames for the full 0.18 s dash) |
| Space | Weapon ability (menu: start) |
| 1 / 2 / 3, wheel | Switch weapon (menu: 1-3 select) |
| Tab | Menu: toggle weapon cards / settings sliders |
| Up / Down | Menu: pick a slider row |
| Left / Right | Menu: adjust the picked slider |
| Enter | Start the run (menu) |
| Esc | Pause (resume) · quit at the menu and end screen |
| R | Restart (end screen, pause) · reset sliders to defaults (menu) |
| Q | Quit (pause) |
| M | Toggle ambient drone |

## The kit

| Weapon | Role | Heavy | Ability |
|---|---|---|---|
| **Repeater** | ranged poke/punish | Scattershot — 7-pellet 30° burst, Sunder on hit (+25% damage taken) | Fan of Shots — 5-bolt spread |
| **Ember Blade** | melee spacing/burst; every hit lunges forward | Spin Cleave — 360° AoE + stagger | Dash Slash — offensive dash, no i-frames |
| **Arcane Focus** | mage zone control | Comet — big AoE + lingering burn zone | Blink — teleport |

Intended synergy: Sunder a cluster with the Repeater heavy, then detonate
it with the Comet (×1.25).

## The bestiary

Ten distinct street-tech enemies share the asphalt — each with its own
telegraphs, personality taunts that pop up over its head, and a
synthesized voice trill. Two bosses stand between you and the exit:
the Warden (an oversized Iron Acolyte) guards the midpoint, and the
Emberwright holds the last gate.

| Enemy | Role | Signature |
|---|---|---|
| **Stalker** | fast melee | orbit footsies, committed lunge |
| **Hexcaller** | ranged caster | parryable Soul Orb |
| **Iron Acolyte** | heavy melee | overhead slam, wall-stopping charge |
| **Cinder** | suicide racer | fuse windup → blast + lingering scorch pool |
| **Bulwark** | tank | frontal shield (stagger breaks it), space-clearing shove |
| **Siphon** | drainer | beam that heals itself from your HP |
| **Splitter** | swarm | divides into Shardlings when it dies |
| **Hookline** | grappler | chain reel-in, then a 360° bash |
| **Deadbolt** | sniper | laser-sight windup, fast parryable shot |
| **Nexus** | summoner | chants Stalkers out of portals |
| **Warden** | gatekeeper | the oversized Acolyte; half strength mid-run; enrages at half health |
| **Emberwright** | final boss | the smith of the last gate; 3 acts, 7 moves, a spoken intro |

New kinds join the mix as the run deepens (rooms 2-5); room 1 stays the
proven duel. Elites roll on any kind from room 2.

## The run

The menu boots to a weapon-select screen — pick Repeater, Ember Blade,
or Arcane Focus — and TAB opens the **settings panel**: sliders for
room count, generation density, enemy counts and growth, elite chance,
boss power, difficulty ramp, HP/damage multipliers and player stats.
Tune the run before you start; values persist across restarts, R
resets them.

Each run generates a dungeon: a walked room graph (default 20 rooms,
slider 4-24) with doors on any wall — some rooms have 2-4. Every room
carries its number and kind: **supply posts** at rooms 7 / 14 / 19
(safe rooms — FENCE-9 trades your coins for tonics, plating,
whetstones and rune shards), a **gatekeeper** Warden at the midpoint,
and the final boss at the end. Every room is generated fresh: size,
theme (street / night market / transit / foundry), obstacles, floor
dressing, spawn points, and its enemy plan (count grows per room,
composition shifts with depth, elites appear from room 2). Clear a
room's waves, choose one of three runes from the Ember Cache (runes
stack, up to level 3), and walk through any open door to the next
room.

The final room is the skill check: walking in seals the doors, an
intro cutscene plays, and **the Emberwright** — the smith who forged
every gate in the run — rises from the anvil. Three acts, seven
moves, and far more health than any boss before: a deliberately long
fight for the run's last gate. Beat him, walk out, and get graded
(S demands ≤ 45 s per room and ≤ 2 hits taken).

## Verify

```bash
.venv/Scripts/python -m pytest tests/ -q              # headless test suite
.venv/Scripts/python tools/bot.py                     # autopilot → stats JSON
.venv/Scripts/python tools/bot.py --full --easy       # whole-dungeon victory gate
.venv/Scripts/python tools/visual_pass.py --out DIR   # 18 frames → PNGs
```

Contract: [REQUIREMENTS.md](REQUIREMENTS.md) (full-game addendum).
Build history: [docs/PLAN_FULL_GAME.md](docs/PLAN_FULL_GAME.md).
Design: [docs/FULL_GAME_DESIGN.md](docs/FULL_GAME_DESIGN.md) and
[docs/GAME_DESIGN.md](docs/GAME_DESIGN.md) (arena-run provenance in
`docs/arena/`).