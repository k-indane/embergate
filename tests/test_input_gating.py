"""Input-gating tests: gameplay edges only latch in the PLAY state.

Edge-triggered flags (dodge, ability, heavy) used to be set by the
event pump in any state, so an edge posted during PAUSE sat in
InputState and fired the moment the run resumed. These tests pin the
gating with posted events, following test_smoke.py's conventions.
Weapon-switch inputs are gone entirely (operator lock 2026-12-23):
the last test pins that keys 1-3 and the wheel change nothing.
"""

import pygame

from game import audio
from game.core import Game, State


def test_pause_edges_do_not_latch():
    """Shift / Space / RMB / wheel posted in PAUSE leave every edge unset."""
    g = Game(headless=True)
    g.state = State.PAUSE
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN,
                                         key=pygame.K_LSHIFT))
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN,
                                         key=pygame.K_RSHIFT))
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_1))
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2))
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_3))
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3))
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=4))
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=5))
    g._pump_events()
    assert g.input.dodge is False
    assert g.input.ability is False
    assert g.input.heavy is False
    pygame.quit()


def test_play_edges_still_latch():
    """The same inputs in PLAY must still set their edges (no over-gating)."""
    g = Game(headless=True)  # boots to PLAY
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN,
                                         key=pygame.K_LSHIFT))
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3))
    g._pump_events()
    assert g.input.dodge is True
    assert g.input.ability is True
    assert g.input.heavy is True
    pygame.quit()


def test_m_toggles_drone_from_pause():
    """K_m stays global: the drone toggles from PAUSE, on and back off."""
    g = Game(headless=True)
    g.state = State.PAUSE
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m))
    g._pump_events()
    assert audio._drone is not None  # drone started
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m))
    g._pump_events()
    assert audio._drone is None  # and stopped again
    pygame.quit()


def test_weapon_switch_inputs_do_nothing():
    """Operator lock 2026-12-23: keys 1-3 and the wheel no longer
    change the equipped weapon; the run keeps its starting weapon."""
    g = Game(headless=True)  # boots to PLAY
    start = g.player.weapon_index
    for key in (pygame.K_1, pygame.K_2, pygame.K_3):
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=4))
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=5))
    g._pump_events()
    g.step()
    assert g.player.weapon_index == start
    pygame.quit()