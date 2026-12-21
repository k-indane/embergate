"""Game loop and window.

Scaffold only. Mechanics land after the design synthesis.
"""

import os

import pygame

from . import config


def _init(headless: bool) -> None:
    if headless:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")


class Game:
    def __init__(self, headless: bool = False):
        _init(headless)
        pygame.init()
        self.screen = pygame.display.set_mode(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT)
        )
        pygame.display.set_caption(config.TITLE)
        self.clock = pygame.time.Clock()
        self.ticks = 0
        self.running = False

    def update(self, dt: float) -> None:
        self.ticks += 1

    def draw(self) -> None:
        self.screen.fill(config.BG_COLOR)

    def run(self, max_ticks: int | None = None) -> None:
        self.running = True
        while self.running:
            dt = self.clock.tick(config.FPS) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.running = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    self.running = False
            self.update(dt)
            self.draw()
            pygame.display.flip()
            if max_ticks is not None and self.ticks >= max_ticks:
                break
        pygame.quit()