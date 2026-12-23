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
from ..systems import events as events_mod
from ..systems import flames
from .weapons import AttackExecutor


class Player:
    def __init__(self, pos: Vec2 = config.PLAYER_START, game=None):
        self.game = game
        self.pos: Vec2 = (float(pos[0]), float(pos[1]))
        self.vel: Vec2 = (0.0, 0.0)  # locomotion velocity (accel, friction, dodge)
        self.kb: Vec2 = (0.0, 0.0)  # knockback residual, decays at 600 px/s²
        self.hp: float = float(self._setting("player_hp", config.PLAYER_HP))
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
        # Dash charges (Ember & Flame addendum): 1 base; FLEETFOOT (a
        # crafted flame) raises the max to 2 — the second charge is the
        # "dash twice" the operator asked for. Charges refill when the
        # cooldown completes; the base game is unchanged (max 1 behaves
        # exactly like the old dodge_cd gate).
        self.dodge_charges: int = self.max_dodge_charges

        # Timed buffs from crafted flames (registry handlers write these;
        # nothing here knows which flame fired).
        self.speed_buff_t: float = 0.0    # move-speed burst remaining
        self.speed_buff_mult: float = 1.0
        self.dodge_boost_t: float = 0.0   # dodge-speed boost remaining
        self.dodge_boost_mult: float = 1.0

        # Defensive timers
        self.mercy_t: float = 0.0
        self.riposte_t: float = 0.0  # riposte buff remaining time

    @property
    def iframes_active(self) -> bool:
        return self.dodging or self.mercy_t > 0.0

    @property
    def max_dodge_charges(self) -> int:
        """Dash charges available: 1 base, plus the passive bonus from
        owned flames (fleetfoot). Read off the registry, not an if-chain."""
        return 1 + flames.dodge_charge_bonus(self.game)

    @property
    def max_hp(self) -> float:
        """Settings-driven maximum health (HUD bar, heart cap) plus any
        run-long shop bonus (ASH PLATING)."""
        bonus = 0.0
        if self.game is not None:
            bonus = float(getattr(self.game, "bonus_max_hp", 0.0) or 0.0)
        return float(self._setting("player_hp", config.PLAYER_HP)) + bonus

    def _setting(self, key: str, fallback: float) -> float:
        """One settings field from the run snapshot; fallback when unset."""
        s = getattr(self.game, "settings", None) if self.game is not None \
            else None
        if s is None:
            return float(fallback)
        return float(getattr(s, key, fallback))

    def _rune_level(self, key: str) -> int:
        """Rune stack level 0-3 (plan §1); a legacy True counts as 1."""
        if self.game is None:
            return 0
        return max(0, min(config.RUNE_STACK_CAP,
                          int(self.game.runes.get(key, 0) or 0)))

    def _rune(self, key: str) -> bool:
        return self._rune_level(key) > 0

    def apply_move_buff(self, mult: float, dur: float) -> None:
        """Timed move-speed buff (crafted flames: slipstream, head
        start). Last writer wins; the timer never shrinks."""
        self.speed_buff_mult = float(mult)
        self.speed_buff_t = max(self.speed_buff_t, float(dur))

    def _max_speed(self) -> float:
        lvl = self._rune_level("haste")
        mult = 1.0 + (config.RUNE_HASTE_MOVE_MULT - 1.0) * lvl
        if self.speed_buff_t > 0.0:
            mult *= self.speed_buff_mult
        return config.PLAYER_MAX_SPEED * mult * self._setting(
            "player_speed_mult", 1.0)

    def _dodge_speed(self) -> float:
        lvl = self._rune_level("haste")
        mult = 1.0 + (config.RUNE_HASTE_DODGE_MULT - 1.0) * lvl
        if self.dodge_boost_t > 0.0:
            mult *= self.dodge_boost_mult
        return config.DODGE_SPEED * mult

    def dodge_cooldown(self) -> float:
        lvl = self._rune_level("timing")
        if lvl <= 0:
            base = config.DODGE_COOLDOWN
        else:
            # Level 1 is the demo timing rune; each further level cuts
            # another step off the cooldown.
            base = config.DODGE_COOLDOWN_TIMING_RUNE \
                - (lvl - 1) * config.RUNE_TIMING_STEP
        return base * self._setting("dodge_cd_mult", 1.0)

    def update(self, dt: float, move_input: Vec2, mouse_pos: Vec2,
               arena) -> None:
        self.aim = angle_to(self.pos, mouse_pos)

        if self.mercy_t > 0.0:
            self.mercy_t = max(0.0, self.mercy_t - dt)
        if self.riposte_t > 0.0:
            self.riposte_t = max(0.0, self.riposte_t - dt)
        # Crafted-flame buff timers (slipstream/head start move burst;
        # velocity dodge boost).
        if self.speed_buff_t > 0.0:
            self.speed_buff_t = max(0.0, self.speed_buff_t - dt)
        if self.dodge_boost_t > 0.0:
            self.dodge_boost_t = max(0.0, self.dodge_boost_t - dt)
        # Dodge cooldown ticks in every state except mid-dodge; it starts
        # at dodge end or at the cancel tick (§3.2).
        if not self.dodging and self.dodge_cd > 0.0:
            self.dodge_cd = max(0.0, self.dodge_cd - dt)
        # Charge refill (Ember & Flame addendum): once the cooldown is
        # done, every charge is back. With the base max of 1 this is
        # exactly the old dodge_cd gate; fleetfoot refills to 2. The
        # unconditional form also self-heals a room swap or a mid-run
        # craft while the cooldown was already complete.
        if (not self.dodging and self.dodge_cd <= 0.0
                and self.dodge_charges < self.max_dodge_charges):
            self.dodge_charges = self.max_dodge_charges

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
                self.dodge_cd = self.dodge_cooldown()
                # Dodge ended: fire the seam (flames like feather step
                # shorten the cooldown they just started).
                if self.game is not None:
                    self.game.events.fire(events_mod.DODGE_END,
                                          player=self)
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
            vadd(self.pos, vscale(vadd(self.vel, self.kb), dt)), self.radius,
            allow_door_pass=True)

    def try_dodge(self, move_input: Vec2) -> bool:
        """Start a dodge. Direction is the move input, else the aim vector.

        Gated on available dash charges: 1 base, 2 with the fleetfoot
        flame (the cooldown completing refills them — see update())."""
        if self.dodging or self.dodge_charges <= 0:
            return False
        if vlength(move_input) > 0.0:
            self.dodge_dir = vunit(move_input)
        else:
            self.dodge_dir = (math.cos(self.aim), math.sin(self.aim))
        self.dodge_charges -= 1
        self.dodging = True
        self.dodge_t = 0.0
        self.ghost_t = 0.0
        self.buffered_attack = None
        self.atk.on_dodge_start()
        audio.play("dodge")
        if self.game is not None:
            self.game.stats["dodges"] += 1
            self.game.events.fire(events_mod.DASH_START, player=self)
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
            self.dodge_cd = self.dodge_cooldown()
            self.dodge_boost_t = 0.0  # the boost dies with the dodge
            # A cancel is a dodge end too: fire the seam after the
            # cooldown starts (flames may shorten it).
            if self.game is not None:
                self.game.events.fire(events_mod.DODGE_END, player=self)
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


# --- Held-weapon + attack-visual presentation constants --------------------
# Render-time only: none of these feed gameplay, hitboxes, or RNG. They
# size the per-weapon held items and the attack overlays so the art agrees
# with the hit shapes in config.WEAPONS (blade sector r62/66 arc 100/110,
# thrust 90x13, spin r84, dash lunge 160).

GUN_BODY = (24, 26, 31)     # carried over from the old generic weapon stick
GUN_HILIGHT = (74, 80, 88)
GUN_TIP = (128, 136, 146)   # brighter barrel tip: metal catch-light
BLADE_READY_TILT = 0.45     # rad off the aim: idle sword reads 'held ready'
BLADE_LEN = 34.0            # px of blade beyond the crossguard
BLADE_HW_BASE = 2.6         # blade half-width at the crossguard (rim adds 1)
BLADE_HW_TIP = 0.8          # blade half-width at the tip (~13:1 length:width)
GRIP_LEN = 8.0              # hand point -> crossguard along the blade angle
GUARD_SPAN = 8.0            # crossguard half-span: 5.4 px past the blade base
STAFF_ROD = (62, 68, 78)    # above floor value so the rod reads as an object
STAFF_TILT = 0.35           # rad off the aim: keeps the rod off the lane dashes
STAFF_LEN = 20.0            # rod length from the hand point
SPIN_SWEEPS = 1.5           # blade rotations across the heavy's active window
SPIN_SEGMENTS = 3           # rotating gold arc segments around the player
SPIN_ARC_SPAN = 0.9         # rad per arc segment


def _arc_points(cx, cy, radius, a0, a1, step=0.1):
    """Sampled arc polyline. Screen coords: +angle runs clockwise on screen."""
    n = max(2, int(abs(a1 - a0) / step) + 1)
    return [(cx + radius * math.cos(a0 + (a1 - a0) * i / n),
             cy + radius * math.sin(a0 + (a1 - a0) * i / n))
            for i in range(n + 1)]


def _swing_wedge(screen, x, y, radius, a0, a1, k):
    """Blade sector-hit swing: dim amber fill over the swept range plus a
    bright thin arc on the leading edge. k is active-phase progress; the
    alphas fade toward the end so the wedge never reads as a flat blob."""
    fade = max(0.0, 1.0 - k)
    if a1 - a0 > 0.02:
        pad = int(radius) + 2
        surf = pygame.Surface((2 * pad, 2 * pad), pygame.SRCALPHA)
        pts = [(pad, pad)] + _arc_points(pad, pad, radius, a0, a1)
        pygame.draw.polygon(surf, theme.AMBER + (int(56 * fade) + 8,), pts)
        screen.blit(surf, (int(x) - pad, int(y) - pad))
    # full swept-range bound, then a hotter leading edge
    pygame.draw.lines(screen, theme.dim(theme.GOLD_BRIGHT, 0.30 + 0.30 * fade),
                      False, _arc_points(x, y, radius, a0, a1), 1)
    pygame.draw.lines(screen, theme.dim(theme.GOLD_BRIGHT, 0.50 + 0.50 * fade),
                      False, _arc_points(x, y, radius, a1 - 0.45, a1), 2)


def _thrust_streak(screen, x, y, aim, k):
    """Blade thrust (rect hit): fading straight flash along the aim — dim
    halo quad at the hit's half-width plus a bright core line."""
    fade = max(0.0, 1.0 - k)
    length, hw = 90.0, 13.0
    ca, sa = math.cos(aim), math.sin(aim)
    px, py = -sa, ca
    pad = int(length + hw) + 2
    cx, cy = pad, pad
    surf = pygame.Surface((2 * pad, 2 * pad), pygame.SRCALPHA)
    pygame.draw.polygon(surf, theme.AMBER + (int(48 * fade) + 8,), [
        (cx + px * hw, cy + py * hw),
        (cx + ca * length + px * hw * 0.5, cy + sa * length + py * hw * 0.5),
        (cx + ca * length - px * hw * 0.5,
         cy + sa * length - py * hw * 0.5),
        (cx - px * hw, cy - py * hw),
    ])
    screen.blit(surf, (int(x) - pad, int(y) - pad))
    pygame.draw.line(
        screen, theme.dim(theme.GOLD_BRIGHT, 0.35 + 0.65 * fade),
        (x, y), (x + ca * length * 0.92, y + sa * length * 0.92), 3)


def _spin_arcs(screen, x, y, radius, rot):
    """Blade heavy (spin): faint full ring at the hit radius plus gold arc
    segments rotating around the player. rot comes from active progress.
    Gold/amber stays player-side; red is the enemy telegraph language."""
    pygame.draw.circle(screen, theme.dim(theme.GOLD_BRIGHT, 0.35),
                       (int(x), int(y)), int(radius), 1)
    for i in range(SPIN_SEGMENTS):
        a0 = rot + i * (2.0 * math.pi / SPIN_SEGMENTS)
        pygame.draw.lines(
            screen, theme.GOLD_BRIGHT, False,
            _arc_points(x, y, radius - 2.0, a0, a0 + SPIN_ARC_SPAN), 2)


def _dash_streak(screen, origin, pos):
    """Dash-slash travel streak: tapered bright line from the path origin
    to the player, dim halo under a gold core."""
    dx, dy = pos[0] - origin[0], pos[1] - origin[1]
    n = math.hypot(dx, dy)
    if n < 2.0:
        return
    px, py = -dy / n, dx / n
    pygame.draw.line(screen, theme.dim(theme.GOLD, 0.40), origin, pos, 5)
    pygame.draw.polygon(screen, theme.GOLD_BRIGHT, [
        (origin[0] + px, origin[1] + py),
        (pos[0] + px * 3.5, pos[1] + py * 3.5),
        (pos[0] - px * 3.5, pos[1] - py * 3.5),
        (origin[0] - px, origin[1] - py),
    ])


def _draw_gun(screen, x, y, r, ca, sa, pa, pb):
    """Repeater held weapon: compact handgun/SMG silhouette along the aim —
    dark body, top highlight line, brighter barrel tip, grip stub at hand.
    The dark body is near-floor-value, so it gets the same figure-ground
    OUTLINE rim as the player body or it vanishes into the asphalt."""
    b0 = (x + ca * (r - 4), y + sa * (r - 4))
    b1 = (x + ca * (r + 12), y + sa * (r + 12))
    gq = (x + ca * (r - 1), y + sa * (r - 1))
    gq1 = (gq[0] - pa * 5, gq[1] - pb * 5)
    pygame.draw.line(screen, theme.OUTLINE, b0, b1, 8)
    pygame.draw.line(screen, theme.OUTLINE, gq, gq1, 5)
    pygame.draw.line(screen, GUN_BODY, b0, b1, 6)
    pygame.draw.line(screen, GUN_BODY, gq, gq1, 3)
    pygame.draw.line(screen, GUN_HILIGHT,
                     (b0[0] + pa * 2, b0[1] + pb * 2),
                     (b1[0] + pa * 2, b1[1] + pb * 2), 1)
    pygame.draw.line(screen, GUN_TIP, b1,
                     (x + ca * (r + 17), y + sa * (r + 17)), 4)


def _draw_sword(screen, x, y, r, aim, blade_ang, forward=0.0):
    """Ember Blade held weapon: pommel + grip + wide crossguard + thin
    tapered blade at blade_ang (ready tilt / swing sweep / thrust). The
    guard overhangs the blade base 5.4 px per side and every landmark sits
    above floor value, or the whole sword reads as a stray hairline on the
    dark asphalt."""
    ca, sa = math.cos(aim), math.sin(aim)
    gx, gy = x + ca * (r - 4 + forward), y + sa * (r - 4 + forward)
    bc, bs = math.cos(blade_ang), math.sin(blade_ang)
    px, py = -bs, bc  # perpendicular to the blade
    guard = (gx + bc * GRIP_LEN, gy + bs * GRIP_LEN)
    # pommel dot just behind the hand, then the grip up to the crossguard
    pygame.draw.circle(screen, theme.lighten((70, 56, 44), 0.35),
                       (int(gx - bc * 2), int(gy - bs * 2)), 2)
    pygame.draw.line(screen, (70, 56, 44), (gx, gy), guard, 3)
    # crossguard: 16 px bar; the overhang past the blade base is the
    # landmark that makes the silhouette read as a sword
    pygame.draw.line(screen, theme.lighten(theme.STEEL_EDGE, 0.15),
                     (guard[0] + px * GUARD_SPAN, guard[1] + py * GUARD_SPAN),
                     (guard[0] - px * GUARD_SPAN, guard[1] - py * GUARD_SPAN),
                     4)
    tip = (guard[0] + bc * BLADE_LEN, guard[1] + bs * BLADE_LEN)
    hb, ht = BLADE_HW_BASE, BLADE_HW_TIP
    # 1 px dark rim under the fill: same figure-ground treatment as _draw_gun
    pygame.draw.polygon(screen, theme.OUTLINE, [
        (guard[0] + px * (hb + 1.0), guard[1] + py * (hb + 1.0)),
        (tip[0] + px * (ht + 1.0), tip[1] + py * (ht + 1.0)),
        (tip[0] - px * (ht + 1.0), tip[1] - py * (ht + 1.0)),
        (guard[0] - px * (hb + 1.0), guard[1] - py * (hb + 1.0)),
    ])
    pygame.draw.polygon(screen, theme.lighten(theme.STEEL_EDGE, 0.40), [
        (guard[0] + px * hb, guard[1] + py * hb),
        (tip[0] + px * ht, tip[1] + py * ht),
        (tip[0] - px * ht, tip[1] - py * ht),
        (guard[0] - px * hb, guard[1] - py * hb),
    ])
    # cutting edge: brighter line down one side of the blade
    pygame.draw.line(screen, theme.lighten(theme.STEEL_EDGE, 0.65),
                     (guard[0] + px * hb, guard[1] + py * hb),
                     (tip[0] + px * ht, tip[1] + py * ht), 1)


def _draw_staff(screen, x, y, r, aim, ticks, cast):
    """Arcane Focus held weapon: rod tilted off the aim axis (mirroring the
    sword's ready tilt, so it never lies along the floor's horizontal lane
    dashes) with the glowing violet orb at the tip. The pulse comes off
    game.ticks (render-time only — no RNG, no state) and the orb brightens
    for a few ticks at cast."""
    ca, sa = math.cos(aim), math.sin(aim)
    sc, ss = math.cos(aim + STAFF_TILT), math.sin(aim + STAFF_TILT)
    s0 = (x + ca * (r - 6), y + sa * (r - 6))  # hand point on the aim axis
    tip = (s0[0] + sc * STAFF_LEN, s0[1] + ss * STAFF_LEN)
    pygame.draw.line(screen, STAFF_ROD, s0, tip, 4)
    # edge highlight along one side (perpendicular to the rod)
    pygame.draw.line(screen, theme.lighten(STAFF_ROD, 0.35),
                     (s0[0] - ss * 1.5, s0[1] + sc * 1.5),
                     (tip[0] - ss * 1.5, tip[1] + sc * 1.5), 1)
    orb_r = 4.0 + 0.5 * math.sin(ticks * 0.1)
    col = theme.lighten(theme.VIOLET, 0.25)
    if cast:
        orb_r += 1.2
        col = theme.lighten(theme.VIOLET, 0.55)
    ri = max(1, int(round(orb_r)))
    tx, ty = int(tip[0]), int(tip[1])
    pygame.draw.circle(screen, col, (tx, ty), ri)
    theme.glow(screen, (tx, ty), ri, col, rings=2, step=3)


def render(game, screen, offset):
    """Edgerunner (spec §4): top-down mercenary in an amber-gold armored
    street jacket (#E8A838) with a directional weapon. Aim reads from the
    weapon facing and the OS cursor; there is no on-screen laser sight.
    Pure presentation — the hitbox (config.PLAYER_RADIUS), movement, and
    controls are unchanged.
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
    # --- Held weapon + attack visuals (presentation only) ----------------
    # The held item is keyed on the equipped weapon; the in-flight
    # overlays read AttackExecutor phase/t so they track the lunge. All
    # pure render math: no RNG, no state writes, no gameplay numbers.
    held = p.weapon_index
    cur = p.atk.current
    if cur is not None and cur.weapon != held:
        cur = None  # defensive: a direct weapon change (test harness)
                    # can leave current stale; never rely on it
    hit = None
    if cur is not None:
        wdef = config.WEAPONS[held]
        hit = (wdef.hits[cur.hit_index] if cur.kind == "light"
               else wdef.heavy if cur.kind == "heavy" else wdef.ability)
    active = (cur is not None and cur.phase == "active" and hit is not None
              and hit.active > 0.0)

    if held == 1:
        # Ember Blade: sword pose and swing/thrust/spin overlay come from
        # the same attack state so the blade and the arc agree.
        blade_ang = p.aim + BLADE_READY_TILT
        forward = 0.0
        if (cur is not None and cur.kind == "light" and cur.hit_index == 2
                and cur.phase in ("windup", "active")):
            blade_ang = p.aim  # thrust pose: blade forward along the aim
            forward = 6.0
        if active:
            k = min(1.0, cur.t / hit.active)
            if hit.shape == "sector":
                arc = math.radians(hit.arc_deg)
                a0 = p.aim - arc / 2.0
                blade_ang = a0 + k * arc  # sweep the held blade with it
                _swing_wedge(screen, x, y, hit.radius, a0, blade_ang, k)
            elif hit.shape == "rect":
                _thrust_streak(screen, x, y, p.aim, k)
            elif hit.shape == "spin":
                rot = p.aim + k * SPIN_SWEEPS * 2.0 * math.pi
                blade_ang = rot
                _spin_arcs(screen, x, y, hit.radius, rot)
        _draw_sword(screen, x, y, r, p.aim, blade_ang, forward=forward)
    elif held == 2:
        # Arcane Focus: orb pulses off game.ticks; brightens at cast.
        cast = (cur is not None and cur.kind == "ability"
                and cur.phase in ("windup", "active", "recover"))
        _draw_staff(screen, x, y, r, p.aim, game.ticks, cast)
    else:
        _draw_gun(screen, x, y, r, ca, sa, pa, pb)

    # Dash-slash travel streak: belongs to the executor's path
    # (prev_pos -> pos), so it draws over the body after the held item.
    if active and hit.shape == "dash":
        origin = cur.prev_pos if cur.prev_pos is not None else p.pos
        _dash_streak(screen, (int(origin[0]) + ox, int(origin[1]) + oy),
                     (x, y))