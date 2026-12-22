"""Settings system + weapon-select slider panel tests.

Two surfaces:
- the settings module contract (defaults, snapping, clamping, formats,
  the application funnels in combat/player/enemies), and
- the menu panel behavior driven through posted pygame events, per
  test_menu.py's conventions.

An autouse fixture snapshots settings.CURRENT so slider tests that
confirm a run can never pollute later tests.
"""

import pygame
import pytest

from game import config
from game import settings as settings_mod
from game.core import Game, State
from game.entities import enemies as en
from game.systems import combat, ui
from helpers import DummyTarget


@pytest.fixture(autouse=True)
def _restore_current():
    before = settings_mod.CURRENT.snapshot()
    yield
    for name in settings_mod.field_names():
        setattr(settings_mod.CURRENT, name, getattr(before, name))


def _post_key(key):
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))


def _post_mouse(kind, **kw):
    pygame.event.post(pygame.event.Event(kind, **kw))


# --- module contract -------------------------------------------------------

def test_defaults_match_slider_specs():
    s = settings_mod.RunSettings()
    for spec in settings_mod.SLIDERS:
        assert getattr(s, spec.key) == spec.default, spec.key
    # every RunSettings field has a slider, every slider has a field
    assert set(spec.key for spec in settings_mod.SLIDERS) == set(
        settings_mod.field_names())


def test_snap_value_clamps_and_snaps_to_grid():
    spec = settings_mod.SPEC_BY_KEY["rooms"]
    assert settings_mod.snap_value(spec, 99) == 24
    assert settings_mod.snap_value(spec, 0) == 4
    assert settings_mod.snap_value(spec, 6.4) == 6  # step 1 grid
    spec2 = settings_mod.SPEC_BY_KEY["obstacle_density"]
    assert settings_mod.snap_value(spec2, 1.7) == 1.0
    assert settings_mod.snap_value(spec2, 0.53) == 0.55  # step 0.05


def test_clamp_all_fixes_out_of_range_injection():
    s = settings_mod.RunSettings(rooms=99, enemy_hp_mult=-3.0,
                                 player_hp=1000.0)
    settings_mod.clamp_all(s)
    assert s.rooms == 24
    assert s.enemy_hp_mult == 0.5
    assert s.player_hp == 150


def test_set_through_spec_clamps():
    s = settings_mod.RunSettings()
    s.set("enemies_per_room", 9.0)
    assert s.enemies_per_room == 3.0
    s.set("rooms", 2.2)
    assert s.rooms == 4


def test_format_value():
    specs = settings_mod.SPEC_BY_KEY
    assert settings_mod.format_value(specs["rooms"], 6) == "6"
    assert settings_mod.format_value(specs["elite_chance"], 0.2) == "20%"
    assert settings_mod.format_value(specs["boss_power"], 1.2) == "1.2x"
    assert settings_mod.format_value(specs["enemies_per_room"], 0.8) == "0.8"


# --- application funnels ----------------------------------------------------

def _game_with(**overrides):
    s = settings_mod.RunSettings()
    for k, v in overrides.items():
        setattr(s, k, v)
    return Game(headless=True, seed=7, auto_waves=False, settings=s)


def test_weapon_damage_mult_applies_in_hit_enemy():
    g = _game_with(weapon_dmg_mult=2.0)
    t = DummyTarget((600.0, 300.0), hp=100.0)
    combat.hit_enemy(g, t, 10.0, (1.0, 0.0))
    assert t.hp == pytest.approx(80.0)  # 10 * 2.0
    pygame.quit()


def test_weapon_damage_mult_applies_to_tick_damage():
    g = _game_with(weapon_dmg_mult=0.5)
    t = DummyTarget((600.0, 300.0), hp=100.0)
    combat.tick_damage(g, t, 10.0)
    assert t.hp == pytest.approx(95.0)  # 10 * 0.5
    pygame.quit()


def test_enemy_damage_mult_applies_in_damage_player():
    g = _game_with(enemy_dmg_mult=2.0)
    g.player.hp = 50.0
    dealt = combat.damage_player(g, 10.0, kb_dir=(1.0, 0.0))
    assert dealt == pytest.approx(20.0)
    assert g.player.hp == pytest.approx(30.0)
    assert g.stats["hits_taken"] == 1
    pygame.quit()


def test_player_hp_speed_dodge_settings():
    g = _game_with(player_hp=100.0, player_speed_mult=1.2,
                   dodge_cd_mult=0.8)
    assert g.player.hp == 100.0
    assert g.player.max_hp == 100.0
    assert g.player._max_speed() == pytest.approx(
        config.PLAYER_MAX_SPEED * 1.2)
    assert g.player.dodge_cooldown() == pytest.approx(
        config.DODGE_COOLDOWN * 0.8)
    pygame.quit()


def test_status_mult_scales_with_ramp_room_and_elite():
    g = _game_with(difficulty_ramp=0.4, enemy_hp_mult=1.0)
    g.room_index = 2
    assert en.status_mult(g) == pytest.approx(1.0 + 0.4 * 0.25 * 2)
    assert en.status_mult(g, elite=True) == pytest.approx(
        (1.0 + 0.4 * 0.25 * 2) * 2.2)
    e = en.spawn_enemy(g, "stalker", (600.0, 300.0))
    assert e.hp == pytest.approx(config.STALK_HP * 1.2)
    pygame.quit()


def test_default_settings_keep_demo_numbers():
    """With defaults, every funnel is a no-op: the demo contract holds."""
    g = _game_with()
    t = DummyTarget((600.0, 300.0), hp=100.0)
    combat.hit_enemy(g, t, 12.0, (1.0, 0.0))
    assert t.hp == pytest.approx(88.0)
    assert en.status_mult(g) == pytest.approx(1.0)  # room 0: ramp^0
    pygame.quit()


# --- menu panel behavior ----------------------------------------------------

def test_tab_toggles_settings_mode_and_focus_moves():
    g = Game(headless=True, show_menu=True)
    assert g.menu_mode == "weapons"
    _post_key(pygame.K_TAB)
    g._pump_events()
    assert g.menu_mode == "settings"
    _post_key(pygame.K_DOWN)
    _post_key(pygame.K_DOWN)
    g._pump_events()
    assert g.menu_focus == 2
    _post_key(pygame.K_UP)
    g._pump_events()
    assert g.menu_focus == 1
    _post_key(pygame.K_TAB)
    g._pump_events()
    assert g.menu_mode == "weapons"
    pygame.quit()


def test_settings_mode_arrows_adjust_focused_slider():
    g = Game(headless=True, show_menu=True)
    g.menu_mode = "settings"
    idx = [s.key for s in settings_mod.SLIDERS].index("enemies_room1")
    g.menu_focus = idx
    before = g.pending_settings.enemies_room1
    _post_key(pygame.K_RIGHT)
    g._pump_events()
    assert g.pending_settings.enemies_room1 == before + 1
    _post_key(pygame.K_LEFT)
    _post_key(pygame.K_LEFT)
    g._pump_events()
    assert g.pending_settings.enemies_room1 == before - 1
    # weapons mode: the same keys move the weapon cursor instead
    g.menu_mode = "weapons"
    _post_key(pygame.K_RIGHT)
    g._pump_events()
    assert g.menu_sel == 1
    pygame.quit()


def test_r_resets_pending_settings():
    g = Game(headless=True, show_menu=True)
    g.pending_settings.set("rooms", 8)
    g.pending_settings.set("player_hp", 150)
    _post_key(pygame.K_r)
    g._pump_events()
    assert g.pending_settings.rooms == 20
    assert g.pending_settings.player_hp == 50
    pygame.quit()


def test_mouse_click_sets_slider_and_drag_updates():
    g = Game(headless=True, show_menu=True)
    track = ui.menu_slider_track_rect(0)  # rooms: 4..24
    # click the middle -> 14 (grid snap); click the low end -> 4
    _post_mouse(pygame.MOUSEBUTTONDOWN, button=1,
                pos=(track.centerx, track.centery))
    g._pump_events()
    assert g.menu_drag == 0
    assert g.pending_settings.rooms == 14
    _post_mouse(pygame.MOUSEBUTTONUP, button=1)
    g._pump_events()
    assert g.menu_drag is None
    _post_mouse(pygame.MOUSEBUTTONDOWN, button=1,
                pos=(track.left, track.centery))
    g._pump_events()
    assert g.pending_settings.rooms == 4
    # drag from the low end to the high end updates live
    _post_mouse(pygame.MOUSEMOTION, pos=(track.right, track.centery),
                buttons=(1, 0, 0))
    g._pump_events()
    assert g.pending_settings.rooms == 24
    _post_mouse(pygame.MOUSEBUTTONUP, button=1)
    g._pump_events()
    pygame.quit()


def test_click_on_empty_space_is_not_a_slider():
    g = Game(headless=True, show_menu=True)
    assert ui.menu_slider_hit((5, 5)) is None
    assert ui.menu_slider_hit(ui.menu_start_rect().center) is None
    pygame.quit()


def test_confirm_applies_settings_and_persists_to_current():
    g = Game(headless=True, show_menu=True)
    g.pending_settings.set("player_hp", 100)
    g.pending_settings.set("rooms", 8)
    idx = [s.key for s in settings_mod.SLIDERS].index("weapon_dmg_mult")
    g.menu_focus = idx
    g.menu_mode = "settings"
    _post_key(pygame.K_RIGHT)  # 1.0 -> 1.05
    g._pump_events()
    _post_key(pygame.K_RETURN)
    g._pump_events()
    assert g.state is State.PLAY
    assert g.settings.player_hp == 100
    assert g.player.hp == 100.0
    assert g.settings.weapon_dmg_mult == pytest.approx(1.05)
    # restarts keep the tuning: CURRENT carries the confirmed values
    assert settings_mod.CURRENT.player_hp == 100
    assert settings_mod.CURRENT.rooms == 8
    pygame.quit()


def test_live_run_does_not_see_later_menu_edits():
    """The run snapshot is independent: editing pending_settings after
    confirm cannot mutate the live run."""
    g = Game(headless=True, show_menu=True)
    _post_key(pygame.K_RETURN)
    g._pump_events()
    g.pending_settings.set("weapon_dmg_mult", 2.0)
    assert g.settings.weapon_dmg_mult == pytest.approx(1.0)
    pygame.quit()


def test_menu_renders_in_both_modes():
    g = Game(headless=True, show_menu=True)
    g.render()
    g.menu_mode = "settings"
    g.menu_focus = len(settings_mod.SLIDERS) - 1
    g.render()
    pygame.display.flip()
    pygame.quit()