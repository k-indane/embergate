"""Floating text, particles, beams, rings.

Juice lives here; the polish unit fleshes out emitters. Combat and the
attack executor call this API, so it stays stable. Particles use the game
RNG when one is provided, keeping headless runs deterministic.
"""

import math
import random

import pygame

from .. import config, theme


class FX:
    def __init__(self, rng=None, max_particles: int = 512):
        self.rng = rng
        self.max_particles = max_particles
        self.texts: list = []
        self.particles: list = []
        self.beams: list = []
        self.rings: list = []
        self.ghosts: list = []
        self._font = None

    def _rand(self):
        return self.rng if self.rng is not None else random

    def _font_obj(self):
        if self._font is None:
            pygame.font.init()
            self._font = pygame.font.Font(None, 20)
        return self._font

    def float_text(self, pos, text, color):
        self.texts.append({
            "pos": (float(pos[0]), float(pos[1])),
            "text": text,
            "color": color,
            "age": 0.0,
            "life": 0.5,
        })

    def burst(self, pos, color, count, life=0.25, speed_lo=120.0, speed_hi=260.0):
        rand = self._rand()
        for _ in range(count):
            if len(self.particles) >= self.max_particles:
                del self.particles[0]
            ang = rand.uniform(0.0, 2.0 * math.pi)
            spd = rand.uniform(speed_lo, speed_hi)
            self.particles.append({
                "pos": [float(pos[0]), float(pos[1])],
                "vel": [math.cos(ang) * spd, math.sin(ang) * spd],
                "age": 0.0,
                "life": life,
                "color": color,
            })

    def chain(self, points, color=(190, 150, 255), life=0.12):
        self.beams.append({
            "points": [(float(p[0]), float(p[1])) for p in points],
            "color": color,
            "age": 0.0,
            "life": life,
        })

    def ring(self, pos, radius, color, life=0.3):
        self.rings.append({
            "pos": (float(pos[0]), float(pos[1])),
            "radius": radius,
            "color": color,
            "age": 0.0,
            "life": life,
        })

    def ghost(self, pos, color, radius, life=0.25, alpha=0.45):
        """Dodge afterimage (§8.3): a stationary fade-out circle."""
        self.ghosts.append({
            "pos": (float(pos[0]), float(pos[1])),
            "color": color,
            "radius": int(radius),
            "age": 0.0,
            "life": life,
            "alpha": alpha,
        })

    def muzzle_flash(self, pos, angle):
        tip = (
            pos[0] + math.cos(angle) * 18.0,
            pos[1] + math.sin(angle) * 18.0,
        )
        self.burst(tip, (160, 235, 255), 6, life=0.12,
                   speed_lo=200.0, speed_hi=300.0)

    def update(self, dt):
        for t in self.texts:
            t["age"] += dt
        self.texts = [t for t in self.texts if t["age"] < t["life"]]
        for pt in self.particles:
            pt["age"] += dt
            pt["pos"][0] += pt["vel"][0] * dt
            pt["pos"][1] += pt["vel"][1] * dt
            # Drag 0.9 per 60 Hz tick (§8.3); logic runs at a fixed step.
            pt["vel"][0] *= 0.9
            pt["vel"][1] *= 0.9
        self.particles = [pt for pt in self.particles if pt["age"] < pt["life"]]
        for b in self.beams:
            b["age"] += dt
        self.beams = [b for b in self.beams if b["age"] < b["life"]]
        for r in self.rings:
            r["age"] += dt
        self.rings = [r for r in self.rings if r["age"] < r["life"]]
        for gh in self.ghosts:
            gh["age"] += dt
        self.ghosts = [gh for gh in self.ghosts if gh["age"] < gh["life"]]

    def render(self, screen, offset):
        ox, oy = offset
        font = self._font_obj()
        for t in self.texts:
            rise = 40.0 * (t["age"] / t["life"])
            surf = font.render(t["text"], True, t["color"])
            rect = surf.get_rect(
                center=(int(t["pos"][0]) + ox, int(t["pos"][1] - rise) + oy)
            )
            # dark shadow copy keeps floats readable over trails/floor
            shadow = font.render(t["text"], True, (8, 10, 14))
            screen.blit(shadow, (rect.x + 1, rect.y + 1))
            screen.blit(surf, rect)
        for b in self.beams:
            pts = [(int(p[0]) + ox, int(p[1]) + oy) for p in b["points"]]
            if len(pts) >= 2:
                # additive read: dim wide halo under the bright core
                pygame.draw.lines(screen, theme.dim(b["color"], 0.35),
                                  False, pts, 4)
                pygame.draw.lines(screen, b["color"], False, pts, 2)
        for r in self.rings:
            k = r["age"] / r["life"]
            radius = max(2, int(r["radius"] * (0.5 + 0.5 * k)))
            pygame.draw.circle(
                screen, r["color"],
                (int(r["pos"][0]) + ox, int(r["pos"][1]) + oy), radius, 2,
            )
        floor = config.FLOOR_COLOR
        for gh in self.ghosts:
            a = gh["alpha"] * max(0.0, 1.0 - gh["age"] / gh["life"])
            col = tuple(int(floor[i] + (gh["color"][i] - floor[i]) * a)
                        for i in range(3))
            pygame.draw.circle(
                screen, col,
                (int(gh["pos"][0]) + ox, int(gh["pos"][1]) + oy),
                gh["radius"],
            )
        for pt in self.particles:
            pygame.draw.circle(
                screen, pt["color"],
                (int(pt["pos"][0]) + ox, int(pt["pos"][1]) + oy), 2,
            )