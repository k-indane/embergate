"""Atmosphere layer (spec §6 layer 5): rain, steam, cables, vignette.

Deterministic: every element is a pure function of elapsed game time
and its index — no RNG, no per-frame surface allocation. Rain uses dim
solid colors (no alpha surfaces); the steam puff and the vignette are
pre-rendered once and blitted with set_alpha, keeping the layer at a
few dozen primitives per frame (60 FPS locked).
"""

import math

import pygame

from .. import config, theme


class Atmosphere:
    RAIN_COUNT = 44

    def __init__(self):
        self._puff = None
        self._vignette = None

    def reset_cache(self):
        """Surfaces go stale across a pygame.quit()/init() cycle."""
        self._puff = None
        self._vignette = None

    # --- pre-rendered layers ------------------------------------------------

    def _puff_surface(self):
        if self._puff is None:
            s = pygame.Surface((56, 56), pygame.SRCALPHA)
            for r, a in ((26, 8), (20, 12), (14, 16), (8, 20)):
                pygame.draw.circle(s, (206, 224, 238, a), (28, 28), r)
            self._puff = s
        return self._puff

    def _vignette_surface(self):
        if self._vignette is None:
            w, h = config.WINDOW_WIDTH, config.WINDOW_HEIGHT
            s = pygame.Surface((w, h), pygame.SRCALPHA)
            for i in range(14):  # darkening toward the frame
                a = int(30 * (1.0 - i / 14.0)) + 2
                pygame.draw.rect(s, (6, 8, 12, a),
                                 (i * 3, i * 3, w - 2 * i * 3, h - 2 * i * 3),
                                 3)
            for cx, cy in ((0, 0), (w, 0), (0, h), (w, h)):  # corners
                for r in range(5):
                    pygame.draw.circle(s, (6, 8, 12, 9), (cx, cy), 96 - r * 18)
            self._vignette = s
        return self._vignette

    # --- per-frame -----------------------------------------------------------

    def draw(self, screen, ox, oy, t, scene):
        self._draw_cables(screen, ox, oy, t, scene)
        self._draw_steam(screen, ox, oy, t, scene)
        self._draw_rain(screen, ox, oy, t)
        screen.blit(self._vignette_surface(), (0, 0))

    def _draw_cables(self, screen, ox, oy, t, scene):
        """Sagging corner power cables with a slow sway (spec §2)."""
        for p1, p2, sag, phase in scene.cables:
            sway = math.sin(t * 0.9 + phase) * 2.0
            mid = ((p1[0] + p2[0]) / 2 + sway,
                   (p1[1] + p2[1]) / 2 + sag + sway * 0.5)
            pts = []
            for i in range(9):
                u = i / 8.0
                iu = 1.0 - u
                bx = iu * iu * p1[0] + 2 * u * iu * mid[0] + u * u * p2[0]
                by = iu * iu * p1[1] + 2 * u * iu * mid[1] + u * u * p2[1]
                pts.append((int(bx) + ox, int(by) + oy))
            pygame.draw.lines(screen, (14, 16, 20), False, pts, 2)
            pygame.draw.lines(screen, (36, 41, 48), False, pts, 1)

    def _draw_steam(self, screen, ox, oy, t, scene):
        """Floor steam wisps rising from the vent grates."""
        puff = self._puff_surface()
        for i, (vx, vy) in enumerate(scene.vents):
            cycle = (t * 0.22 + i * 0.31) % 1.0
            alpha = int(44 * math.sin(math.pi * cycle))
            if alpha <= 1:
                continue
            x = vx + math.sin(t * 1.1 + i * 2.3) * 5 - 28 + ox
            y = vy - cycle * 30 - 28 + oy
            puff.set_alpha(max(0, min(255, alpha)))
            screen.blit(puff, (int(x), int(y)))
        puff.set_alpha(255)

    def _draw_rain(self, screen, ox, oy, t):
        """Diagonal rain streaks over the walkable asphalt only."""
        l, tp, r, b = config.PLAY_LEFT, config.PLAY_TOP, \
            config.PLAY_RIGHT, config.PLAY_BOTTOM
        pw = r - l
        ph = b - tp
        for i in range(self.RAIN_COUNT):
            lane = l + (i * 173.73) % pw
            speed = 480 + (i * 53) % 220
            y = tp + (i * 91.7 + t * speed) % (ph + 60) - 30
            x = l + ((lane + (y - tp) * 0.18 - l) % pw)
            length = 9 + (i % 3) * 3
            col = (52, 64, 78) if i % 3 else (74, 90, 106)
            pygame.draw.line(screen, col,
                             (int(x) + ox, int(y) + oy),
                             (int(x - length * 0.35) + ox,
                              int(y + length) + oy), 1)