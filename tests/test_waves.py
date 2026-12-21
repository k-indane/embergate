"""Wave director tests (§7.2, §11 rows): the wave 1 schedule, the soft
cap, the breather, tranche B, and the wave 3 cache trigger. These opt
into auto-spawning waves; engine tests keep make_game() wave-free."""

from game import config
from game.entities.pickups import Coin, Heart, Rune
from game.systems import waves as waves_mod
from helpers import DummyTarget, make_game, step_until


def _jump_to_cache(g):
    """Put the director in a cleared wave 3 so the cache spawns."""
    w = g.waves
    w._start_wave(3)
    w.tranche_b_started = True
    w.batch = "b"
    w.orders = list(config.WAVE3_B)
    w.next_order = len(w.orders)
    w.wave_start = g.stats["time"]
    w.phase = waves_mod.PHASE_CLEARING


def test_wave1_schedule_and_materialization():
    g = make_game(auto_waves=True)
    g.step()   # wave 1 starts
    g.step()   # the t=0 orders queue their portals
    assert len(g.portals) == 2       # P1 stalker + P4 hexcaller
    assert g.enemies == []
    step_until(g, lambda g: len(g.enemies) >= 1, max_ticks=90)  # ~0.8 s
    step_until(g, lambda g: not g.portals and len(g.enemies) == 4,
               max_ticks=240)        # last stagger 0.8 + portal 0.8
    kinds = {}
    for e in g.enemies:
        kinds[e.KIND] = kinds.get(e.KIND, 0) + 1
    assert kinds == {"stalker": 3, "hexcaller": 1}


def test_soft_cap_holds_pending_spawns():
    g = make_game(auto_waves=True)
    for i in range(6):
        g.enemies.append(DummyTarget((600.0 + 40.0 * i, 200.0)))
    for _ in range(5):
        g.step()
    assert g.portals == []           # the cap blocks the t=0 orders
    for e in g.enemies[:2]:
        e.alive = False
    g.step()                         # the sweep drops to 4 alive
    assert len(g.portals) == 2       # the waiting orders start now


def test_breather_then_wave2():
    g = make_game(auto_waves=True)
    step_until(g, lambda g: len(g.enemies) == 4 and not g.portals,
               max_ticks=240)
    for e in g.enemies:
        e.alive = False
    g.step()                         # sweep + clear detection
    w = g.waves
    assert w.phase == waves_mod.PHASE_BREATHER
    assert w.banner_text == "WAVE 2 / 3"
    hearts = [pk for pk in g.pickups if isinstance(pk, Heart)]
    assert len(hearts) == 1
    for _ in range(30):              # 0.5 s into the 2.5 s breather
        g.step()
    assert g.portals == [] and g.enemies == []
    step_until(g, lambda g: len(g.portals) > 0, max_ticks=240)
    assert w.wave == 2
    step_until(g, lambda g: len(g.enemies) == 4 and not g.portals,
               max_ticks=120)
    kinds = {}
    for e in g.enemies:
        kinds[e.KIND] = kinds.get(e.KIND, 0) + 1
    assert kinds == {"acolyte": 2, "hexcaller": 2}


def test_tranche_b_triggers_when_3a_thinned():
    g = make_game(auto_waves=True)
    w = g.waves
    w._start_wave(3)
    step_until(g, lambda g: sum(1 for e in g.enemies
                                if getattr(e, "tag", None) == "3a") == 3,
               max_ticks=120)
    assert w.batch == "a" and not w.tranche_b_started
    tagged = [e for e in g.enemies if getattr(e, "tag", None) == "3a"]
    tagged[0].alive = False
    tagged[1].alive = False
    g.step()                         # sweep + director tick
    assert w.tranche_b_started
    assert w.sub_banner_text == "FINAL TRANCHE"
    assert w.wave == 3               # the counter stays at 3
    assert list(w.orders) == list(config.WAVE3_B)


def test_wave3_clear_spawns_cache_and_coin_burst():
    g = make_game(auto_waves=True)
    _jump_to_cache(g)
    g.pickups.append(Coin((600.0, 360.0), 2))
    coins0 = g.stats["coins"]
    g.step()
    w = g.waves
    assert w.phase == waves_mod.PHASE_CACHE and w.cache_active
    runes = [pk for pk in g.pickups if isinstance(pk, Rune)]
    assert len(runes) == 3
    assert sorted(pk.key for pk in runes) == ["edge", "haste", "timing"]
    assert g.stats["coins"] == coins0 + 2   # the burst collected the coin