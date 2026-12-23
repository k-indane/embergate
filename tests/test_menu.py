"""Weapon-select menu tests: boot state, selection, confirm, gating, render.

Behavior-level, driven through the public interface only: posted pygame
events + Game._pump_events, then state read back off the Game object.
Follows test_smoke.py's event-posting and pygame.quit conventions.
"""

import pygame

from game import audio, config
from game.core import Game, State
from game.systems import music, ui


def _post(key=None, button=None, pos=None):
    """Post one KEYDOWN or MOUSEBUTTONDOWN event."""
    if key is not None:
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
    else:
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN,
                                             button=button, pos=pos))


def test_pause_sliders_are_separate_rows():
    sfx = ui.slider_rect("sfx")
    mus = ui.slider_rect("music")
    assert sfx.bottom < mus.top          # rows never overlap
    assert ui.slider_hit("sfx", sfx.center)
    assert not ui.slider_hit("music", sfx.center)
    assert ui.slider_at(sfx.center) == "sfx"
    assert ui.slider_at(mus.center) == "music"
    assert ui.slider_at((10, 10)) is None


def test_slider_from_x_maps_the_track():
    rect = ui.slider_rect("music")
    assert ui.slider_from_x("music", rect.x) == 0.0
    assert ui.slider_from_x("music", rect.right) == 1.0
    assert 0.0 < ui.slider_from_x("music", rect.centerx) < 1.0


def test_pause_drag_sets_the_right_volume():
    """A click/drag on one row moves that volume only."""
    g = Game(headless=True, seed=7)
    g.state = State.PAUSE
    old_sfx = audio.get_volume()
    old_mus = music.get_music_volume()
    try:
        mus = ui.slider_rect("music")
        _post(button=1, pos=(mus.centerx, mus.centery))  # center = 0.5
        g._pump_events()
        assert music.get_music_volume() == 0.5
        assert audio.get_volume() == old_sfx           # SFX untouched
        sfx = ui.slider_rect("sfx")
        _post(button=1, pos=(sfx.x, sfx.centery))      # far left = 0.0
        g._pump_events()
        assert audio.get_volume() == 0.0
        assert music.get_music_volume() == 0.5         # music untouched
    finally:
        audio.set_volume(old_sfx)
        music.set_music_volume(old_mus)


def test_show_menu_boots_to_menu_default_boots_to_play():
    """The menu path boots to MENU with the cursor at 0; the default
    Game(headless=True) — the tools/tests path — still boots to PLAY."""
    g = Game(headless=True, show_menu=True)
    assert g.state is State.MENU
    assert g.menu_sel == 0
    g2 = Game(headless=True)
    assert g2.state is State.PLAY
    pygame.quit()


def test_menu_cursor_moves_both_ways_with_wrap():
    """Arrows and A/D move the cursor; both ends wrap."""
    g = Game(headless=True, show_menu=True)
    n = len(config.WEAPONS)
    for key in (pygame.K_RIGHT, pygame.K_d):
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
        g._pump_events()
    assert g.menu_sel == 2 % n
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
    g._pump_events()
    assert g.menu_sel == 0  # wrapped forward
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT))
    g._pump_events()
    assert g.menu_sel == n - 1  # wrapped backward
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_a))
    g._pump_events()
    assert g.menu_sel == n - 2
    pygame.quit()


def test_number_keys_select_without_starting():
    """1/2/3 move the cursor only; the run does not start."""
    g = Game(headless=True, show_menu=True)
    for i, key in enumerate((pygame.K_1, pygame.K_2, pygame.K_3)):
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
        g._pump_events()
        assert g.menu_sel == i
        assert g.state is State.MENU
    pygame.quit()


def test_enter_confirms_with_selected_weapon():
    """Enter (and K_SPACE) confirm: state PLAY, weapon_index == selection.
    Selections 1 and 2 are exercised; no raise/switch side effects."""
    sel_keys = (pygame.K_1, pygame.K_2, pygame.K_3)
    for sel, key in ((1, pygame.K_RETURN), (2, pygame.K_RETURN),
                     (0, pygame.K_SPACE)):
        g = Game(headless=True, show_menu=True)
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN,
                                             key=sel_keys[sel]))
        g._pump_events()
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
        g._pump_events()
        assert g.state is State.PLAY
        assert g.player.weapon_index == sel
    pygame.quit()


def test_mouse_clicks_select_and_confirm():
    """A card click selects without starting; a click inside the START
    plate confirms with the current selection."""
    g = Game(headless=True, show_menu=True)
    rects = ui.menu_card_rects()
    assert len(rects) == len(config.WEAPONS)
    _post(button=1, pos=rects[-1].center)
    g._pump_events()
    assert g.menu_sel == len(config.WEAPONS) - 1
    assert g.state is State.MENU  # card click: selection only
    _post(button=1, pos=ui.menu_start_rect().center)
    g._pump_events()
    assert g.state is State.PLAY
    assert g.player.weapon_index == len(config.WEAPONS) - 1
    pygame.quit()


def test_esc_in_menu_quits():
    """Esc at the menu sets running False, consistent with END."""
    g = Game(headless=True, show_menu=True)
    g.running = True
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN,
                                         key=pygame.K_ESCAPE))
    g._pump_events()
    assert not g.running
    pygame.quit()


def test_confirm_then_step_starts_wave_one():
    """After confirming, one step() starts wave 1 and ticks advance."""
    g = Game(headless=True, show_menu=True)
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2))
    g._pump_events()
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN,
                                         key=pygame.K_RETURN))
    g._pump_events()
    assert g.ticks == 0
    g.step()
    assert g.waves.wave == 1
    assert g.ticks == 1
    pygame.quit()


def test_menu_gates_gameplay_edges():
    """Shift / RMB / wheel posted in MENU leave the gameplay edges unset
    (Space confirms by design, so the ability-edge gating is covered by
    test_input_gating.py's PAUSE case)."""
    g = Game(headless=True, show_menu=True)
    _post(key=pygame.K_LSHIFT)
    _post(button=3)
    _post(button=4)
    g._pump_events()
    assert g.input.dodge is False
    assert g.input.heavy is False
    assert g.input.switch_to is None
    pygame.quit()


def test_run_loop_through_menu_reaches_play():
    """Integration: select 2 + Enter through the pump, then the real run
    loop ticks 60 frames in PLAY with the chosen weapon equipped."""
    g = Game(headless=True, show_menu=True)
    _post(key=pygame.K_2)
    _post(key=pygame.K_RETURN)
    g.run(max_ticks=60)
    assert g.ticks == 60
    assert g.state is State.PLAY
    assert g.player.weapon_index == 1


def test_menu_render_smoke():
    """render() must not raise for any selection (SDL dummy driver)."""
    g = Game(headless=True, show_menu=True)
    for sel in (0, 1, 2):
        g.menu_sel = sel
        g.render()
    pygame.display.flip()
    pygame.quit()