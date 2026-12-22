# EMBERGATE — Trial Room

A top-down 2D action roguelite demo inspired by Ember Knights. One
rain-slicked Night City street block (SEC-04), three waves, three
weapons, one door out. Python + pygame-ce with procedural art and
runtime-synthesized audio only — the repo is self-contained. The street
theme kit (modular floor/perimeter/prop modules, baked-room rendering)
is documented in [docs/THEME_NIGHT_CITY.md](docs/THEME_NIGHT_CITY.md).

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
(default 7; restarts are deterministic).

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
| Enter | Start the run (menu) |
| Esc | Pause (resume) · quit at the menu and end screen |
| R | Restart (end screen, pause) |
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

## The run

The demo boots to a weapon-select screen — pick Repeater, Ember Blade, or
Arcane Focus and the run starts with it equipped; all three stay
switchable in-run.

Wave 1 teaches lunge dodging → wave 2 teaches charge reading → wave 3 is
swarm control. Clear it, choose one of three runes (Edge / Haste /
Timing) from the Ember Cache, walk through the opened door, and get
graded — S demands ≤ 210 s and ≤ 2 hits taken.

## Verify

```bash
.venv/Scripts/python -m pytest tests/ -q              # headless test suite
.venv/Scripts/python tools/bot.py                     # autopilot → stats JSON
.venv/Scripts/python tools/visual_pass.py --out DIR   # 7 §11 frames → PNGs
```

Contract: [REQUIREMENTS.md](REQUIREMENTS.md). Full spec:
[docs/GAME_DESIGN.md](docs/GAME_DESIGN.md) (arena-run provenance in
`docs/arena/`).