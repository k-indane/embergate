"""Boxless outlined taunt captions (operator addendum, decision D8):
the caption surface has no plate (transparent corners) and a slight
dark outline; a live leader line + dot ties the text to the speaker;
the fade/clamp helpers are pure; the render path draws headless for
normal and held (boss/phase) lines."""

import pygame

from game import config
from game.core import Game
from game.entities import enemies as en


def test_fade_curve_is_pure():
    T = config.TAUNT_TIME
    assert en._taunt_fade(T) == 0.0          # just fired: fading in
    assert en._taunt_fade(T / 2) == 1.0      # mid-caption: full
    assert 0.0 < en._taunt_fade(0.1) < 1.0   # last 0.35 s: fading out
    assert en._taunt_fade(T + 0.6) == 1.0    # held boss line: shows at once


def test_clamp_keeps_captions_on_screen():
    x, y = en._taunt_clamp(-50, -20, 100, 20)
    assert (x, y) == (2, 2)
    x, y = en._taunt_clamp(10000, 10000, 100, 20)
    assert x == config.WINDOW_WIDTH - 100 - 4
    assert y == 10000


def test_caption_surface_has_no_plate():
    """The old render filled a rect behind the text; the boxless
    caption's corners are transparent — text only."""
    g = Game(headless=True, seed=7)  # pygame font ready
    surf = en._caption_surface("test line", (200, 220, 255))
    w, h = surf.get_size()
    assert surf.get_at((0, 0))[3] == 0
    assert surf.get_at((w - 1, 0))[3] == 0
    assert surf.get_at((0, h - 1))[3] == 0
    assert surf.get_at((w - 1, h - 1))[3] == 0
    # The glyphs themselves are drawn (some opaque-ish pixels exist).
    assert any(surf.get_at((x, y))[3] > 0
               for x in range(2, w - 2, 3)
               for y in range(2, h - 2, 3))


def test_caption_surface_is_cached():
    g = Game(headless=True, seed=7)
    a = en._caption_surface("same line", (10, 200, 100))
    b = en._caption_surface("same line", (10, 200, 100))
    assert a is b  # lazy cache: no per-frame surface creation


def test_taunt_renders_headless():
    g = Game(headless=True, seed=7)
    e = en.spawn_enemy(g, "stalker", (500.0, 300.0))
    e.taunt_line = "you again?"
    e.taunt_left = 1.0
    g.render()  # normal caption path
    e.taunt_left = config.TAUNT_TIME + 0.5  # held boss-style line
    g.render()
    e.taunt_left = 0.0  # expired: nothing draws, no crash
    g.render()


def test_reset_taunt_cache_clears():
    g = Game(headless=True, seed=7)
    en._caption_surface("cache me", (10, 200, 100))
    assert en._TAUNT_CACHE
    en.reset_taunt_cache()
    assert not en._TAUNT_CACHE


def test_leader_marker_ties_caption_to_speaker(monkeypatch):
    """The marker endpoint lands on the speaker's head, not a fixed
    offset under the text — the tie survives clamping and movement."""
    g = Game(headless=True, seed=7)
    e = en.spawn_enemy(g, "stalker", (500.0, 300.0))
    e.taunt_line = "talk to me"
    e.taunt_left = config.TAUNT_TIME / 2
    screen = pygame.Surface((config.WINDOW_WIDTH, config.WINDOW_HEIGHT))
    calls = []
    real = pygame.draw.line

    def spy(s, col, p1, p2, width=1):
        calls.append((tuple(p1), tuple(p2)))
        return real(s, col, p1, p2, width)

    monkeypatch.setattr(pygame.draw, "line", spy)
    en._render_taunts(g, screen, 0, 0)
    ex, ey = 500, int(300 - e.radius - 3)
    assert any(abs(p2[0] - ex) <= 1 and abs(p2[1] - ey) <= 1
               for _, p2 in calls)