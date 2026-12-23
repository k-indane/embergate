"""Supply-post FLAMES section tests (Embergate addendum): the three
forge slots derive from catalog + owned set + the post's private rng
(D2), crafting spends runes and never coins (D1), and the panel
geometry/keys stay consistent with the six-row coin catalog."""

import pygame

from game import config
from game.core import Game, State
from game.systems import shop as shop_mod


def _shop_game(seed=7):
    """A started 20-room run loaded into its first shop room."""
    g = Game(headless=True, seed=seed, auto_waves=True)
    g.start_run()
    assert g.dungeon is not None
    idx = next(i for i, n in enumerate(g.dungeon.nodes)
               if n.kind == "shop")
    g._load_room(idx, entry_side=None)
    return g, idx


def _offer_ids(shop):
    return [f.id if f is not None else None for f in shop.flame_offers]


# --- offers (D2) --------------------------------------------------------------

def test_three_slots_one_per_rune_type():
    g, _ = _shop_game()
    offers = g.shop.flame_offers
    assert len(offers) == 3
    assert all(o is not None for o in offers)  # full catalog: no gaps
    keys = sorted(o.rune_key for o in offers)
    assert keys == ["edge", "haste", "timing"]
    ids = [o.id for o in offers]
    assert len(ids) == len(set(ids))  # no duplicates within a post


def test_offers_are_deterministic_per_post():
    g1, _ = _shop_game(seed=7)
    g2, _ = _shop_game(seed=7)
    assert _offer_ids(g1.shop) == _offer_ids(g2.shop)


def test_offers_differ_across_seeds_sometimes():
    """Not a determinism claim — just that the private stream actually
    varies with the seed (a constant offer list would be a bug)."""
    seen = set()
    for seed in range(7, 17):
        g, _ = _shop_game(seed=seed)
        seen.add(tuple(_offer_ids(g.shop)))
    assert len(seen) > 1


def test_crafted_flame_is_never_sellable_again():
    g, idx = _shop_game()
    edge_offer = next(o for o in g.shop.flame_offers
                      if o.rune_key == "edge")
    i = g.shop.flame_offers.index(edge_offer)
    g.runes["edge"] = 3
    assert shop_mod.craft(g, i) == "crafted"
    # Revisiting the same post replays the stored list: the crafted
    # flame keeps its slot (the panel shows FORGED and crafting it
    # again is refused), the other two rune types still offer.
    g._load_room(idx, entry_side=None)
    ids = [o.id for o in g.shop.flame_offers if o is not None]
    assert edge_offer.id in ids  # sticky slot, FORGED state
    assert len(ids) == 3
    assert shop_mod.craft(g, i) == "already"
    # A different post (first visit) draws a fresh pool that excludes
    # the owned set: the crafted flame is never offered for sale.
    other = next(j for j, n in enumerate(g.dungeon.nodes)
                 if n.kind == "shop" and j != idx)
    g._load_room(other, entry_side=None)
    other_ids = [o.id for o in g.shop.flame_offers if o is not None]
    assert edge_offer.id not in other_ids


def test_offers_use_the_private_rng_not_game_rng():
    g, _ = _shop_game()
    before = repr(g.rng.getstate())
    # ShopState construction (stock + enter line + offers) must not
    # draw from game.rng.
    shop_mod.ShopState(g, g.shop.room_number, g.room_index)
    assert repr(g.rng.getstate()) == before


# --- crafting (D1) --------------------------------------------------------------

def test_craft_spends_runes_not_coins():
    g, _ = _shop_game()
    g.stats["coins"] = 100
    flame = next(o for o in g.shop.flame_offers if o is not None)
    i = g.shop.flame_offers.index(flame)
    g.runes[flame.rune_key] = 3
    assert shop_mod.craft(g, i) == "crafted"
    assert g.runes[flame.rune_key] == 0   # all three stacks burned
    assert g.stats["coins"] == 100        # never coins
    assert flame.id in g.flames_owned
    assert g.stats["purchases"] == 1


def test_craft_denied_below_max_stacks():
    g, _ = _shop_game()
    flame = g.shop.flame_offers[0]
    g.runes[flame.rune_key] = 2
    assert shop_mod.craft(g, 0) == "no_runes"
    assert g.runes[flame.rune_key] == 2  # stacks untouched on denial
    assert flame.id not in g.flames_owned


def test_craft_is_one_time_per_flame():
    g, _ = _shop_game()
    flame = g.shop.flame_offers[0]
    g.runes[flame.rune_key] = 3
    assert shop_mod.craft(g, 0) == "crafted"
    assert shop_mod.craft(g, 0) == "already"


def test_craft_bad_index():
    g, _ = _shop_game()
    assert shop_mod.craft(g, 3) == "bad_index"
    assert shop_mod.craft(g, -1) == "bad_index"


def test_craft_fires_the_seam():
    g, _ = _shop_game()
    from game.systems import events as events_mod
    hits = []
    g.events.subscribe(events_mod.FLAME_CRAFTED, "test",
                       lambda **kw: hits.append(kw))
    flame = g.shop.flame_offers[0]
    g.runes[flame.rune_key] = 3
    shop_mod.craft(g, 0)
    assert len(hits) == 1
    assert hits[0]["flame_id"] == flame.id


# --- input plumbing -------------------------------------------------------------

def test_keys_seven_to_nine_forge():
    g, _ = _shop_game()
    g.state = State.SHOP
    flame = g.shop.flame_offers[0]
    g.runes[flame.rune_key] = 3
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_7))
    g._pump_events()
    assert flame.id in g.flames_owned
    # Keys 1-6 still buy (row 0 is the tonic, stock 2).
    g.stats["coins"] = 100
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_1))
    g._pump_events()
    assert g.stats["coins"] == 100 - g.shop.items[0].cost


def test_clicking_a_flame_row_forges():
    g, _ = _shop_game()
    g.state = State.SHOP
    flame = g.shop.flame_offers[1]
    g.runes[flame.rune_key] = 3
    rect = shop_mod.flame_row_rects()[1]
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN,
                                         button=1, pos=rect.center))
    g._pump_events()
    assert flame.id in g.flames_owned


def test_coin_rows_still_hit_test_first():
    """row_hit keeps priority: a click on a coin row never forges."""
    g, _ = _shop_game()
    assert shop_mod.row_hit(shop_mod.row_rects()[0].center) == 0
    assert shop_mod.flame_hit(shop_mod.row_rects()[0].center) is None
    assert shop_mod.flame_hit(shop_mod.flame_row_rects()[2].center) == 2
    assert shop_mod.row_hit(shop_mod.flame_row_rects()[2].center) is None


# --- panel geometry + render smoke ------------------------------------------------

def test_panel_geometry_still_fits():
    g, _ = _shop_game()
    panel = shop_mod.panel_rect()
    assert panel.bottom <= config.WINDOW_HEIGHT - config.WALL_THICKNESS
    coin_rows = shop_mod.row_rects()
    flame_rows = shop_mod.flame_row_rects()
    assert len(coin_rows) == 6 and len(flame_rows) == 3
    assert flame_rows[0].top > coin_rows[-1].bottom  # no overlap


def test_trade_panel_renders_with_flames():
    g, _ = _shop_game()
    g.state = State.SHOP
    g.render()  # the FLAMES section draws without crashing
    # A crafted slot shows its CRAFTED state path too.
    flame = g.shop.flame_offers[0]
    g.runes[flame.rune_key] = 3
    shop_mod.craft(g, 0)
    g.render()
    pygame.quit()


# --- sticky per-post offers ---------------------------------------------------

def test_offers_stored_on_run_state():
    g, idx = _shop_game()
    assert g.flame_offers_by_post.get(idx) == _offer_ids(g.shop)


def test_revisit_replays_the_stored_offers():
    g, idx = _shop_game()
    first = _offer_ids(g.shop)
    # Re-visit the same post: the stored list replays exactly.
    g._load_room(idx, entry_side=None)
    assert _offer_ids(g.shop) == first


def test_crafted_flame_stays_forged_at_its_post():
    g, idx = _shop_game()
    flame = g.shop.flame_offers[0]
    g.runes[flame.rune_key] = config.RUNE_STACK_CAP
    assert shop_mod.craft(g, 0) == "crafted"
    assert flame.id in g.flames_owned
    # Re-visit: the crafted flame still occupies its slot (the panel's
    # FORGED state), and forging it again is refused.
    g._load_room(idx, entry_side=None)
    assert _offer_ids(g.shop)[0] == flame.id
    assert shop_mod.craft(g, 0) == "already"


def test_offers_reset_on_start_run():
    g, _ = _shop_game()
    g.start_run()  # restart: a clean slate for offers and ownership
    assert g.flame_offers_by_post == {}
    assert g.flames_owned == set()