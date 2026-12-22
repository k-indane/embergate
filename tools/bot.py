"""Autopilot playthrough tool (§11).

The bot is the baseline skill floor for "challenging for a seasoned
gamer": aim at the nearest enemy, fire the Repeater when it is in
range, dodge away when any enemy passes 50 % of its windup within
150 px, then collect the runes and walk through the open door.

Run directly for the stats JSON:

    .venv/Scripts/python tools/bot.py

or import run_bot() from a test (tests/test_bot.py).
"""

import json
import os
import sys

if __package__ is None:  # run directly: put the project root on sys.path
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from game import config
from game.core import Game, State
from game.entities import enemies as en
from game.entities.pickups import Rune
from game.mathx import vdist, vsub, vunit


def _unit_toward(src, dst):
    d = vsub(dst, src)
    return vunit(d) if vdist(src, dst) > 1.0 else (0.0, 0.0)


def _drive(g):
    """Set one tick of bot input on the game's InputState."""
    p = g.player
    inp = g.input
    inp.light = False
    inp.dodge = False
    inp.move = (0.0, 0.0)
    if not p.alive:
        return
    w = g.waves

    # Cache phase: walk over a rune (instant pick, §7.3).
    if w.cache_active and not w.door_opened:
        runes = [pk for pk in g.pickups
                 if isinstance(pk, Rune) and not pk.picked]
        if runes:
            target = min(runes, key=lambda r: vdist(r.pos, p.pos))
            inp.move = _unit_toward(p.pos, target.pos)
        return

    # Door phase: walk through the opening (§7.4 trigger band).
    if w.door_opened:
        inp.move = _unit_toward(p.pos, (config.DOOR_TRIGGER_X + 10.0,
                                        (config.DOOR_Y0 + config.DOOR_Y1) / 2))
        return

    # Combat phase.
    foes = [e for e in g.enemies if e.alive]
    if not foes:
        return
    nearest = min(foes, key=lambda e: vdist(e.pos, p.pos))
    inp.mouse = nearest.pos
    if vdist(nearest.pos, p.pos) <= 550.0:
        inp.light = True
    # Dodge late windups inside 150 px, away from the threat (§11 rule).
    for e in foes:
        if (e.state == en.WINDUP and e.windup_total > 0.0
                and e.state_t / e.windup_total > 0.5
                and vdist(e.pos, p.pos) < 150.0):
            inp.move = _unit_toward(e.pos, p.pos)
            inp.dodge = True
            break


def run_bot(seed=config.SEED, max_seconds=400.0):
    """Play a full run headless; return the stats dict as JSON-ready data."""
    g = Game(headless=True, seed=seed, auto_waves=True)
    max_ticks = int(max_seconds * config.FPS)
    while g.state is not State.END and g.ticks < max_ticks:
        _drive(g)
        g.step()
    st = g.stats
    return {
        "state": g.state.value,
        "victory": g.waves.victory,
        "time": round(st["time"], 2),
        "kills": st["kills"],
        "kills_by_weapon": dict(st["kills_by_weapon"]),
        "coins": st["coins"],
        "perfect_dodges": st["perfect_dodges"],
        "hits_taken": st["hits_taken"],
        "dodges": st["dodges"],
        "ricochets": st["ricochets"],
        "weapons_used": sorted(st["weapons_used"]),
        "player_hp": round(g.player.hp, 1),
        "ticks": g.ticks,
    }


if __name__ == "__main__":
    print(json.dumps(run_bot(), indent=2))