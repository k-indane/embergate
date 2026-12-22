"""Autopilot playthrough tool (§11 + full-game plan §7).

Two profiles:
- default (demo gate): the frozen trial room — three waves, the rune
  cache, walk through the door. The baseline skill floor.
- profile="full": a whole dungeon run via Game.start_run() — clear
  every room, take the cache in each, walk through the open door to
  the next room, and beat the Warden in the final room. `easy=True`
  applies the easy-settings profile (plan §7: proves the whole loop
  end to end).

Run directly for the stats JSON:

    .venv/Scripts/python tools/bot.py
    .venv/Scripts/python tools/bot.py --full --easy

or import run_bot() from a test (tests/test_bot.py).
"""

import json
import os
import sys

if __package__ is None:  # run directly: put the project root on sys.path
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from game import config, settings as settings_mod
from game.core import Game, State
from game.entities import enemies as en
from game.entities.pickups import Rune
from game.mathx import vadd, vdist, vsub, vunit, vscale
from game.systems import shop as shop_mod


def _unit_toward(src, dst):
    d = vsub(dst, src)
    return vunit(d) if vdist(src, dst) > 1.0 else (0.0, 0.0)


def _open_door_target(g, state=None):
    """Approach point of the door to walk through.

    Dungeon runs: prefer the nearest open door leading to an UNVISITED
    room (the demo-free progression rule — walking back through the
    entry door restarts that room's waves, so the bot must not pick it
    by proximity alone). Fallback: any open door. Demo path: the
    frozen right-wall gate.
    """
    p = g.player
    l, t, r, b = g.arena.play
    if g.dungeon is None:
        # Demo room: single right-wall door at the config trigger band.
        return (config.DOOR_TRIGGER_X + 10.0,
                (config.DOOR_Y0 + config.DOOR_Y1) / 2.0)
    visited = state.setdefault("visited", set()) if state else set()
    visited.add(g.room_index)
    node = g.dungeon.node(g.room_index)
    best, best_key = None, None
    for d in g.arena.doors:
        if not d.open:
            continue
        if d.side == "right":
            pt = (r + 26.0, d.center)
        elif d.side == "left":
            pt = (l - 26.0, d.center)
        elif d.side == "top":
            pt = (d.center, t - 26.0)
        else:
            pt = (d.center, b + 26.0)
        nb = node.neighbors.get(d.side)
        unvisited = 0 if (nb is not None and nb not in visited) else 1
        key = (unvisited, vdist(pt, p.pos))
        if best_key is None or key < best_key:
            best_key, best = key, pt
    return best


def _walk_to(g, state, target, inp):
    """Move the player toward `target` with a progress-based stuck breaker.

    Two failure modes on generated rooms: the player pinned against a
    cover block (position never changes), and the player sliding along
    a cover face while steering at a target on the far side (position
    changes, distance-to-target never drops — oscillation). Track both:
    if the target distance stops dropping for 1 s, or the position stops
    changing for 0.5 s, commit to a ~0.6 s perpendicular detour burst
    (alternating side each retry) that clears the cover's edge, then
    resume. Shared by the cache and door phases (2026-12-21).
    """
    p = g.player
    if target is None:
        return
    if state is None:
        inp.move = _unit_toward(p.pos, target)
        return
    dist = vdist(p.pos, target)
    last_dist = state.get("walk_last_dist")
    if last_dist is not None and dist > last_dist - 1.0:
        state["walk_stall"] = state.get("walk_stall", 0) + 1
    else:
        state["walk_stall"] = 0
        state["walk_sidestep"] = 0
    state["walk_last_dist"] = dist
    last = state.get("walk_last_pos")
    if last is not None and vdist(p.pos, last) < 0.5:
        state["walk_stuck"] = state.get("walk_stuck", 0) + 1
    else:
        state["walk_stuck"] = 0
    state["walk_last_pos"] = p.pos

    d = vsub(target, p.pos)
    u = vunit(d) if dist > 1.0 else (1.0, 0.0)
    perp = (-u[1], u[0])
    # committed detour burst: slide along/around the blocker
    if state.get("walk_sidestep", 0) > 0:
        state["walk_sidestep"] -= 1
        inp.move = vscale(perp, state.get("walk_side", 1.0))
        return
    if state.get("walk_stall", 0) > 60 or state.get("walk_stuck", 0) > 30:
        state["walk_side"] = -state.get("walk_side", 1.0)
        state["walk_sidestep"] = 36          # ~0.6 s at 60 Hz
        state["walk_stall"] = 0
        state["walk_stuck"] = 0
        inp.move = vscale(perp, state.get("walk_side", 1.0))
        return
    inp.move = _unit_toward(p.pos, target)


def _drive(g, state=None):
    """Set one tick of bot input on the game's InputState. `state` is
    an optional per-run dict for the door-phase unstick heuristic."""
    p = g.player
    inp = g.input
    inp.light = False
    inp.dodge = False
    inp.move = (0.0, 0.0)
    if not p.alive:
        return
    # Room-transition fade: wait it out, input idle.
    if g.transition_phase is not None:
        return
    w = g.waves

    # Supply post (shop room): FENCE-9 trades. The bot stocks up — the
    # first tonic it can afford anywhere in the run (even at full HP,
    # proving the coin economy under real play; the gate JSON reports
    # purchases) — and buys again whenever it is hurt. Then it moves
    # on; the post never gates progression (doors open on entry).
    if g.shop is not None and state is not None:
        tonic = g.shop.items[0]
        hurt = p.hp < 0.55 * p.max_hp
        key = ("shop_buy", g.room_index)
        wants = (not state.get("shop_bought_ever")) or hurt
        if not state.get(key, False) and wants \
                and g.stats["coins"] >= tonic.cost:
            if vdist(p.pos, g.shop.merchant_pos) \
                    <= config.SHOP_INTERACT_RANGE - 10.0:
                if shop_mod.buy(g, 0) == "bought":
                    state["shop_bought_ever"] = True
                state[key] = True
                return
            _walk_to(g, state, g.shop.merchant_pos, inp)
            return

    # Cache phase: walk over a rune (instant pick, §7.3).
    if w.cache_active and not w.door_opened:
        runes = [pk for pk in g.pickups
                 if isinstance(pk, Rune) and not pk.picked]
        if runes:
            target = min(runes, key=lambda r: vdist(r.pos, p.pos))
            _walk_to(g, state, target.pos, inp)
        return

    # Door phase: walk through the opening (§7.4 trigger band).
    if w.door_opened:
        target = _open_door_target(g, state)
        _walk_to(g, state, target, inp)
        return

    # Combat phase.
    foes = [e for e in g.enemies if e.alive]
    if not foes:
        return
    nearest = min(foes, key=lambda e: vdist(e.pos, p.pos))
    inp.mouse = nearest.pos
    if vdist(nearest.pos, p.pos) <= 550.0:
        inp.light = True
    # Generated rooms can leave ranged enemies kiting beyond fire
    # range; close the distance so the room cannot deadlock (the demo
    # room's enemies come to the player — keep that path unchanged).
    if g.dungeon is not None and vdist(nearest.pos, p.pos) > 420.0:
        inp.move = _unit_toward(p.pos, nearest.pos)
    # Cover-deadlock breaker (bot robustness, 2026-12-21): standing and
    # shooting into a cover block never opens the angle — a 20-room run
    # surfaced rooms where the nearest foe parks behind cover and the
    # bot makes zero damage progress forever. If the nearest foe's HP
    # has not dropped for 2 s, flank: a diagonal approach slides along
    # the cover (side flips every 0.5 s so walls cannot pin it) until
    # the line opens. The windup-dodge rule below still overrides.
    if state is not None:
        hp_key = ("foe_hp", nearest.eid)
        prev = state.get(hp_key)
        if prev is not None and nearest.hp >= prev - 1e-6:
            state["flat"] = state.get("flat", 0) + 1
        else:
            state["flat"] = 0
            state["flank_t"] = 0
        state[hp_key] = nearest.hp
        if state.get("flat", 0) >= 120 and state.get("flank_t", 0) < 90:
            state["flank_t"] = state.get("flank_t", 0) + 1
            d = vsub(nearest.pos, p.pos)
            u = vunit(d) if vdist(p.pos, nearest.pos) > 1.0 else (1.0, 0.0)
            perp = (-u[1], u[0])
            if state["flank_t"] % 30 == 1:
                state["flank_side"] = -state.get("flank_side", 1.0)
            side = state.get("flank_side", 1.0)
            inp.move = vunit(vadd(u, vscale(perp, 0.8 * side)))
        elif state.get("flank_t", 0) >= 90:
            state["flank_t"] = 0  # flank expired: re-arm the flat timer
    # Dodge late windups inside 150 px, away from the threat (§11 rule).
    for e in foes:
        if (e.state == en.WINDUP and e.windup_total > 0.0
                and e.state_t / e.windup_total > 0.5
                and vdist(e.pos, p.pos) < 150.0):
            inp.move = _unit_toward(e.pos, p.pos)
            inp.dodge = True
            break


def easy_settings():
    """The easy-settings profile (plan §7): fewer, softer enemies and a
    tamer boss — enough to prove the full loop without skill-floor play.
    Retuned for the 20-room long run (2026-12-21 addendum): the old
    margins were calibrated on 4-8 room runs, where chip damage over a
    whole dungeon was a fraction of what 20 rooms impose."""
    s = settings_mod.defaults()
    s.enemies_room1 = 3
    s.enemies_per_room = 0.25
    s.elite_chance = 0.0
    s.difficulty_ramp = 0.12
    s.enemy_hp_mult = 0.7
    s.enemy_dmg_mult = 0.5
    s.player_hp = 150
    s.boss_power = 0.7
    return s


def run_bot(seed=config.SEED, max_seconds=400.0, profile=None,
            easy=False):
    """Play headless; return the stats dict as JSON-ready data.

    profile=None keeps the demo gate (frozen trial room).
    profile="full" runs a whole dungeon from start_run().
    """
    g = Game(headless=True, seed=seed, auto_waves=True)
    if profile == "full":
        g.start_run(settings=easy_settings() if easy else None)
        max_seconds = max(max_seconds, 900.0)
    max_ticks = int(max_seconds * config.FPS)
    state = {"stuck": 0, "last_pos": None}
    while g.state is not State.END and g.ticks < max_ticks:
        _drive(g, state)
        g.step()
    st = g.stats
    result = {
        "state": g.state.value,
        "victory": g.waves.victory,
        "time": round(st["time"], 2),
        "kills": st["kills"],
        "kills_by_weapon": dict(st["kills_by_weapon"]),
        "coins": st["coins"],
        "purchases": st["purchases"],
        "perfect_dodges": st["perfect_dodges"],
        "hits_taken": st["hits_taken"],
        "dodges": st["dodges"],
        "ricochets": st["ricochets"],
        "weapons_used": sorted(st["weapons_used"]),
        "player_hp": round(g.player.hp, 1),
        "ticks": g.ticks,
    }
    if g.dungeon is not None:
        result["rooms_cleared"] = g.rooms_cleared
        result["rooms_total"] = len(g.dungeon.nodes)
    return result


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--full", action="store_true",
                    help="play a whole dungeon run")
    ap.add_argument("--easy", action="store_true",
                    help="easy-settings profile (with --full)")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--max-seconds", type=float, default=400.0)
    args = ap.parse_args()
    print(json.dumps(run_bot(
        seed=config.SEED if args.seed is None else args.seed,
        max_seconds=args.max_seconds,
        profile="full" if args.full else None,
        easy=args.easy), indent=2))