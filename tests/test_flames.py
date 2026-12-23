"""Crafted-flame registry tests: catalog shape (D6), D1 crafting, D2
run-scoped ownership, the fleetfoot mobility flame, and every handler's
observable effect through the real game paths."""

from game import config
from game.core import Game
from game.mathx import vlength
from game.systems import combat, events, flames
from helpers import DummyTarget, make_game


def _craft_and_hit(g, flame_id, rune_key, hp=100.0, damage=10.0, **kwargs):
    """Craft a flame through the registry, then land one hit through
    the combat funnel; returns the target."""
    g.runes[rune_key] = 3
    assert flames.craft(g, flame_id) == "crafted"
    t = DummyTarget((400.0, 300.0), hp=hp)
    g.enemies.append(t)
    combat.hit_enemy(g, t, damage, (1.0, 0.0), **kwargs)
    return t


# --- catalog shape (D6: 3+ per rune type, 9+ total) --------------------------

def test_catalog_covers_every_rune_type():
    assert len(flames.FLAMES) >= 9
    for key in flames.RUNE_KEYS:
        assert sum(1 for f in flames.FLAMES if f.rune_key == key) >= 3


def test_catalog_entries_are_well_formed():
    ids = [f.id for f in flames.FLAMES]
    assert len(ids) == len(set(ids))  # unique ids
    for f in flames.FLAMES:
        assert f.rune_key in flames.RUNE_KEYS
        assert f.name and f.desc
        for ev in f.listens:
            assert ev in events.EVENT_NAMES
        assert f.handler is None or callable(f.handler)
        assert f.charge_bonus >= 0


def test_every_seam_event_has_a_listener():
    """The registry earns its place: each of the six hook points has
    at least one flame subscribed to it."""
    listened = {ev for f in flames.FLAMES for ev in f.listens}
    assert listened == set(events.EVENT_NAMES)


# --- crafting (D1: consume all 3 stacks, runes only) --------------------------

def test_craft_consumes_all_three_stacks():
    g = make_game()
    g.runes["edge"] = 3
    g.stats["coins"] = 50
    assert flames.craft(g, "ember_brand") == "crafted"
    assert g.runes["edge"] == 0   # D1: all three stacks burn
    assert g.stats["coins"] == 50  # runes only, never coins
    assert "ember_brand" in g.flames_owned


def test_craft_needs_max_stacks():
    g = make_game()
    g.runes["haste"] = 2
    assert flames.craft(g, "slipstream") == "no_runes"
    assert g.runes["haste"] == 2  # stacks untouched on denial
    assert "slipstream" not in g.flames_owned


def test_craft_is_one_time():
    g = make_game()
    g.runes["timing"] = 3
    assert flames.craft(g, "clockwork_heart") == "crafted"
    assert flames.craft(g, "clockwork_heart") == "already"
    assert flames.craft(g, "no_such_flame") == "bad_id"


def test_run_reset_clears_owned_and_subscriptions():
    """D2: the owned set is run state — start_run's reset drops it and
    unsubscribes every handler."""
    g = make_game()
    g.runes["edge"] = 3
    flames.craft(g, "ember_brand")
    t1 = DummyTarget((400.0, 300.0))
    g.enemies.append(t1)
    combat.hit_enemy(g, t1, 10.0, (1.0, 0.0))
    assert "burn" in t1.statuses  # owned: the handler runs
    flames.reset(g)
    assert g.flames_owned == set()
    t2 = DummyTarget((420.0, 300.0))
    g.enemies.append(t2)
    combat.hit_enemy(g, t2, 10.0, (1.0, 0.0))
    assert "burn" not in t2.statuses  # reset: subscription gone


# --- fleetfoot: the operator's mobility flame ---------------------------------

def test_fleetfoot_grants_the_extra_dash():
    g = make_game()
    assert g.player.max_dodge_charges == 1
    g.runes["haste"] = 3
    flames.craft(g, "fleetfoot")
    p = g.player
    assert p.max_dodge_charges == 2
    assert p.dodge_charges == 2  # the craft event refills at once
    # Dash twice in a row: the second dash lands mid-cooldown.
    g.input.dodge = True
    g.step()
    assert p.dodging
    for _ in range(12):
        g.step()  # first dodge ends; the cooldown starts
    assert not p.dodging
    assert p.dodge_cd > 0.0
    g.input.dodge = True
    g.step()
    assert p.dodging  # the second charge dashes anyway
    assert p.dodge_charges == 0


def test_base_game_dash_unchanged_without_fleetfoot():
    """With the base max of 1, the charge gate behaves exactly like the
    old dodge_cd gate."""
    g = make_game()
    p = g.player
    g.input.dodge = True
    g.step()
    assert p.dodge_charges == 0
    for _ in range(10):
        g.step()  # dodge ends, cooldown runs
    g.input.dodge = True
    g.step()
    assert not p.dodging  # still gated


# --- handler effects through real game paths ----------------------------------

def test_ember_brand_burns_landed_hits():
    g = make_game()
    t = _craft_and_hit(g, "ember_brand", "edge")
    assert "burn" in t.statuses


def test_sunder_forge_cracks_plating_on_heavy_only():
    g = make_game()
    t = _craft_and_hit(g, "sunder_forge", "edge", heavy=True)
    assert t.statuses.get("sunder", 0.0) > 0.0
    g2 = make_game()
    t2 = _craft_and_hit(g2, "sunder_forge", "edge", heavy=False)
    assert "sunder" not in t2.statuses


def test_pyre_reaper_detonates_a_zone_on_kill():
    g = make_game()
    t = _craft_and_hit(g, "pyre_reaper", "edge", hp=1.0, damage=50.0)
    assert not t.alive
    assert len(g.zones) == 1
    z = g.zones[0]
    assert z["kind"] == "zone"
    assert z["tick_dmg"] == config.FLAME_REAPER_DAMAGE
    assert z["radius"] == config.FLAME_REAPER_RADIUS


def test_slipstream_buffs_speed_after_dodge():
    g = make_game()
    g.runes["haste"] = 3
    flames.craft(g, "slipstream")
    g.input.dodge = True
    g.step()
    for _ in range(12):
        g.step()
    p = g.player
    assert not p.dodging
    assert p.speed_buff_t > 0.0
    assert p.speed_buff_mult == config.FLAME_SLIPSTREAM_MULT
    # The buff feeds _max_speed (haste rune cleared: pure flame math).
    g.runes["haste"] = 0
    expected = config.PLAYER_MAX_SPEED * config.FLAME_SLIPSTREAM_MULT
    assert abs(p._max_speed() - expected) < 1e-6
    # ...and decays away.
    for _ in range(90):
        g.step()
    assert p.speed_buff_t == 0.0


def test_head_start_buffs_on_room_entry():
    g = Game(headless=True, seed=7, auto_waves=True)
    g.start_run()  # room 0 entered before the flame existed: no buff
    g.runes["haste"] = 3
    flames.craft(g, "head_start")
    idx = next(i for i, n in enumerate(g.dungeon.nodes)
               if i != g.room_index)
    g._load_room(idx, entry_side=None)  # ROOM_START fires
    p = g.player
    assert p.speed_buff_t > 0.0
    assert p.speed_buff_mult == config.FLAME_HEAD_START_MULT


def test_velocity_boosts_the_dash_it_starts():
    g = make_game()
    g.runes["haste"] = 3
    flames.craft(g, "velocity")  # consumes the stacks: haste back to 0
    g.input.move = (1.0, 0.0)
    g.input.dodge = True
    g.step()
    p = g.player
    assert p.dodge_boost_t > 0.0
    expected = config.DODGE_SPEED * config.FLAME_VELOCITY_MULT
    assert abs(vlength(p.vel) - expected) < 1e-6


def test_clockwork_extends_the_riposte_window():
    g = make_game()
    g.runes["timing"] = 3
    flames.craft(g, "clockwork_heart")
    g.player.dodging = True
    owner = DummyTarget((300.0, 300.0))
    combat.damage_player(g, 10.0, kb_dir=(1.0, 0.0), owner=owner)
    p = g.player
    expected = config.RIPOSTE_DURATION + config.FLAME_CLOCKWORK_RIPOSTE
    assert abs(p.riposte_t - expected) < 1e-9


def test_feather_step_shortens_the_dodge_cooldown():
    g = make_game()
    g.runes["timing"] = 3
    flames.craft(g, "feather_step")
    g.input.dodge = True
    g.step()
    steps = 0
    while g.player.dodging and steps < 60:
        g.step()
        steps += 1
    assert not g.player.dodging
    # The cooldown started at 0.55 and the flame cut it 25% at the end
    # tick (the handler runs inside that same step, before any ticking).
    expected = config.DODGE_COOLDOWN * config.FLAME_FEATHER_STEP_MULT
    assert abs(g.player.dodge_cd - expected) < 1e-9


def test_gear_grind_shaves_the_cooldown_on_landed_hits():
    g = make_game()
    g.runes["timing"] = 3
    flames.craft(g, "gear_grind")
    p = g.player
    p.dodge_cd = 0.30
    t = DummyTarget((400.0, 300.0))
    g.enemies.append(t)
    combat.hit_enemy(g, t, 10.0, (1.0, 0.0))
    expected = 0.30 - config.FLAME_GEAR_GRIND_CD
    assert abs(p.dodge_cd - expected) < 1e-9


# --- determinism invariants ----------------------------------------------------

def test_crafting_never_touches_game_rng():
    """The craft call and the passive craft event are presentation
    plumbing: no game.rng draws (shop offers likewise use the post's
    private stream — see test_shop_flames)."""
    g = make_game()
    before = repr(g.rng.getstate())
    g.runes["edge"] = 3
    flames.craft(g, "ember_brand")
    g.runes["haste"] = 3
    flames.craft(g, "fleetfoot")  # its handler draws an fx ring only
    assert repr(g.rng.getstate()) == before