"""Pickups: coins, hearts, and the Ember Cache runes (§7.3).

Coins sit still until the player enters the magnet radius, then lock on
and home toward the player's CURRENT position, accelerating until
collected, so pickup is guaranteed even if the player runs off; the coin
spins as it flies. Hearts heal. A rune picks instantly on contact; the
wave director turns the pick into the door sequence (§7.4).
"""

import math

import pygame

from .. import audio, config, theme
from ..mathx import vadd, vdist, vlength, vsub, vscale, vunit

COIN_COLOR = (255, 215, 0)  # #FFD700 (§8.3 coin sparkle)
HEART_COLOR = (255, 64, 84)  # crimson nano-med
RUNE_COLORS = {
    "edge": (255, 214, 130),
    "haste": (140, 228, 255),
    "timing": (182, 124, 255),
}


class Coin:
    __slots__ = ("pos", "vel", "value", "alive", "homing", "spin")

    def __init__(self, pos, value):
        self.pos = (float(pos[0]), float(pos[1]))
        self.vel = (0.0, 0.0)
        self.value = value
        self.alive = True
        self.homing = False   # magnet triggered; now chases the player
        self.spin = 0.0       # rotation phase for the pickup fly-home


class Heart:
    __slots__ = ("pos", "alive")

    def __init__(self, pos):
        self.pos = (float(pos[0]), float(pos[1]))
        self.alive = True


class Rune:
    __slots__ = ("pos", "key", "state_t", "picked", "fading", "alive")

    def __init__(self, pos, key):
        self.pos = (float(pos[0]), float(pos[1]))
        self.key = key
        self.state_t = 0.0
        self.picked = False
        self.fading = False
        self.alive = True


def drop_coins(game, pos, count, value):
    """Scatter `count` coins of `value` around a corpse (§7.3)."""
    for _ in range(count):
        off = (game.rng.uniform(-config.COIN_SCATTER, config.COIN_SCATTER),
               game.rng.uniform(-config.COIN_SCATTER, config.COIN_SCATTER))
        spot = game.arena.resolve(vadd(pos, off), 4.0)
        game.pickups.append(Coin(spot, value))


def pick_rune(game, rune):
    """Instant pick (§7.3): glow this rune, fade the others, and start
    the door sequence through the wave director."""
    rune.picked = True
    rune.state_t = 0.0
    game.runes[rune.key] = True
    for pk in game.pickups:
        if isinstance(pk, Rune) and pk is not rune and not pk.picked:
            pk.fading = True
            pk.state_t = 0.0
    game.fx.ring(rune.pos, 34.0, RUNE_COLORS[rune.key], life=0.3)
    audio.play("rune")
    game.waves.on_rune_picked()


def update_pickups(game, dt):
    p = game.player
    for pk in list(game.pickups):
        if isinstance(pk, Coin):
            d = vdist(pk.pos, p.pos)
            if not pk.homing and d <= config.COIN_MAGNET_RADIUS and d > 0.001:
                pk.homing = True
            if pk.homing and d > 0.001:
                # Home on the player's CURRENT position and keep chasing
                # until collected, so moving away can never shake a coin
                # that was already close enough to pick up.
                pk.vel = vadd(pk.vel,
                              vscale(vunit(vsub(p.pos, pk.pos)),
                                     config.COIN_ACCEL * dt))
                speed = vlength(pk.vel)
                if speed > config.COIN_HOMING_SPEED:
                    pk.vel = vscale(vunit(pk.vel), config.COIN_HOMING_SPEED)
                pk.pos = vadd(pk.pos, vscale(pk.vel, dt))
                pk.spin += config.COIN_SPIN_SPEED * dt
            if vdist(pk.pos, p.pos) <= config.COIN_PICKUP_RADIUS:
                pk.alive = False
                game.stats["coins"] += pk.value
                game.fx.burst(pk.pos, COIN_COLOR, 4, life=0.3)
                audio.play("coin")
        elif isinstance(pk, Heart):
            if vdist(pk.pos, p.pos) <= config.COIN_PICKUP_RADIUS:
                pk.alive = False
                p.hp = min(float(config.PLAYER_HP), p.hp + config.HEART_HP)
                game.fx.burst(pk.pos, HEART_COLOR, 8, life=0.3)
                audio.play("heart")
        elif isinstance(pk, Rune):
            pk.state_t += dt
            if pk.picked:
                if pk.state_t >= config.RUNE_GLOW_TIME:
                    pk.alive = False
            elif pk.fading:
                if pk.state_t >= config.RUNE_FADE_TIME:
                    pk.alive = False
            elif p.alive and vdist(pk.pos, p.pos) <= config.RUNE_PICKUP_RADIUS:
                pick_rune(game, pk)
    game.pickups = [pk for pk in game.pickups if pk.alive]


def render(game, screen, offset):
    """Coins, hearts, and runes on the floor layer (§9), Night City
    restyle: gold coins with glint, crimson nano-med hearts, neon data
    shards. Pickup radii and logic are unchanged."""
    ox, oy = offset
    for pk in game.pickups:
        x = int(pk.pos[0]) + ox
        y = int(pk.pos[1]) + oy
        if isinstance(pk, Coin):
            # A coin in flight spins: its body width oscillates, reading
            # as a coin turning on its vertical axis (§8.3 sparkle).
            spin = abs(math.cos(pk.spin)) if pk.homing else 1.0
            rx_d = max(1, int(6 * spin))
            rx_g = max(1, int(5 * spin))
            pygame.draw.circle(screen, theme.dim(COIN_COLOR, 0.25), (x, y), 8, 1)
            pygame.draw.ellipse(screen, (120, 92, 10),
                                (x - rx_d, y - 6, rx_d * 2, 12))
            pygame.draw.ellipse(screen, COIN_COLOR,
                                (x - rx_g, y - 5, rx_g * 2, 10))
            pygame.draw.circle(screen, (255, 244, 180), (x - 1, y - 1), 2)
        elif isinstance(pk, Heart):
            pygame.draw.circle(screen, theme.dim(HEART_COLOR, 0.28), (x, y), 11, 1)
            pygame.draw.circle(screen, HEART_COLOR, (x - 3, y - 2), 5)
            pygame.draw.circle(screen, HEART_COLOR, (x + 3, y - 2), 5)
            pygame.draw.polygon(screen, HEART_COLOR,
                                [(x - 8, y), (x + 8, y), (x, y + 9)])
            pygame.draw.line(screen, (250, 240, 244), (x, y - 3), (x, y + 2), 2)
            pygame.draw.line(screen, (250, 240, 244), (x - 2, y - 1),
                             (x + 2, y - 1), 2)
        elif isinstance(pk, Rune):
            color = RUNE_COLORS[pk.key]
            if pk.picked:
                r = int(12 + 10 * (pk.state_t / config.RUNE_GLOW_TIME))
                pygame.draw.circle(screen, color, (x, y), r, 2)
            elif pk.fading:
                k = max(0.0, 1.0 - pk.state_t / config.RUNE_FADE_TIME)
                pygame.draw.circle(screen, tuple(int(c * k) for c in color),
                                   (x, y), max(2, int(10 * k)), 2)
            else:
                pulse = 1.0 + 0.15 * math.sin(game.stats["time"] * 4.0)
                r = max(4, int(9 * pulse))
                # Pseudo-glow halo: concentric dimmed rings (§9 readability)
                pygame.draw.circle(screen, tuple(int(c * 0.35) for c in color),
                                   (x, y), r + 8, 1)
                pygame.draw.circle(screen, tuple(int(c * 0.65) for c in color),
                                   (x, y), r + 4, 1)
                # neon data shard: diamond with a bright inner facet
                hw = max(3, int(r * 0.68))
                pygame.draw.polygon(screen, color,
                                    [(x, y - r), (x + hw, y), (x, y + r),
                                     (x - hw, y)])
                ihw = max(1, hw // 2)
                ir = max(2, r // 2)
                pygame.draw.polygon(screen, theme.lighten(color, 0.55),
                                    [(x, y - ir), (x + ihw, y), (x, y + ir),
                                     (x - ihw, y)])
                pygame.draw.circle(screen, (250, 250, 252), (x, y), 1)