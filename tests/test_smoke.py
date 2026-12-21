"""Headless smoke test.

Runs the real game loop for a fixed number of ticks with the SDL dummy
video driver. Proves pygame-ce initializes and the loop runs on this
machine.
"""

import pygame

from game.core import Game


def test_pygame_ce_available():
    assert pygame.version.ver


def test_game_runs_headless():
    game = Game(headless=True)
    game.run(max_ticks=30)
    assert game.ticks == 30