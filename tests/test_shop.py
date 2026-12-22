"""Supply-post contract (2026-12-21 operator addendum).

Shops live in rooms 7/14/19 of a 20-room run: no waves, doors open on
entry, and FENCE-9 trades the run's coins for run-scaled upgrades.
These tests lock the economy (stock layout, costs, denial paths, the
run-long bonuses) and the room flow (a supply post never gates
progression, and the trade panel freezes the sim without drifting it).
"""

import pytest

from game import config
from game.core import Game, State
from game.systems import combat, shop as shop_mod


def _shop_game(seed=7):
    """A started 20-room run loaded into its first shop room."""
    g = Game(headless=True, seed=seed, auto_waves=True)
    g.start_run()
    assert g.dungeon is not None
    idx = next(i for i, n in enumerate(g.dungeon.nodes)
               if n.kind == "shop")
    g._load_room(idx, entry_side=None)
    return g, idx


def _row(g, key):
    return next(i for i, it in enumerate(g.shop.items) if it.key == key)


# --- stock layout -------------------------------------------------------------

def test_stock_is_deterministic():
    g1, _ = _shop_game(seed=7)
    g2, _ = _shop_game(seed=7)
    a = [(it.name, it.cost, it.kind, it.stock) for it in g1.shop.items]
    b = [(it.name, it.cost, it.kind, it.stock) for it in g2.shop.items]
    assert a == b


def test_stock_layout():
    g, _ = _shop_game()
    assert len(g.shop.items) == 6          # stable six-row layout
    items = {it.key: it for it in g.shop.items}
    assert items["tonic"].stock == 2
    assert items["plating"].stock == 1
    assert items["whetstone"].stock == 1
    runes = [items[k] for k in ("shard_edge", "shard_haste",
                                "shard_timing")]
    assert sum(r.stock for r in runes) == 1  # one rune line per post
    assert all(it.cost > 0 for it in g.shop.items)


# --- the economy ----------------------------------------------------------------

def test_buy_tonic_heals_and_charges():
    g, _ = _shop_game()
    g.player.hp = 10.0
    g.stats["coins"] = 20
    assert shop_mod.buy(g, _row(g, "tonic")) == "bought"
    assert g.player.hp == pytest.approx(40.0)   # 10 + 30, under the cap
    assert g.stats["coins"] == 5
    assert g.stats["purchases"] == 1
    assert g.shop.items[_row(g, "tonic")].stock == 1


def test_heal_caps_at_max_hp():
    g, _ = _shop_game()
    g.player.hp = g.player.max_hp - 5.0
    g.stats["coins"] = 50
    shop_mod.buy(g, _row(g, "tonic"))
    assert g.player.hp == pytest.approx(g.player.max_hp)


def test_buy_denied_without_coins():
    g, _ = _shop_game()
    g.stats["coins"] = 0
    hp0 = g.player.hp
    assert shop_mod.buy(g, _row(g, "tonic")) == "no_coins"
    assert g.stats["coins"] == 0
    assert g.player.hp == hp0
    assert g.shop.items[_row(g, "tonic")].stock == 2
    assert g.stats["purchases"] == 0


def test_buy_denied_when_sold_out():
    g, _ = _shop_game()
    g.stats["coins"] = 200
    out = next(i for i, it in enumerate(g.shop.items) if it.stock == 0)
    assert shop_mod.buy(g, out) == "no_stock"
    assert g.stats["purchases"] == 0


def test_buy_bad_index():
    g, _ = _shop_game()
    g.stats["coins"] = 200
    assert shop_mod.buy(g, 99) == "bad_index"
    assert shop_mod.buy(g, -1) == "bad_index"
    assert g.stats["purchases"] == 0


def test_rune_purchase_respects_cap():
    g, _ = _shop_game()
    g.stats["coins"] = 200
    i = next(i for i, it in enumerate(g.shop.items)
             if it.kind == "rune" and it.stock > 0)
    key = g.shop.items[i].rune_key
    g.runes[key] = config.RUNE_STACK_CAP
    assert shop_mod.buy(g, i) == "maxed"
    assert g.runes[key] == config.RUNE_STACK_CAP
    assert g.stats["purchases"] == 0
    # below the cap the same purchase applies
    g.runes[key] = config.RUNE_STACK_CAP - 1
    assert shop_mod.buy(g, i) == "bought"
    assert g.runes[key] == config.RUNE_STACK_CAP


def test_plating_raises_max_hp():
    g, _ = _shop_game()
    g.stats["coins"] = 100
    g.player.hp = 50.0
    assert shop_mod.buy(g, _row(g, "plating")) == "bought"
    assert g.bonus_max_hp == pytest.approx(10.0)
    assert g.player.max_hp == pytest.approx(
        float(g.settings.player_hp) + 10.0)
    assert g.player.hp == pytest.approx(60.0)


def test_whetstone_scales_player_damage():
    g, _ = _shop_game()
    g.stats["coins"] = 100
    before = combat._player_damage_mult(g)
    assert shop_mod.buy(g, _row(g, "whetstone")) == "bought"
    after = combat._player_damage_mult(g)
    assert after == pytest.approx(before * 1.08)


# --- interaction ------------------------------------------------------------------

def test_interact_requires_range():
    g, _ = _shop_game()
    shop = g.shop
    l, t, _r, _b = g.arena.play
    g.player.pos = (l + 30.0, t + 30.0)     # corner: far from centre
    assert not shop_mod.in_range(g)
    assert not shop_mod.try_interact(g)
    g.player.pos = shop.merchant_pos
    assert shop_mod.in_range(g)
    assert shop_mod.try_interact(g)         # opens
    assert shop.opened
    assert shop_mod.try_interact(g)         # toggles closed
    assert not shop.opened


def test_shop_room_never_gates_progression():
    g, idx = _shop_game()
    assert g.shop is not None
    w = g.waves
    assert w.shop_room and w.plan is None
    # the room counts as cleared on entry (progression is never gated)
    assert idx in g._cleared_rooms
    # no encounter ever spawns
    for _ in range(int(config.SHOP_DOOR_DELAY * config.FPS) + 30):
        g.step()
    assert not g.enemies and not g.portals
    assert w.door_opened
    # walking out continues the run — it is not a victory
    node = g.dungeon.node(idx)
    door = next(d for d in g.arena.doors
                if node.neighbors.get(d.side) is not None)
    g.begin_room_transition(door)
    for _ in range(int(config.ROOM_FADE_TIME * 2 * config.FPS) + 30):
        g.step()
    assert g.state is State.PLAY
    assert g.room_index != idx
    assert not g.waves.victory


def test_merchant_message_decays():
    g, _ = _shop_game()
    assert g.shop.message_t > 0.0
    for _ in range(int(4.0 * config.FPS)):
        g.step()
    assert g.shop.message_t == 0.0


def test_trade_panel_freezes_sim_without_drift():
    """State.SHOP pauses the sim clock: no time accrues, no fx drift,
    and the room state is untouched while trading."""
    g, _ = _shop_game()
    g.state = State.SHOP
    g.shop.opened = True
    t0 = g.stats["time"]
    ticks0 = g.ticks
    hp0 = g.player.hp
    for _ in range(120):
        g.step()
    assert g.stats["time"] == t0            # the clock is frozen
    assert g.ticks == ticks0 + 120          # but the loop keeps ticking
    assert g.player.hp == hp0
    assert g.state is State.SHOP


def test_render_smoke():
    """The merchant and the trade panel both render headless."""
    g, _ = _shop_game()
    g.render()                              # shop room, panel closed
    g.state = State.SHOP
    g.shop.opened = True
    g.render()                              # trade panel open
    g.state = State.PLAY