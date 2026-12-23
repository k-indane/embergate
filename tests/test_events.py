"""Typed event seam tests (Embergate addendum): the bus mechanics and
the six hook points that fire on Game — dash start, dodge end, hit
landed, perfect dodge, room start, flame crafted."""

import pytest

from game.core import Game
from game.systems import combat, events, flames
from helpers import DummyTarget, make_game


def _recorder(owner="test"):
    """A (hits, handler) pair; handler records every payload."""
    hits = []
    return hits, lambda **payload: hits.append(payload)


# --- bus mechanics (pure, no game) ------------------------------------------

def test_subscribe_fire_unsubscribe():
    bus = events.EventBus()
    hits, handler = _recorder()
    bus.subscribe(events.DASH_START, "owner-a", handler)
    bus.fire(events.DASH_START, player="p")
    assert hits == [{"player": "p"}]
    bus.unsubscribe_owner("owner-a")
    bus.fire(events.DASH_START)
    assert len(hits) == 1  # detached: no second call


def test_unknown_event_names_are_rejected():
    bus = events.EventBus()
    with pytest.raises(ValueError):
        bus.subscribe("bogus_event", "o", lambda **kw: None)


def test_fire_without_subscribers_is_a_noop():
    bus = events.EventBus()
    bus.fire(events.HIT_LANDED)  # must not raise


def test_owner_group_detaches_together():
    bus = events.EventBus()
    hits, handler = _recorder()
    bus.subscribe(events.DASH_START, "f1", handler)
    bus.subscribe(events.DODGE_END, "f1", handler)
    bus.subscribe(events.HIT_LANDED, "f2", handler)
    bus.unsubscribe_owner("f1")
    bus.fire(events.DASH_START)
    bus.fire(events.DODGE_END)
    bus.fire(events.HIT_LANDED)
    assert len(hits) == 1  # only f2's event came through


# --- the hook points fire on the real game paths -----------------------------

def test_dash_start_fires_on_dodge():
    g = make_game()
    hits, handler = _recorder()
    g.events.subscribe(events.DASH_START, "test", handler)
    g.input.dodge = True
    g.step()
    assert len(hits) == 1
    assert hits[0]["player"] is g.player


def test_dodge_end_fires_on_natural_end():
    g = make_game()
    hits, handler = _recorder()
    g.events.subscribe(events.DODGE_END, "test", handler)
    g.input.dodge = True
    g.step()
    for _ in range(15):
        g.step()
    assert len(hits) == 1
    assert hits[0]["player"] is g.player


def test_dodge_end_fires_on_cancel():
    g = make_game()
    hits, handler = _recorder()
    g.events.subscribe(events.DODGE_END, "test", handler)
    g.input.dodge = True
    g.step()
    for _ in range(8):
        g.step()  # past the 0.12 s buffer window, still dodging
    assert g.player.dodging
    g.input.light = True
    g.step()  # the attack cancels the dodge -> a dodge end too
    assert not g.player.dodging
    assert len(hits) == 1


def test_hit_landed_fires_with_payload():
    g = make_game()
    hits, handler = _recorder()
    g.events.subscribe(events.HIT_LANDED, "test", handler)
    t = DummyTarget((400.0, 300.0), hp=100.0)
    g.enemies.append(t)
    combat.hit_enemy(g, t, 10.0, (1.0, 0.0), heavy=True)
    assert len(hits) == 1
    assert hits[0]["target"] is t
    assert hits[0]["heavy"] is True
    assert hits[0]["killed"] is False


def test_hit_landed_reports_kills():
    g = make_game()
    hits, handler = _recorder()
    g.events.subscribe(events.HIT_LANDED, "test", handler)
    t = DummyTarget((400.0, 300.0), hp=1.0)
    g.enemies.append(t)
    combat.hit_enemy(g, t, 50.0, (1.0, 0.0))
    assert hits[0]["killed"] is True
    assert t.alive is False


def test_hit_landed_does_not_fire_on_dot_ticks():
    """Burn/zone ticks deliberately skip the seam: a burning flame
    must not re-trigger its own burn."""
    g = make_game()
    hits, handler = _recorder()
    g.events.subscribe(events.HIT_LANDED, "test", handler)
    t = DummyTarget((400.0, 300.0))
    t.statuses["burn"] = {"time": 1.0, "next": 0.0}
    combat.update_status_timers(g, t, 0.05)  # burn tick lands
    assert hits == []


def test_perfect_dodge_fires():
    g = make_game()
    hits, handler = _recorder()
    g.events.subscribe(events.PERFECT_DODGE, "test", handler)
    g.player.dodging = True
    owner = DummyTarget((300.0, 300.0))
    dealt = combat.damage_player(g, 10.0, kb_dir=(1.0, 0.0), owner=owner)
    assert dealt == 0.0  # i-frames ate it
    assert len(hits) == 1
    assert hits[0]["player"] is g.player
    assert hits[0]["owner"] is owner


def test_room_start_fires_on_run_and_boss():
    g = Game(headless=True, seed=7, auto_waves=True)
    hits, handler = _recorder()
    g.events.subscribe(events.ROOM_START, "test", handler)
    g.start_run()  # loads room 0 through _load_room
    assert len(hits) == 1
    assert hits[0]["index"] == 0
    boss_idx = next(i for i, n in enumerate(g.dungeon.nodes)
                    if n.kind == "boss")
    g._load_room(boss_idx, entry_side=None)
    assert len(hits) == 2
    assert hits[1]["kind"] == "boss"


def test_flame_crafted_fires():
    g = make_game()
    hits, handler = _recorder()
    g.events.subscribe(events.FLAME_CRAFTED, "test", handler)
    g.runes["edge"] = 3
    assert flames.craft(g, "ember_brand") == "crafted"
    assert len(hits) == 1
    assert hits[0]["flame_id"] == "ember_brand"
    assert hits[0]["rune_key"] == "edge"