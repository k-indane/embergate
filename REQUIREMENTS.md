# Second Game — Operator Requirements

Date: 2026-12-21. Source: operator kickoff message, structured. This file is the contract.
Design candidates and builders must satisfy every numbered requirement.

## Product

A polished top-down 2D action roguelite demo inspired by Ember Knights. One playable
demo room. Windows 11. Python + pygame-ce (matches the operator's first game,
neon-snake). Procedural art so the repo is self-contained (no external asset files).

## Hard requirements

1. Perspective: top-down 2D action. Twin-stick style controls. Move with WASD,
   aim with the mouse.
2. At least 3 unique weapons, each with a distinct identity:
   - A ranged weapon. The player aims with the mouse and clicks to attack.
   - A melee weapon. At least one attack moves the character a bit forward. It has
     combos.
   - A spell/mage weapon with its own unique set of attacks and abilities.
3. Every weapon has:
   - a 3-hit fast-attack combo, and
   - a heavy attack that is slower, hits harder, and has a different effect
     (AoE, status effect, mobility, etc.).
   Attacks must not be "hit everything in one block". Each hit and each heavy must
   feel distinct in timing, shape, or effect.
4. Good movement mechanics: acceleration, responsiveness, game feel.
5. Dodge on Shift. During the dodge animation the player is invulnerable (i-frames).
   Dodging through attacks is core skill expression and must interact with enemy AI.
6. At least 2 enemy types with unique attacks:
   - one with a ranged attack,
   - one with a melee attack.
   Enemy AI must move around, try to attack the player, and avoid or dodge the
   player's attacks and reposition. Encounters should read as duels, not as
   farming statues.
7. Demo structure: start in a room, fight through waves, clear the room, the room
   drops money/loot, a door opens, the player walks through the door, the demo ends
   with an end screen.
8. Difficulty: challenging for a seasoned gamer. Fair but demanding.
9. Fun is a priority: unique mechanics that make it challenging and fun. Real effort
   on game feel: hitstop, screen shake, telegraphs, particles, audio cues.

## Process requirements

10. Game mechanics design is planned first via an arena run (parallel design
    candidates plus a judge). The synthesized design doc lives in the repo.
11. Git: repo initialized in this folder. Commits at validated milestones, not too
    many (roughly 5-7 total). Each commit lands on a green state (smoke tests pass).
12. Done means: polished, playable demo, all workflow steps complete, verified by
    actually running the game (headless smoke test, scripted playthrough, visual
    pass), not by "it compiles".

## Out of scope for the demo (design should leave the door open, not build)

Multiple rooms/biomes, meta-progression, save system, multiplayer, story.
The demo is one room, done excellently.

## Addendum (2026-12-21)

The operator asked for a pre-launch weapon-select menu. At least two
non-default weapons must be selectable, including one melee and one mage
weapon. The menu sets the starting weapon; in-run switching (1/2/3, wheel)
is unchanged. Implemented with all three weapons on the card screen.

## Full-game addendum (2026-12-21)

The operator then asked to expand the demo into the full game. This
supersedes the "one room" scope above (and the out-of-scope note about
multiple rooms). New contract:

1. Procedurally generated rooms on every run: a connected map of rooms
   (default 6, slider 4-8) linking through doors on any wall —
   top/left/right/bottom, not just left-to-right. Some rooms have
   2-4 doors. Level design in the spirit of Cult of the Lamb's room
   graphs: a walked tree with side branches, not a straight corridor.
2. Every element of every room is procedurally generated: size, theme,
   obstacles, floor dressing, spawn points, enemy count and placement.
   Each run feels different; same seed + same settings reproduces a run
   exactly (determinism preserved).
3. Gradual difficulty: enemy count grows per room, composition shifts
   with depth, elites appear from room 2, and a status ramp scales
   enemy HP/damage with room index.
4. The final room is a skill check: the Warden boss (enrage phase at
   50% HP) plus adds. Clearing it and walking out ends the run.
5. Pre-run settings: a slider panel on the weapon-select screen for
   every major tunable — room generation, enemy counts, difficulty
   progression, weapon damage, enemy damage, player stats. Values
   persist across restarts within the session; R resets to defaults.
6. The demo's proven core is unchanged: controls, weapons, dodge/
   riposte/ricochet, enemy archetypes, game feel, determinism,
   procedural art, synthesized audio.

Build contract and milestones: [docs/PLAN_FULL_GAME.md](docs/PLAN_FULL_GAME.md).
Design: [docs/FULL_GAME_DESIGN.md](docs/FULL_GAME_DESIGN.md).

## Roster addendum (2026-12-21)

The operator then asked for at least 10 distinct enemies — more than
the three demo archetypes, with the boss allowed to be a larger
variant of them. New contract:

7. At least 10 distinct enemy kinds fitting the game's theme, each
   with unique abilities and attacks — a mix of ranged, casting, and
   melee — with a cohesive, stylized feel as enemy types.
8. Every kind has quick synthesized voice trills and occasional small
   taunt captions above its head ("i am going to get you", insults,
   personality lines) — unique dialogue per flavor of enemy.
9. The demo's proven core stays unchanged (addendum item 6 above):
   room-1 composition, the three demo archetypes, dodge economy,
   determinism.

Implemented as a 10-kind plan roster + the Warden boss + Splitter
offspring, with a per-kind taunt pool, voice cue, and depth-staggered
composition curve. Design: [docs/FULL_GAME_DESIGN.md](docs/FULL_GAME_DESIGN.md) §9.

## 20-room addendum (2026-12-21)

The operator then asked to lengthen the run and give it a proper
ending: ~20 rooms, supply shops, and a room-20 boss fight that is
harder than anything before it. New contract (supersedes the
full-game addendum's room-count and final-room items where they
conflict):

10. Runs are ~20 rooms by default (slider 4-24). Every room carries
    a display number and a kind: supply posts at rooms 7 / 14 / 19,
    a gatekeeper boss at the midpoint, and the final boss in the
    last room. Slots scale with shorter runs so a 4-room run still
    reads as a run.
11. Supply posts are safe rooms: no waves, no cache — the doors open
    moments after entry and a merchant (FENCE-9) trades run coins for
    run-scaled upgrades. Stock is deterministic per post (seeded off
    the run seed + room index, never the game RNG).
12. The final room is an ultra-hard unique boss — **the Emberwright**
    — harder than any boss before: a designed character with detailed
    chassis art, an extensive spoken intro cutscene with dialogue
    against the player character, seven unique moves across three
    acts, and far more HP than the Warden for a deliberately long
    fight. Walking in plays the cutscene; the boss spawns when it
    ends.
13. The proven core stays unchanged (full-game addendum item 6):
    controls, weapons, dodge/riposte/ricochet, enemy archetypes,
    game feel, determinism, procedural art, synthesized audio.

Implemented as: numbered room kinds in `game/dungeon.py`, supply
posts in `game/systems/shop.py`, the Emberwright (3 acts, 7 moves,
taunt/act-break dialogue) in `game/entities/enemies.py`, and the
intro cutscene in `game/systems/cutscene.py`. Design:
[docs/FULL_GAME_DESIGN.md](docs/FULL_GAME_DESIGN.md) §10.