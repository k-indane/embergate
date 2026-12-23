"""End-screen backdrop: the baked ember-dusk scene replaces the flat
black fill (operator ask 2026-12-23 — the death screen should not be
black and dull)."""

from game import config
from game.core import Game
from game.systems import ui


def test_end_background_dusk_scene():
    """Opaque, baked once, cached like the other overlays; steel sky
    above, ember warmth rising toward the horizon."""
    g = Game(headless=True, seed=7)  # pygame init; resets the caches
    bg = ui._end_background()
    assert ui._end_background() is bg          # baked once, cached
    w, h = config.WINDOW_WIDTH, config.WINDOW_HEIGHT
    assert bg.get_size() == (w, h)
    top = bg.get_at((w // 2, 8))
    low = bg.get_at((w // 2, h - 8))
    assert low[0] > top[0]          # red rises toward the ember horizon
    # Sparks/glow exist in the lower half: warm pixels, not bare sky.
    warm = sum(1 for y in range(h // 2, h, 7)
               for x in range(0, w, 7)
               if bg.get_at((x, y))[0] > 60)
    assert warm > 0