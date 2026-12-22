"""Input-gating tests: gameplay edges only latch in the PLAY state.

Edge-triggered flags (dodge, ability, heavy, weapon switch) used to be
set by the event pump in any state, so an edge posted during PAUSE sat
in InputState and fired the moment the run resumed. These tests pin the
gating with posted events, following test_smoke.py's conventions.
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
    assert g.input.switch_to is None
    pygame.quit()


def test_play_edges_still_latch():
    """The same inputs in PLAY must still set their edges (no over-gating)."""
    g = Game(headless=True)  # boots to PLAY
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN,
                                         key=pygame.K_LSHIFT))
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3))
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=5))
    g._pump_events()
    assert g.input.dodge is True
    assert g.input.ability is True
    assert g.input.heavy is True
    assert g.input.switch_to == 1  # wheel down from weapon 0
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