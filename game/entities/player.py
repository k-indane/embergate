"""Player entity: movement, mouse aim, dodge with i-frames, mercy, knockback,
weapon and attack routing.

GAME_DESIGN.md §3. The attack timeline itself lives in weapons.py
(AttackExecutor); the player owns input routing, locomotion, and the
defensive timers.
"""

import math

import pygame

from .. import audio, config, theme
from ..mathx import Vec2, angle_to, clamp_len, vadd, vlength, vscale, vunit
from .weapons import AttackExecutor


class Player:
    def __init__(self, pos: Vec2 = config.PLAYER_START, game=None):
        self.game = game
        self.pos: Vec2 = (float(pos[0]), float(pos[1]))
        self.vel: Vec2 = (0.0, 0.0)  # locomotion velocity (accel, friction, dodge)
        self.kb: Vec2 = (0.0, 0.0)  # knockback residual, decays at 600 px/s²
        self.hp: float = float(config.PLAYER_HP)
        self.radius: float = config.PLAYER_RADIUS
        self.aim: float = 0.0  # radians toward the mouse; updated every tick
        self.alive: bool = True
        self.weapon_index: int = 0
        self.move_mult: float = 1.0  # set by the attack executor per phase
        self.lunge_vel: Vec2 | None = None  # committed attack movement
        self.atk = AttackExecutor(self, game)

        # Dodge (§3.2)
        self.dodging: bool = False
        self.dodge_t: float = 0.0
        self.ghost_t: float = 0.0  # afterimage emission accumulator (§8.3)
        self.dodge_dir: Vec2 = (1.0, 0.0)
        self.dodge_cd: float = 0.0
        self.buffered_attack: str | None = None

        # Defensive timers
        self.mercy_t: float = 0.0
        self.riposte_t: float = 0.0  # riposte buff remaining time

    @property
    def iframes_active(self) -> bool:
        return self.dodging or self.mercy_t > 0.0

    def _rune(self, key: str) -> bool:
        return bool(self.game is not None and self.game.runes.get(key, False))

    def _max_speed(self) -> float:
        mult = config.RUNE_HASTE_MOVE_MULT if self._rune("haste") else 1.0
        return config.PLAYER_MAX_SPEED * mult

    def _dodge_speed(self) -> float:
        mult = config.RUNE_HASTE_DODGE_MULT if self._rune("haste") else 1.0
        return config.DODGE_SPEED * mult

    def _dodge_cooldown(self) -> float:
        if self._rune("timing"):
            return config.DODGE_COOLDOWN_TIMING_RUNE
        return config.DODGE_COOLDOWN

    def update(self, dt: float, move_input: Vec2, mouse_pos: Vec2,
               arena) -> None:
        self.aim = angle_to(self.pos, mouse_pos)

        if self.mercy_t > 0.0:
            self.mercy_t = max(0.0, self.mercy_t - dt)
        if self.riposte_t > 0.0:
            self.riposte_t = max(0.0, self.riposte_t - dt)
        # Dodge cooldown ticks in every state except mid-dodge; it starts
        # at dodge end or at the cancel tick (§3.2).
        if not self.dodging and self.dodge_cd > 0.0:
            self.dodge_cd = max(0.0, self.dodge_cd - dt)

        # Knockback decay (§3.1).
        klen = vlength(self.kb)
        if klen > 0.0:
            shrink = max(0.0, klen - config.PLAYER_KB_DECAY * dt)
            self.kb = vscale(vunit(self.kb), shrink) if shrink > 0.0 else (0.0, 0.0)

        if self.dodging:
            self.dodge_t += dt
            self.vel = vscale(self.dodge_dir, self._dodge_speed())
            # Afterimage ghost every 0.03 s (§8.3)
            self.ghost_t += dt
            if self.ghost_t >= config.DODGE_GHOST_INTERVAL:
                self.ghost_t = 0.0
                if self.game is not None:
                    self.game.fx.ghost(self.pos, config.DODGE_COLOR,
                                       radius=int(self.radius))
            if self.dodge_t >= config.DODGE_DURATION:
                self.dodging = False
                self.dodge_cd = self._dodge_cooldown()
                # Buffered attack input fires at dodge end (§3.2).
                if self.buffered_attack is not None:
                    kind = self.buffered_attack
                    self.buffered_attack = None
                    self.atk.press(kind)
        elif self.lunge_vel is not None:
            # Committed attack movement: input steering suspended (§4.2).
            self.vel = self.lunge_vel
        else:
            if vlength(move_input) > 0.0:
                mv = vunit(move_input)
                self.vel = clamp_len(
                    vadd(self.vel,
                         vscale(mv, config.PLAYER_ACCEL * self.move_mult * dt)),
                    self._max_speed() * self.move_mult,
                )
            else:
                speed = max(0.0, vlength(self.vel) - config.PLAYER_FRICTION * dt)
                self.vel = vscale(vunit(self.vel), speed) if speed > 0.0 else (0.0, 0.0)

        self.pos = arena.resolve(
            vadd(self.pos, vscale(vadd(self.vel, self.kb), dt)), self.radius
        )

    def try_dodge(self, move_input: Vec2) -> bool:
        """Start a dodge. Direction is the move input, else the aim vector."""
        if self.dodging or self.dodge_cd > 0.0:
            return False
        if vlength(move_input) > 0.0:
            self.dodge_dir = vunit(move_input)
        else:
            self.dodge_dir = (math.cos(self.aim), math.sin(self.aim))
        self.dodging = True
        self.dodge_t = 0.0
        self.ghost_t = 0.0
        self.buffered_attack = None
        self.atk.on_dodge_start()
        audio.play("dodge")
        if self.game is not None:
            self.game.stats["dodges"] += 1
        return True

    def press_attack(self, kind: str) -> str:
        """Route an attack input (light, heavy, ability) against dodge rules.

        Returns 'buffered' when the input lands in the first 0.12 s of a
        dodge (it fires at dodge end), 'cancelled' when it ends the dodge
        early after that window (i-frames end, cooldown starts at the cancel
        tick), or 'free' when there is no dodge interaction.
        """
        if self.dodging:
            if self.dodge_t <= config.DODGE_BUFFER_WINDOW:
                self.buffered_attack = kind
                return "buffered"
            self.dodging = False
            self.dodge_cd = self._dodge_cooldown()
            self.atk.on_dodge_start()
            self.atk.press(kind)
            return "cancelled"
        self.atk.press(kind)
        return "free"

    def hurt(self, amount: float, kb_dir: Vec2 | None = None,
             kb_impulse: float | None = None) -> float:
        """Apply damage. Returns the damage actually dealt.

        Zero during dodge i-frames or mercy i-frames (§3.1, §3.2). Mercy
        never stacks with dodge: a hit during dodge i-frames is simply
        absorbed.
        """
        if not self.alive or self.iframes_active:
            return 0.0
        dealt = min(float(amount), self.hp)
        self.hp -= dealt
        self.mercy_t = config.PLAYER_MERCY_IFRAMES
        impulse = config.PLAYER_KB_IMPULSE if kb_impulse is None else kb_impulse
        if kb_dir is not None and vlength(kb_dir) > 0.0:
            self.kb = vadd(self.kb, vscale(vunit(kb_dir), impulse))
        if self.hp <= 0.0:
            self.hp = 0.0
            self.alive = False
        return dealt


def render(game, screen, offset):
    """Edgerunner (spec §4): top-down mercenary in an amber-gold armored
    street jacket (#E8A838) with a directional weapon and the sharp thin
    red laser sightline (#FF3636) to the cursor. Pure presentation — the
    hitbox (config.PLAYER_RADIUS), movement, and controls are unchanged.
    """
    p = game.player
    ox, oy = offset
    x = int(p.pos[0]) + ox
    y = int(p.pos[1]) + oy
    r = int(p.radius)
    ca, sa = math.cos(p.aim), math.sin(p.aim)
    pa, pb = -sa, ca  # perpendicular to aim

    # ground shadow
    pygame.draw.ellipse(screen, theme.SHADOW,
                        (x - r, y - r + 5, 2 * r, 2 * r - 4))
    # riposte buff aura (perfect dodge window)
    if p.riposte_t > 0.0:
        theme.glow(screen, (x, y), r + 1, theme.GOLD_BRIGHT, rings=2, step=3)

    # body: dodge reads cyan, mercy blinks white, else the amber jacket
    if p.dodging:
        body = config.DODGE_COLOR
    elif p.mercy_t > 0.0 and (game.ticks // 4) % 2 == 0:
        body = (246, 249, 253)
    else:
        body = config.PLAYER_COLOR
    pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 1)
    pygame.draw.circle(screen, body, (x, y), r)
    # chest plate + back pack oriented along the aim
    cx0, cy0 = x + ca * r * 0.3, y + sa * r * 0.3
    plate = theme.mix(body, (0, 0, 0), 0.30)
    pygame.draw.polygon(screen, plate, [
        (cx0 + pa * 5, cy0 + pb * 5),
        (cx0 + ca * 5, cy0 + sa * 5),
        (cx0 - pa * 5, cy0 - pb * 5),
        (cx0 - ca * 4, cy0 - sa * 4),
    ])
    bx0, by0 = x - ca * r * 0.5, y - sa * r * 0.5
    pygame.draw.polygon(screen, theme.mix(body, (0, 0, 0), 0.45), [
        (bx0 + pa * 4, by0 + pb * 4),
        (bx0 - pa * 4, by0 - pb * 4),
        (bx0 - pa * 4 - ca * 4, by0 - pb * 4 - sa * 4),
        (bx0 + pa * 4 - ca * 4, by0 + pb * 4 - sa * 4),
    ])
    # shoulder pads
    for sgn in (1, -1):
        sx = x + pa * sgn * r * 0.72 + ca * r * 0.1
        sy = y + pb * sgn * r * 0.72 + sa * r * 0.1
        pygame.draw.circle(screen, theme.OUTLINE, (int(sx), int(sy)),
                           int(r * 0.42) + 1)
        pygame.draw.circle(screen, theme.mix(body, (0, 0, 0), 0.32),
                           (int(sx), int(sy)), int(r * 0.42))
    # helmet + cyan visor facing the aim
    hx, hy = x + ca * r * 0.18, y + sa * r * 0.18
    pygame.draw.circle(screen, (28, 32, 38), (int(hx), int(hy)),
                       int(r * 0.55))
    vx, vy = int(x + ca * r * 0.45), int(y + sa * r * 0.45)
    pygame.draw.circle(screen, theme.NEON_CYAN, (vx, vy), 2)
    theme.glow(screen, (vx, vy), 2, theme.NEON_CYAN, rings=1, step=2)
    # directional weapon
    w0 = (x + ca * (r - 6), y + sa * (r - 6))
    w1 = (x + ca * (r + 10), y + sa * (r + 10))
    pygame.draw.line(screen, (24, 26, 31), w0, w1, 4)
    pygame.draw.line(screen, (74, 80, 88),
                     (w0[0] + pa, w0[1] + pb), (w1[0] + pa, w1[1] + pb), 1)

    # laser sightline: sharp thin glowing red from muzzle to cursor (§4)
    mx, my = game.input.mouse
    target = (mx + ox, my + oy)
    muzzle = (x + ca * (r + 10), y + sa * (r + 10))
    pygame.draw.line(screen, theme.dim(config.AIM_COLOR, 0.30),
                     muzzle, target, 3)
    pygame.draw.line(screen, config.AIM_COLOR, muzzle, target, 1)
    theme.glow(screen, (int(muzzle[0]), int(muzzle[1])), 2,
               config.AIM_COLOR, rings=1, step=2)
    # impact reticle at the cursor (the ring is the aim cue)
    pygame.draw.circle(screen, config.AIM_COLOR,
                       (int(target[0]), int(target[1])), 6, 1)
    pygame.draw.circle(screen, config.AIM_COLOR,
                       (int(target[0]), int(target[1])), 1)