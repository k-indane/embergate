"""Enemy entities: shared FSM skeleton plus the three roster kinds.

GAME_DESIGN.md §6. One Enemy base owns the shared rules (§6.1): think
ticks staggered by eid, separation steering, wall/pillar push-out with
stuck jitter, threat scanning, FLINCH from stagger only, spawn
portal -> SPAWN materialization, the global two-token WINDUP cap, and
the per-enemy dodge rate limit. Subclasses own bands, attacks, and
evade triggers (§6.2-§6.4).

Interpretation notes (doc ambiguities resolved here, mirrored in
docs/GAME_DESIGN.md §6):
- Stagger never cancels WINDUP/ATTACK/RECOVER (committed sequences,
  §6.5.1); it blocks decide() transitions instead, and a RECOVER that
  ends while staggered enters FLINCH.
- Whiff-punish (§6.5.5) arrives through combat.damage_player ->
  Enemy.extend_recovery: mid-swing it banks into the recover the
  attack is about to enter; in RECOVER it extends the running recover;
  idle (orb in flight) it lengthens the cooldown of the attack just
  used, which is the §11 "next cooldown +0.25" branch.
- Acolyte movement overlap: dist in (110, 150] with slam cooling
  matches both the APPROACH and STRAFE rows; band specificity wins
  (STRAFE is the footsies state, APPROACH closes from > 150 or when
  slam is ready).
- The Hexcaller orb has no ATTACK phase of its own: the projectile is
  the active phase, so windup -> fire -> RECOVER.
"""

import math

import pygame

from .. import audio, config, theme
from ..mathx import (angle_to, clamp, clamp_len, point_seg_dist,
                     sector_overlap, vadd, vdist, vdot, vlength, vsub,
                     vscale, vunit)
from ..systems import combat
from .projectiles import Projectile

# --- States (§6.1) ---
SPAWN = "SPAWN"
APPROACH = "APPROACH"
STRAFE = "STRAFE"
RETREAT = "RETREAT"
WINDUP = "WINDUP"
ATTACK = "ATTACK"
RECOVER = "RECOVER"
EVADE = "EVADE"
FLINCH = "FLINCH"

_MOVEMENT = (APPROACH, STRAFE, RETREAT)
# States a staggered enemy stays in: committed sequences finish.
_COMMITTED = (WINDUP, ATTACK, RECOVER)


def status_mult(game, elite: bool = False) -> float:
    """Enemy HP multiplier from the run settings snapshot.

    global enemy HP slider × the per-room difficulty ramp
    (1 + ramp × 0.25 × room_index) × the elite bonus (×2.2). Returns 1.0
    when no settings are attached, so engine-isolated tests keep exact
    demo numbers.
    """
    s = getattr(game, "settings", None) if game is not None else None
    if s is None:
        return 2.2 if elite else 1.0
    mult = float(getattr(s, "enemy_hp_mult", 1.0))
    ramp = float(getattr(s, "difficulty_ramp", 0.0))
    idx = int(getattr(game, "room_index", 0))
    mult *= 1.0 + ramp * 0.25 * idx
    if elite:
        mult *= 2.2
    return mult


def apply_elite(e):
    """Elite variant (plan §3): +120% HP, +35% damage, +10% speed,
    larger chassis. Applied at portal materialization; the aura ring is
    a render-side consequence of the `elite` flag."""
    e.elite = True
    e.hp *= config.ELITE_HP_MULT
    e._last_hp = e.hp
    e.dmg_mult *= config.ELITE_DMG_MULT
    e.speed_mult *= config.ELITE_SPEED_MULT
    e.radius *= config.ELITE_SIZE_MULT


class Enemy:
    """Base enemy. Satisfies the combat target protocol documented in
    game/systems/combat.py (pos, radius, hp, alive, eid, kb, statuses,
    stagger_t) and adds extend_recovery for the whiff-punish hook."""

    KIND = "base"
    COLOR = (200, 200, 200)
    CHASSIS_TONE = theme.CHASSIS_AMBER_DARK
    EVADE_CHANCE_DEFAULT = 0.0
    # Ranged kinds opt in: their projectiles parry off a dodge (§3.3).
    RICOCHET_PROJECTILES = False

    def __init__(self, game, pos):
        self.game = game
        self.eid = game.next_eid
        game.next_eid += 1
        self.pos = (float(pos[0]), float(pos[1]))
        self.vel = (0.0, 0.0)
        self.kb = (0.0, 0.0)
        self.radius = 12.0
        self.hp = 1.0
        self.alive = True
        self.statuses = {}
        self.stagger_t = 0.0
        self.color = self.COLOR

        self.state = SPAWN
        self.state_t = 0.0
        self.think_t = config.ENEMY_THINK_INTERVAL
        self._phased = False

        # Run-settings scaling hooks (plan §4). Elites/boss land in M3;
        # the fields exist now so constructors stay stable.
        self.elite = False
        self.dmg_mult = 1.0
        self.speed_mult = 1.0
        self.boss = False

        self.attack = None          # 'orb' | 'slam' | 'charge' | 'lunge'
        self.windup_total = 0.0
        self.active_total = 0.0
        self.facing = 0.0
        self.locked_dir = (1.0, 0.0)
        self.hit_done = False
        self.last_attack = None

        self.recover_total = 0.0
        self.pending_punish = 0.0

        self.cds = {}
        self.evade_cd = 0.0
        self.evade_times = []
        self.evade_chance = self.EVADE_CHANCE_DEFAULT
        self.evade_dir = (0.0, 0.0)
        self.evade_speed = 0.0
        self.evade_total = 0.0

        self.hold_fire_t = 0.0
        self.orbit_dir = 1.0 if game.rng.random() < 0.5 else -1.0
        self.flip_t = 0.0
        self.sep_vel = (0.0, 0.0)
        self.stuck_t = 0.0
        self.jitter_t = 0.0
        self.jitter_dir = (0.0, 0.0)

        self._dash_start = None
        self._dash_rolled = False
        self._heavy_ref = None
        self._evade_pr = None
        self._flash_t = 0.0
        self.flinch_t = 0.0
        self._last_hp = self.hp

    # --- combat target protocol helpers ---

    def extend_recovery(self, amount):
        """Whiff-punish hook (§6.5.5), called by combat.damage_player when
        the player's dodge i-frames absorb one of this enemy's attacks."""
        if self.state == RECOVER:
            # state_t keeps running; a longer total extends the window.
            self.recover_total += amount
        elif self.state in _COMMITTED:
            self.pending_punish += amount
        elif self.last_attack is not None:
            self.cds[self.last_attack] = \
                self.cds.get(self.last_attack, 0.0) + amount
        else:
            self.pending_punish += amount

    # --- state entry ---

    def _enter_state(self, state):
        self.state = state
        self.state_t = 0.0
        if state in _MOVEMENT:
            self.think_t = config.ENEMY_THINK_INTERVAL
            if not self._phased:
                self.think_t -= (self.eid * 0.031) % config.ENEMY_THINK_INTERVAL
                self._phased = True

    def _enter_flinch(self):
        self._enter_state(FLINCH)
        self.flinch_t = max(self.stagger_t, config.ENEMY_FLINCH_MIN)
        self.vel = (0.0, 0.0)

    def _enter_recover(self, game, base):
        self.recover_total = base + self.pending_punish
        self.pending_punish = 0.0
        self._enter_state(RECOVER)

    def _enter_attack(self, game, active_total):
        self.active_total = active_total
        self._enter_state(ATTACK)

    def _enter_evade(self, game, direction, speed, total, cd):
        self.evade_dir = direction
        self.evade_speed = speed
        self.evade_total = total
        self.evade_cd = cd
        self.evade_times.append(game.stats["time"])
        self._enter_state(EVADE)

    def _token_available(self, game):
        return sum(1 for e in game.enemies
                   if e.alive and e.state == WINDUP) < config.ENEMY_WINDUP_TOKENS

    # --- per-tick update ---

    def update(self, game, dt):
        if not self.alive:
            return
        # damage flash bookkeeping
        if self.hp < self._last_hp - 1e-9:
            self._flash_t = 0.08
        self._last_hp = self.hp
        self._flash_t = max(0.0, self._flash_t - dt)

        for k in list(self.cds):
            if self.cds[k] > 0.0:
                self.cds[k] = max(0.0, self.cds[k] - dt)
        self.evade_cd = max(0.0, self.evade_cd - dt)
        self.hold_fire_t = max(0.0, self.hold_fire_t - dt)
        self.jitter_t = max(0.0, self.jitter_t - dt)
        self._track_dash_episode(game)

        st = self.state
        if st == SPAWN:
            self.state_t += dt
            self._physics(game, dt)
            if self.state_t >= config.ENEMY_SPAWN_TIME:
                self._start_decide(game)
        elif st == FLINCH:
            self.state_t += dt
            self.flinch_t -= dt
            self.vel = vscale(self.vel, max(0.0, 1.0 - 6.0 * dt))
            self._physics(game, dt)
            if self.flinch_t <= 0.0 and self.stagger_t <= 0.0:
                self._start_decide(game)
        elif st == WINDUP:
            self._tick_windup(game, dt)
        elif st == ATTACK:
            self._tick_attack(game, dt)
        elif st == RECOVER:
            self.state_t += dt
            self.vel = (0.0, 0.0)
            self._physics(game, dt)
            if self.state_t >= self.recover_total:
                self._start_decide(game)
        elif st == EVADE:
            self.state_t += dt
            self.vel = vscale(self.evade_dir, self.evade_speed)
            self._physics(game, dt)
            if self.state_t >= self.evade_total:
                self._start_decide(game)
        else:  # movement states
            self._tick_movement(game, dt)

    def _start_decide(self, game):
        if self.stagger_t > 0.0:
            self._enter_flinch()
        else:
            self.decide(game)

    def _tick_movement(self, game, dt):
        if self.stagger_t > 0.0:
            self._enter_flinch()
            return
        self.state_t += dt
        self.think_t -= dt
        if self.think_t <= 0.0:
            self.decide(game)
            if self.state not in _MOVEMENT:
                return
        self._steer(game, dt)
        self._separation(game, dt)
        moved = self._physics(game, dt)
        self._track_stuck(game, dt, moved)

    def _track_stuck(self, game, dt, moved):
        desired = vlength(self.vel) + vlength(self.sep_vel)
        if desired > 1.0 and moved < config.ENEMY_STUCK_EPS:
            self.stuck_t += dt
            if self.stuck_t > config.ENEMY_STUCK_TIME:
                self.stuck_t = 0.0
                self.jitter_t = config.ENEMY_JITTER_TIME
                axis = vunit(self.vel) if desired > 0.0 else (1.0, 0.0)
                side = 1.0 if self.eid % 2 == 0 else -1.0
                self.jitter_dir = (-axis[1] * side, axis[0] * side)
        else:
            self.stuck_t = 0.0

    # --- decision cycle (§6.1 threat scan -> evade -> attack -> bands) ---

    def decide(self, game):
        """One THINK decision. Stagger blocks AI transitions (§5/§11)."""
        if self.stagger_t > 0.0:
            return
        p = game.player
        dist = vdist(self.pos, p.pos)
        if self._try_evade(game, dist):
            return
        if self._try_attack(game, dist):
            return
        self._choose_movement(game, dist)

    def _try_evade(self, game, dist):
        # decide() only runs at legitimate THINK points (movement think
        # ticks, or SPAWN/RECOVER/EVADE/FLINCH exits); the evade cooldown
        # and the rate limit are the real guards against chaining.
        if self.evade_cd > 0.0:
            return False
        if not self._evade_rate_ok(game):
            return False
        if not self._evade_trigger(game, dist):
            return False
        if game.rng.random() >= self.evade_chance:
            return False
        direction = self._evade_direction(game)
        speed, total, cd = self._evade_params()
        self._enter_evade(game, direction, speed, total, cd)
        return True

    def _evade_rate_ok(self, game):
        now = game.stats["time"]
        self.evade_times = [t for t in self.evade_times
                            if now - t < config.ENEMY_EVADE_WINDOW]
        return len(self.evade_times) < config.ENEMY_EVADE_LIMIT

    def _track_dash_episode(self, game):
        """Hexcaller reaction-delay bookkeeping; other kinds ignore it."""
        return

    # --- movement integration ---

    def _physics(self, game, dt):
        klen = vlength(self.kb)
        if klen > 0.0:
            shrink = max(0.0, klen - config.ENEMY_KB_DECAY * dt)
            self.kb = vscale(vunit(self.kb), shrink) if shrink > 0.0 else (0.0, 0.0)
        if self.jitter_t > 0.0:
            self.vel = vadd(self.vel,
                            vscale(self.jitter_dir, config.ENEMY_JITTER_SPEED))
        old = self.pos
        vel = self.vel
        if self.speed_mult != 1.0:
            # Elite/boss speed bonus (plan §3); knockback and separation
            # are unaffected.
            vel = vscale(vel, self.speed_mult)
        total = vadd(vel, self.kb)
        if self.state in _MOVEMENT:
            # Separation steering only applies in the movement states.
            total = vadd(total, self.sep_vel)
        new = vadd(old, vscale(total, dt))
        self.pos = game.arena.resolve(new, self.radius)
        return vdist(self.pos, old)

    def _separation(self, game, dt):
        """Allies inside (r_self + r_other + pad): steer away at 260 px/s²."""
        acc = (0.0, 0.0)
        for other in game.enemies:
            if other is self or not other.alive:
                continue
            d = vdist(self.pos, other.pos)
            reach = self.radius + other.radius + config.ENEMY_SEPARATION_PAD
            if d >= reach:
                continue
            if d > 0.001:
                away = vunit(vsub(self.pos, other.pos))
            else:
                side = 1.0 if self.eid % 2 == 0 else -1.0
                away = (side, 0.0)
            acc = vadd(acc, vscale(away, config.ENEMY_SEPARATION_FORCE))
        self.sep_vel = vscale(vadd(self.sep_vel, vscale(acc, dt)),
                              config.ENEMY_SEPARATION_DECAY)
        self.sep_vel = clamp_len(self.sep_vel, 220.0)

    def _dash_blocked(self, prev, speed):
        """True when a committed dash moved less than half its expected
        step this tick: a charge or lunge ran into a wall or pillar."""
        want = vlength(vscale(self.locked_dir, speed * config.STEP))
        advance = vdot(vsub(self.pos, prev), self.locked_dir)
        return want > 0.5 and advance < want * 0.5

    # --- hooks overridden per kind ---

    def _steer(self, game, dt):
        self.vel = (0.0, 0.0)

    def _choose_movement(self, game, dist):
        pass

    def _try_attack(self, game, dist):
        return False

    def _tick_windup(self, game, dt):
        if self._windup_held(game):
            return  # hold-fire pause: the windup timer freezes (§6.5.2)
        self._windup_track(game)
        self.state_t += dt
        if self.state_t >= self.windup_total:
            self._finish_windup(game)

    def _finish_windup(self, game):
        pass

    def _tick_attack(self, game, dt):
        self.state_t += dt
        if self.state_t >= self.active_total:
            self._finish_attack(game)

    def _finish_attack(self, game):
        self._enter_recover(game, 0.3)

    def _windup_held(self, game):
        return False

    def _windup_track(self, game):
        pass

    def _evade_trigger(self, game, dist):
        return False

    def _evade_direction(self, game):
        return (1.0, 0.0)

    def _evade_params(self):
        return (0.0, 0.0, 0.0)

    def _windup_duration(self, attack):
        return 0.5

    def _enter_windup(self, game, attack):
        self.attack = attack
        self.last_attack = attack
        if attack == "orb":
            audio.play("orb_windup")
        elif attack == "slam":
            audio.play("slam_windup")
        elif attack == "charge":
            audio.play("charge_scrape")
        self.windup_total = self._windup_duration(attack)
        self.hit_done = False
        self.cds[attack] = self._attack_cooldown(attack)
        self.facing = angle_to(self.pos, game.player.pos)
        self.locked_dir = (math.cos(self.facing), math.sin(self.facing))
        self.vel = (0.0, 0.0)
        self._enter_state(WINDUP)

    def _attack_cooldown(self, attack):
        return 1.0

    # --- rendering (§8.4 shared pass; per-kind art is the hook) ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        """Generic chassis: a plain hull disc. Every roster kind
        overrides this hook with its own art (spec §4)."""
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 1)
        pygame.draw.circle(screen, hull, (x, y), r)

    def _render_aura(self, game, screen, ox, oy):
        """Elite/boss aura ring under the body (plan §3): gold ticks for
        elites, a hot-iron ring for the Warden (red once enraged)."""
        if not (self.elite or self.boss):
            return
        t = game.stats["time"]
        x, y = int(self.pos[0]) + ox, int(self.pos[1]) + oy
        r = int(self.radius) + 6
        if self.boss:
            col = (config.WARDEN_ENRAGE_COLOR
                   if getattr(self, "enraged", False)
                   else config.WARDEN_AURA_COLOR)
        else:
            col = theme.GOLD_BRIGHT
        k = 0.6 + 0.4 * math.sin(t * 3.0)
        pygame.draw.circle(screen, theme.dim(col, 0.35 * k), (x, y), r, 2)
        for i in range(6):
            a = t * 0.8 + i * math.pi / 3.0
            p1 = (x + int(math.cos(a) * (r - 3)),
                  y + int(math.sin(a) * (r - 3)))
            p2 = (x + int(math.cos(a) * (r + 3)),
                  y + int(math.sin(a) * (r + 3)))
            pygame.draw.line(screen, theme.dim(col, 0.8), p1, p2, 1)

    def _render_telegraph(self, screen, ox, oy):
        if self.state != WINDUP:
            if self.state == ATTACK and self.attack == "slam":
                pts = [(int(x) + ox, int(y) + oy) for x, y in
                       _sector_pts(self.pos, self.facing, config.ACOL_SLAM_RADIUS,
                                   config.ACOL_SLAM_ARC)]
                pygame.draw.polygon(screen, _tele_color(0.55), pts)  # impact flash
                pygame.draw.polygon(screen, config.TELEGRAPH_RED, pts, 3)
            return
        prog = self.state_t / self.windup_total if self.windup_total > 0 else 1.0
        inten = _pulse(prog)
        color = _tele_color(0.35 + 0.65 * inten)
        width = 1 + int(3 * inten)
        x = int(self.pos[0]) + ox
        y = int(self.pos[1]) + oy
        if self.attack == "orb":
            r = max(4, int(30 * (1.0 - prog) + 8))
            pygame.draw.circle(screen, _tele_color(0.18), (x, y), r)  # filled
            pygame.draw.circle(screen, color, (x, y), r, 2)
            end = (x + int(self.locked_dir[0] * 100), y + int(self.locked_dir[1] * 100))
            pygame.draw.line(screen, _tele_color(0.3), (x, y), end, 1)
        elif self.attack == "slam":
            pts = [(int(px) + ox, int(py) + oy) for px, py in
                   _sector_pts(self.pos, self.facing, config.ACOL_SLAM_RADIUS,
                               config.ACOL_SLAM_ARC)]
            pygame.draw.polygon(screen, _tele_color(0.30), pts)  # filled wedge
            pygame.draw.polygon(screen, color, pts, width)       # bright rim
        elif self.attack == "charge":
            length = config.ACOL_CHARGE_SPEED * config.ACOL_CHARGE_TIME
            end = (x + int(self.locked_dir[0] * length),
                   y + int(self.locked_dir[1] * length))
            pygame.draw.line(screen, theme.dim(color, 0.4), (x, y), end, width + 2)
            pygame.draw.line(screen, color, (x, y), end, width)
        elif self.attack == "lunge":
            length = config.STALK_LUNGE_SPEED * config.STALK_LUNGE_TIME
            end = (x + int(self.locked_dir[0] * length),
                   y + int(self.locked_dir[1] * length))
            pygame.draw.line(screen, theme.dim(color, 0.4), (x, y), end, width + 2)
            pygame.draw.line(screen, color, (x, y), end, width)

    def _render_body(self, game, screen, ox, oy):
        """Night City chassis shared pass (spec §4, §8.4): spawn
        materialization, ground shadow, floor bloom, evade ghost, hull
        tone with windup brightening, hit flash, and status pips. The
        per-kind chassis art is the _draw_chassis hook."""
        x = int(self.pos[0]) + ox
        y = int(self.pos[1]) + oy
        r = int(self.radius)
        accent = self.color
        flash = self._flash_t > 0.0 or self.state == FLINCH
        if self.state == SPAWN:
            prog = self.state_t / config.ENEMY_SPAWN_TIME if config.ENEMY_SPAWN_TIME > 0 else 1.0
            pygame.draw.circle(screen, accent, (x, y), max(2, int(r * prog)))
            pygame.draw.circle(screen, config.PORTAL_CORE, (x, y), r + 4, 1)
            return
        # ground shadow + soft floor bloom in the enemy's accent color
        pygame.draw.ellipse(screen, theme.SHADOW,
                            (x - r, y - r + 4, 2 * r, 2 * r - 3))
        pygame.draw.circle(screen, theme.dim(accent, 0.14), (x, y), r + 6)
        if self.state == EVADE:
            back = (x - int(self.evade_dir[0] * 12),
                    y - int(self.evade_dir[1] * 12))
            pygame.draw.circle(screen, theme.scale(accent, 0.4), back, r, 1)
        # Dark armor chassis per kind; the optics/plating carry the accent
        # color so enemies pop without becoming flat color blobs.
        if flash:
            hull = (248, 250, 255)
        else:
            hull = self.CHASSIS_TONE
            if self.state == WINDUP and self.attack != "orb":
                hull = theme.lighten(hull, 0.25)

        # Per-kind art: Stalker._draw_chassis, Hexcaller._draw_chassis,
        # IronAcolyte._draw_chassis.
        self._draw_chassis(game, screen, x, y, r, hull, flash)
        # status pips
        if self.statuses.get("burn") is not None:
            pygame.draw.circle(screen, (255, 122, 42), (x, y - r - 6), 2)
        if self.statuses.get("sunder", 0.0) > 0.0:
            pygame.draw.circle(screen, theme.VIOLET, (x + 7, y - r - 6), 2)


class Hexcaller(Enemy):
    """Ranged caster (§6.2). Engage band 240-400, retreat below 220,
    approach above 420; Soul Orb with a 70 % angle lock — and a parryable
    orb: a dodge bats it back at the caster (§3.3 dash parry)."""

    KIND = "hexcaller"
    COLOR = config.HEX_COLOR
    CHASSIS_TONE = theme.CHASSIS_VIOLET_DARK
    EVADE_CHANCE_DEFAULT = config.HEX_EVADE_CHANCE
    RICOCHET_PROJECTILES = True

    def __init__(self, game, pos):
        super().__init__(game, pos)
        self.hp = float(config.HEX_HP * status_mult(game))
        self.radius = config.HEX_RADIUS
        self.cds = {"orb": 0.0}
        self._last_hp = self.hp

    # --- movement bands ---

    def _choose_movement(self, game, dist):
        if self.state == RETREAT:
            if dist > config.HEX_RETREAT_STOP or self._cornered(game):
                self._enter_state(STRAFE)
            return
        if dist < config.HEX_RETREAT_BELOW and not self._cornered(game):
            self._enter_state(RETREAT)
        elif dist > config.HEX_APPROACH_ABOVE:
            self._enter_state(APPROACH)
        else:
            self._enter_state(STRAFE)

    def _cornered(self, game):
        x, y = self.pos
        l, t, r, b = game.arena.play
        wall = min(x - l, r - x, y - t, b - y)
        return wall < config.HEX_CORNERED_WALL

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        if self.state == APPROACH:
            self.vel = vscale(axis, config.HEX_WALK)
        elif self.state == RETREAT:
            self.vel = vscale(axis, -config.HEX_RETREAT)
        else:
            self._orbit_flip(game, dt)
            tangent = (-axis[1] * self.orbit_dir, axis[0] * self.orbit_dir)
            self.vel = vscale(tangent, config.HEX_STRAFE)

    def _orbit_flip(self, game, dt):
        self.flip_t -= dt
        if self.flip_t <= 0.0:
            self.orbit_dir *= -1.0
            self.flip_t = game.rng.uniform(*config.HEX_FLIP_RANGE)

    # --- attack: Soul Orb ---

    def _try_attack(self, game, dist):
        if self.state not in (STRAFE, APPROACH):
            return False
        if self.cds.get("orb", 0.0) > 0.0:
            return False
        if not (config.HEX_ENGAGE_LO <= dist <= config.HEX_ENGAGE_HI):
            return False
        if game.player.iframes_active:
            # Hold-fire: enemies do not fire into committed dodges (§6.2).
            self.hold_fire_t = config.HEX_HOLD_FIRE_DELAY
            return False
        if self.hold_fire_t > 0.0:
            return False
        if not self._token_available(game):
            return False
        self._enter_windup(game, "orb")
        return True

    def _windup_duration(self, attack):
        return config.HEX_ORB_WINDUP

    def _attack_cooldown(self, attack):
        return config.HEX_ORB_COOLDOWN

    def _windup_held(self, game):
        """Mid-windup hold: paused while the player has i-frames and the
        windup is still below 60 % (§6.5.2)."""
        prog = self.state_t / self.windup_total if self.windup_total > 0 else 1.0
        return game.player.iframes_active and prog < config.HEX_HOLD_FIRE_PROGRESS

    def _windup_track(self, game):
        prog = self.state_t / self.windup_total if self.windup_total > 0 else 1.0
        if prog < config.HEX_ORB_LOCK_AT:
            self.facing = angle_to(self.pos, game.player.pos)
            self.locked_dir = (math.cos(self.facing), math.sin(self.facing))

    def _finish_windup(self, game):
        self._fire_orb(game)
        self._enter_recover(game, config.HEX_ORB_RECOVER)

    def _fire_orb(self, game):
        d = self.locked_dir
        pos = vadd(self.pos, vscale(d, self.radius + config.HEX_ORB_RADIUS + 2.0))
        game.projectiles.append(Projectile(
            pos=pos,
            vel=vscale(d, config.HEX_ORB_SPEED),
            radius=config.HEX_ORB_RADIUS,
            damage=config.HEX_ORB_DAMAGE,
            knockback=config.HEX_ORB_KB,
            owner="enemy",
            lifetime=config.HEX_ORB_LIFETIME,
            owner_ref=self,
            color=config.HEX_ORB_COLOR,
            ricochet=self.RICOCHET_PROJECTILES,
        ))
        game.fx.burst(pos, config.HEX_ORB_COLOR, 4, life=0.15)

    # --- evade: perpendicular dash off a player dash ---

    def _track_dash_episode(self, game):
        p = game.player
        now = game.stats["time"]
        dashing = p.dodging or vlength(p.vel) > config.ENEMY_DASH_SPEED
        if not dashing:
            self._dash_start = None
            self._dash_rolled = False
            return
        if self._dash_start is None:
            self._dash_start = now - (p.dodge_t if p.dodging else 0.0)
            self._dash_rolled = False

    def _evade_trigger(self, game, dist):
        if dist > config.HEX_EVADE_RANGE:
            return False
        if self._dash_start is None:
            return False
        if self._dash_rolled:
            return False
        elapsed = game.stats["time"] - self._dash_start
        if elapsed < config.HEX_EVADE_DELAY:
            return False
        self._dash_rolled = True  # 60 % roll; a miss holds position
        return True

    def _evade_direction(self, game):
        axis = vunit(vsub(game.player.pos, self.pos))
        if vlength(axis) < 0.001:
            axis = (1.0, 0.0)
        perp = (-axis[1], axis[0])
        side = 1.0 if game.rng.random() < 0.5 else -1.0
        return vscale(perp, side)

    def _evade_params(self):
        return (config.HEX_EVADE_SPEED, config.HEX_EVADE_TIME,
                config.HEX_EVADE_COOLDOWN)

    # --- chassis art (§4) ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        """Violet two-eyed bot: rounded dark chassis, glowing plating."""
        bob = int(2.0 * math.sin(game.stats["time"] * 3.0 + self.eid))
        fx_, fy_ = math.cos(self.facing), math.sin(self.facing)
        px_, py_ = -fy_, fx_
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 1)
        pygame.draw.circle(screen, hull, (x, y), r)
        if not flash:
            # shoulder pauldrons: dark armor with a bright violet rim
            for sgn in (1, -1):
                sx = x + px_ * sgn * r * 0.7 - fx_ * r * 0.08
                sy = y + py_ * sgn * r * 0.7 - fy_ * r * 0.08 + bob
                pygame.draw.circle(screen, theme.OUTLINE,
                                   (int(sx), int(sy)), 4)
                pygame.draw.circle(
                    screen, theme.lighten(theme.CHASSIS_VIOLET_DARK, 0.22),
                    (int(sx), int(sy)), 3)
                pygame.draw.circle(screen, theme.dim(theme.VIOLET, 0.85),
                                   (int(sx), int(sy)), 3, 1)
            # glowing chest plate with a bright rim edge (reads as armor)
            plate = [(x - r + 2, y - 1 + bob), (x - r + 5, y - r + 4 + bob),
                     (x + r - 5, y - r + 4 + bob), (x + r - 2, y - 1 + bob)]
            pygame.draw.polygon(screen, theme.dim(theme.VIOLET, 0.5), plate)
            pygame.draw.polygon(screen, theme.dim(theme.VIOLET, 0.8), plate, 1)
            pygame.draw.circle(screen, theme.dim(theme.VIOLET, 0.6),
                               (x, y), r, 1)
            # back thruster vents (opposite facing) with a bright violet glow
            for sgn in (1, -1):
                tx = x - fx_ * r * 0.6 + px_ * sgn * r * 0.4
                ty = y - fy_ * r * 0.6 + py_ * sgn * r * 0.4 + bob
                pygame.draw.circle(
                    screen, theme.mix(theme.CHASSIS_VIOLET_DARK, (0, 0, 0), 0.3),
                    (int(tx), int(ty)), 3)
                pygame.draw.circle(screen, theme.VIOLET, (int(tx), int(ty)), 1)
                theme.glow(screen, (int(tx), int(ty)), 1, theme.VIOLET,
                           rings=1, step=2)
            for sgn in (1, -1):
                ex = x + fx_ * r * 0.42 + px_ * sgn * r * 0.40
                ey = y + fy_ * r * 0.42 + py_ * sgn * r * 0.40 + bob
                pygame.draw.circle(screen, theme.dim(theme.VIOLET, 0.55),
                                   (int(ex), int(ey)), 3)
                pygame.draw.circle(screen, theme.VIOLET, (int(ex), int(ey)), 2)
                pygame.draw.circle(screen, (242, 232, 255),
                                   (int(ex), int(ey)), 1)


class IronAcolyte(Enemy):
    """Melee bruiser (§6.3). Overhead Slam up close, committed Charge
    at range with a wall-stop punish window."""

    KIND = "acolyte"
    COLOR = config.ACOL_COLOR
    CHASSIS_TONE = theme.CHASSIS_AMBER_DARK
    EVADE_CHANCE_DEFAULT = config.ACOL_EVADE_CHANCE

    def __init__(self, game, pos):
        super().__init__(game, pos)
        self.hp = float(config.ACOL_HP * status_mult(game))
        self.radius = config.ACOL_RADIUS
        self.cds = {"slam": 0.0, "charge": 0.0}
        self._last_hp = self.hp

    # --- movement bands ---

    def _choose_movement(self, game, dist):
        slam_cooling = self.cds.get("slam", 0.0) > 0.0
        if dist < config.ACOL_SLAM_RANGE:
            self._enter_state(STRAFE)  # orbit out while slam cools
        elif dist <= config.ACOL_STRAFE_BAND_HI and slam_cooling:
            self._enter_state(STRAFE)
        else:
            self._enter_state(APPROACH)

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        if self.state == APPROACH:
            self.vel = vscale(axis, config.ACOL_WALK)
        else:
            self.flip_t -= dt
            if self.flip_t <= 0.0:
                self.orbit_dir *= -1.0
                self.flip_t = config.ACOL_FLIP
            tangent = (-axis[1] * self.orbit_dir, axis[0] * self.orbit_dir)
            err = d - config.ACOL_STRAFE_RADIUS
            radial = clamp(err * 2.0, -config.ACOL_STRAFE_SPEED,
                           config.ACOL_STRAFE_SPEED)
            self.vel = vadd(vscale(tangent, config.ACOL_STRAFE_SPEED),
                            vscale(axis, radial))

    # --- attacks: slam and charge ---

    def _try_attack(self, game, dist):
        if dist < config.ACOL_SLAM_RANGE and self.cds.get("slam", 0.0) <= 0.0:
            if not self._token_available(game):
                return False
            self._enter_windup(game, "slam")
            return True
        if (config.ACOL_CHARGE_RANGE_LO <= dist <= config.ACOL_CHARGE_RANGE_HI
                and self.cds.get("charge", 0.0) <= 0.0
                and self._token_available(game)
                and game.rng.random() < config.ACOL_CHARGE_ROLL):
            self._enter_windup(game, "charge")
            return True
        return False

    def _windup_duration(self, attack):
        return (config.ACOL_SLAM_WINDUP if attack == "slam"
                else config.ACOL_CHARGE_WINDUP)

    def _attack_cooldown(self, attack):
        return (config.ACOL_SLAM_CD if attack == "slam"
                else config.ACOL_CHARGE_CD)

    def _finish_windup(self, game):
        if self.attack == "slam":
            game.add_shake(*config.ACOL_SLAM_SHAKE)
            self._enter_attack(game, config.ACOL_SLAM_ACTIVE)
        else:
            self._enter_attack(game, config.ACOL_CHARGE_TIME)

    def _tick_attack(self, game, dt):
        self.state_t += dt
        if self.attack == "slam":
            self.vel = (0.0, 0.0)
            self._physics(game, dt)
            self._slam_contact(game)
            if self.state_t >= self.active_total:
                self._enter_recover(game, config.ACOL_SLAM_RECOVER)
        else:
            self.vel = vscale(self.locked_dir, config.ACOL_CHARGE_SPEED)
            prev = self.pos
            self._physics(game, dt)
            self._dash_contact(game, prev, config.ACOL_CHARGE_DAMAGE,
                               config.ACOL_CHARGE_KB)
            if self._dash_blocked(prev, config.ACOL_CHARGE_SPEED):
                self._charge_wall_stop(game)
            elif self.state_t >= self.active_total:
                self._enter_recover(game, config.ACOL_CHARGE_END_RECOVER)

    def _slam_contact(self, game):
        if self.hit_done:
            return
        p = game.player
        if not p.alive:
            return
        if sector_overlap(self.pos, self.facing, config.ACOL_SLAM_RADIUS,
                          config.ACOL_SLAM_ARC, 0.0, p.pos):
            self.hit_done = True
            away = vsub(p.pos, self.pos)
            if vlength(away) < 0.001:
                away = self.locked_dir
            combat.damage_player(game, config.ACOL_SLAM_DAMAGE,
                                 kb_dir=away, owner=self,
                                 knockback=config.ACOL_SLAM_KB)

    def _dash_contact(self, game, prev, damage, knockback):
        if self.hit_done:
            return
        p = game.player
        if not p.alive:
            return
        if point_seg_dist(p.pos, prev, self.pos) <= p.radius + self.radius:
            self.hit_done = True
            combat.damage_player(game, damage, kb_dir=self.locked_dir,
                                 owner=self, knockback=knockback)

    def _charge_wall_stop(self, game):
        self.vel = (0.0, 0.0)
        combat.apply_effects(self,
                             (f"stagger:{config.ACOL_CHARGE_SELF_STAGGER}",))
        game.add_shake(*config.ACOL_WALL_SHAKE)
        game.fx.burst(self.pos, (210, 170, 120), 8, life=0.3)
        audio.play("charge_thud")
        self._enter_recover(game, config.ACOL_CHARGE_WALL_RECOVER)

    # --- evade: side-step player heavies ---

    def _evade_trigger(self, game, dist):
        c = game.player.atk.current
        if c is None or c.kind != "heavy" or c.phase != "windup":
            return False
        if dist > config.ACOL_EVADE_RANGE:
            return False
        if c is self._heavy_ref:
            return False  # one roll per heavy windup
        self._heavy_ref = c
        return True

    def _evade_direction(self, game):
        aim = game.player.aim
        perp = (-math.sin(aim), math.cos(aim))
        side = 1.0 if game.rng.random() < 0.5 else -1.0
        return vscale(perp, side)

    def _evade_params(self):
        return (config.ACOL_EVADE_SPEED, config.ACOL_EVADE_TIME,
                config.ACOL_EVADE_COOLDOWN)

    # --- chassis art (§4) ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        """Heavy bot: bulkier chassis, amber hazard trim, two eyes."""
        fx_, fy_ = math.cos(self.facing), math.sin(self.facing)
        px_, py_ = -fy_, fx_
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 2)
        pygame.draw.circle(screen, hull, (x, y), r)
        if not flash:
            # front chest armor cap on the facing side: a clearly brighter
            # plate with a lit inner edge, giving the heavy bot bulk + a
            # readable direction (silhouette stays circular = hitbox-honest)
            base_a = math.atan2(fy_, fx_)
            half = math.radians(58)
            cap = [(x + math.cos(base_a - half + 2 * half * i / 8.0) * (r - 1),
                    y + math.sin(base_a - half + 2 * half * i / 8.0) * (r - 1))
                   for i in range(9)]
            pygame.draw.polygon(screen, theme.lighten(hull, 0.42), cap)
            pygame.draw.line(screen, theme.lighten(hull, 0.62),
                             cap[0], cap[8], 1)
            # back exhaust pipes at the rim with a bright orange glow
            for sgn in (1, -1):
                ex = x - fx_ * r * 0.78 + px_ * sgn * r * 0.34
                ey = y - fy_ * r * 0.78 + py_ * sgn * r * 0.34
                pygame.draw.circle(screen, (26, 24, 22), (int(ex), int(ey)), 3)
                pygame.draw.circle(screen, theme.dim(theme.ORANGE, 0.9),
                                   (int(ex), int(ey)), 2, 1)
                pygame.draw.circle(screen, theme.ORANGE, (int(ex), int(ey)), 1)
                theme.glow(screen, (int(ex), int(ey)), 2, theme.ORANGE,
                           rings=2, step=2)
            pygame.draw.circle(screen, theme.CHASSIS_STEEL, (x, y), r, 2)
            # shoulder slam-armor blocks: cool steel plate (contrast against
            # the warm hull), gold top edge, bright hazard chevrons
            for sgn in (1, -1):
                plx = x + sgn * (r - 3)
                ply = y - r + 5
                pygame.draw.rect(screen, (52, 56, 62),
                                 (plx - 4, ply - 3, 9, 8))
                pygame.draw.rect(screen, theme.OUTLINE,
                                 (plx - 4, ply - 3, 9, 8), 1)
                pygame.draw.line(screen, theme.GOLD_BRIGHT,
                                 (plx - 3, ply - 2), (plx + 4, ply - 2), 2)
                pygame.draw.line(screen, theme.ORANGE,
                                 (plx - 2, ply + 3), (plx, ply), 1)
                pygame.draw.line(screen, theme.ORANGE,
                                 (plx, ply), (plx + 2, ply + 3), 1)
            pygame.draw.line(screen, theme.dim(theme.ORANGE, 0.85),
                             (x - r + 3, y + int(r * 0.42)),
                             (x + r - 3, y + int(r * 0.42)), 2)
            for sgn in (1, -1):  # two amber optic eyes
                ex = x + fx_ * r * 0.4 + px_ * sgn * r * 0.36
                ey = y + fy_ * r * 0.4 + py_ * sgn * r * 0.36
                pygame.draw.circle(screen, theme.dim(theme.ORANGE, 0.45),
                                   (int(ex), int(ey)), 3)
                pygame.draw.circle(screen, theme.ORANGE, (int(ex), int(ey)), 2)
                pygame.draw.circle(screen, (255, 232, 190),
                                   (int(ex), int(ey)), 1)


class Warden(IronAcolyte):
    """The run's final skill check (plan §3): an oversized Iron Acolyte
    chassis — slam + charge inherited — with huge HP scaled by the
    boss_power slider and an enrage phase below 50% HP. It does not
    dodge; it tanks and commits."""

    KIND = "warden"
    COLOR = config.WARDEN_COLOR
    CHASSIS_TONE = theme.CHASSIS_AMBER_DARK
    EVADE_CHANCE_DEFAULT = 0.0

    def __init__(self, game, pos):
        super().__init__(game, pos)
        s = getattr(game, "settings", None)
        self.power = (float(getattr(s, "boss_power", 1.2))
                      if s is not None else 1.0)
        self.hp = float(config.ACOL_HP * status_mult(game)
                        * config.WARDEN_HP_MULT * self.power)
        self.max_hp = self.hp
        self._last_hp = self.hp
        self.radius = config.ACOL_RADIUS * config.WARDEN_SIZE_MULT
        self.dmg_mult = config.WARDEN_DMG_MULT * self.power
        self.boss = True
        self.enraged = False

    def update(self, game, dt):
        super().update(game, dt)
        if (self.alive and not self.enraged
                and self.hp <= self.max_hp * config.WARDEN_ENRAGE_AT):
            self._enrage(game)

    def _enrage(self, game):
        """Second act (plan §3): harder hits, faster chassis, red shift,
        and a stinger so the phase change reads without the HUD."""
        self.enraged = True
        self.dmg_mult *= config.WARDEN_ENRAGE_DMG
        self.speed_mult *= config.WARDEN_ENRAGE_SPEED
        self.color = config.WARDEN_ENRAGE_COLOR
        game.fx.burst(self.pos, config.WARDEN_ENRAGE_COLOR, 26, life=0.6)
        game.fx.float_text(self.pos, "ENRAGED",
                           config.WARDEN_ENRAGE_COLOR)
        game.add_shake(7.0, 0.5)
        audio.play("door")


class Stalker(Enemy):
    """Fast melee skirmisher (§6.4). Orbit footsies, committed lunge
    lines, projectile-hop evade."""

    KIND = "stalker"
    COLOR = config.STALK_COLOR
    CHASSIS_TONE = theme.CHASSIS_DARK
    EVADE_CHANCE_DEFAULT = config.STALK_EVADE_CHANCE

    def __init__(self, game, pos):
        super().__init__(game, pos)
        self.hp = float(config.STALK_HP * status_mult(game))
        self.radius = config.STALK_RADIUS
        self.cds = {"lunge": 0.0}
        self._last_hp = self.hp

    # --- movement bands ---

    def _choose_movement(self, game, dist):
        if dist > config.STALK_APPROACH_RANGE:
            self._enter_state(APPROACH)
        else:
            self._enter_state(STRAFE)

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        if self.state == APPROACH:
            self.vel = vscale(axis, config.STALK_CHASE_SPEED)
            return
        self.flip_t -= dt
        if self.flip_t <= 0.0:
            self.orbit_dir *= -1.0
            self.flip_t = game.rng.uniform(*config.STALK_FLIP_RANGE)
        tangent = (-axis[1] * self.orbit_dir, axis[0] * self.orbit_dir)
        speed = config.STALK_ORBIT_SPEED
        if d < config.STALK_ORBIT_LO:
            self.vel = vadd(vscale(tangent, speed), vscale(axis, -speed))
        elif d > config.STALK_ORBIT_HI:
            self.vel = vadd(vscale(tangent, speed), vscale(axis, speed))
        else:
            self.vel = vscale(tangent, speed)

    # --- attack: lunge ---

    def _try_attack(self, game, dist):
        if dist < config.STALK_LUNGE_RANGE and self.cds.get("lunge", 0.0) <= 0.0:
            if not self._token_available(game):
                return False
            self._enter_windup(game, "lunge")
            return True
        return False

    def _windup_duration(self, attack):
        return config.STALK_LUNGE_WINDUP

    def _attack_cooldown(self, attack):
        return config.STALK_LUNGE_CD

    def _finish_windup(self, game):
        self._enter_attack(game, config.STALK_LUNGE_TIME)

    def _tick_attack(self, game, dt):
        self.state_t += dt
        self.vel = vscale(self.locked_dir, config.STALK_LUNGE_SPEED)
        prev = self.pos
        self._physics(game, dt)
        self._lunge_contact(game, prev)
        blocked = self._dash_blocked(prev, config.STALK_LUNGE_SPEED)
        if self.state_t >= self.active_total or blocked:
            self._enter_recover(game, config.STALK_LUNGE_RECOVER)

    def _lunge_contact(self, game, prev):
        if self.hit_done:
            return
        p = game.player
        if not p.alive:
            return
        if point_seg_dist(p.pos, prev, self.pos) <= p.radius + self.radius:
            self.hit_done = True
            combat.damage_player(game, config.STALK_LUNGE_DAMAGE,
                                 kb_dir=self.locked_dir, owner=self,
                                 knockback=config.STALK_LUNGE_KB)

    # --- evade: hop off closing player projectiles ---

    def _evade_trigger(self, game, dist):
        for pr in game.projectiles:
            if pr.owner != "player" or not pr.alive:
                continue
            to_e = vsub(self.pos, pr.pos)
            d = vlength(to_e)
            if d > config.STALK_EVADE_RANGE or d < 0.001:
                continue
            if vdot(vunit(to_e), pr.vel) > 0.0:  # closing
                self._evade_pr = pr
                return True
        return False

    def _evade_direction(self, game):
        pr = getattr(self, "_evade_pr", None)
        pv = vunit(pr.vel) if pr is not None else (1.0, 0.0)
        if vlength(pv) < 0.001:
            pv = (1.0, 0.0)
        perp = (-pv[1], pv[0])
        side = 1.0 if game.rng.random() < 0.5 else -1.0
        return vscale(perp, side)

    def _evade_params(self):
        return (config.STALK_EVADE_SPEED, config.STALK_EVADE_TIME,
                config.STALK_EVADE_COOLDOWN)

    # --- chassis art (§4) ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        """Spider drone: dark metallic hull, 4 articulated X-legs."""
        t = game.stats["time"] * 25.0 + self.eid
        leg = (210, 216, 224) if flash else (76, 84, 94)
        joint = theme.lighten(theme.CHASSIS_STEEL, 0.4)   # bright articulation
        stud = theme.lighten(theme.CHASSIS_STEEL, 0.55)   # bright hull studs
        for i in range(4):
            a = i * math.pi / 2.0 + math.pi / 4.0 + 0.22 * math.sin(t + i)
            dx, dy = math.cos(a), math.sin(a)
            px, py = -dy, dx
            k = 3.0 * math.sin(t * 1.3 + i)
            knee = (x + dx * r * 0.8 + px * k, y + dy * r * 0.8 + py * k)
            foot = (x + dx * (r + 7), y + dy * (r + 7))
            pygame.draw.line(screen, leg, (x, y), knee, 2)
            pygame.draw.line(screen, leg, knee, foot, 2)
            if not flash:
                pygame.draw.circle(screen, joint,
                                   (int(knee[0]), int(knee[1])), 1)
                pygame.draw.circle(screen, theme.TOXIC_GREEN,
                                   (int(foot[0]), int(foot[1])), 1)
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 1)
        pygame.draw.circle(screen, hull, (x, y), r)
        if not flash:
            pygame.draw.circle(screen, theme.CHASSIS_STEEL, (x, y), r, 1)
            # four bright sensor studs on the hull shoulders (between legs)
            for i in range(4):
                a = i * math.pi / 2.0
                pygame.draw.circle(
                    screen, stud,
                    (x + int(math.cos(a) * r * 0.82),
                     y + int(math.sin(a) * r * 0.82)), 1)
            pygame.draw.circle(screen, theme.dim(theme.TOXIC_GREEN, 0.5),
                               (x, y), max(2, int(r * 0.62)), 2)
            pygame.draw.circle(screen, theme.TOXIC_GREEN, (x, y),
                               max(1, int(r * 0.34)))
            pygame.draw.circle(screen, (222, 255, 205), (x, y), 1)


ENEMY_TYPES = {
    "hexcaller": Hexcaller,
    "acolyte": IronAcolyte,
    "stalker": Stalker,
    "warden": Warden,
}


class Portal:
    """Spawn telegraph (§6.1): a stagger wait, then an expanding rune
    circle for ENEMY_PORTAL_TIME, then the enemy materializes. An
    optional tag rides along on the materialized enemy (the wave
    director uses "3a" to count tranche A); `elite` applies the elite
    variant at materialization (plan §3)."""

    __slots__ = ("kind", "pos", "wait", "telegraph", "t", "total", "tag",
                 "elite")

    def __init__(self, kind, pos, delay=0.0, tag=None, elite=False):
        self.kind = kind
        self.pos = (float(pos[0]), float(pos[1]))
        self.wait = float(delay)
        self.telegraph = config.ENEMY_PORTAL_TIME
        self.total = self.wait + self.telegraph
        self.t = self.total
        self.tag = tag
        self.elite = elite


def spawn_enemy(game, kind, pos):
    """Materialize an enemy right now. The wave director (§7.2) schedules
    spawns through queue_spawn instead."""
    e = ENEMY_TYPES[kind](game, pos)
    game.enemies.append(e)
    return e


def queue_spawn(game, kind, pos, delay=0.0, tag=None, elite=False):
    """Schedule one spawn order: `delay` seconds of stagger, then the
    portal telegraph, then materialization."""
    game.portals.append(Portal(kind, pos, delay, tag=tag, elite=elite))


def update_portals(game, dt):
    for p in list(game.portals):
        p.t -= dt
        if p.t <= 0.0:
            game.portals.remove(p)
            e = spawn_enemy(game, p.kind, p.pos)
            if p.tag is not None:
                e.tag = p.tag
            if p.elite:
                apply_elite(e)


def update_enemies(game, dt):
    for e in list(game.enemies):
        if isinstance(e, Enemy):
            e.update(game, dt)
    survivors = []
    for e in game.enemies:
        if e.alive:
            survivors.append(e)
        elif isinstance(e, Enemy):
            # Death burst (§8.3): 14 sparks + 3 slow wisps, enemy color.
            game.fx.burst(e.pos, e.color, 14, life=0.40)
            game.fx.burst(e.pos, e.color, 3, life=0.40,
                          speed_lo=20.0, speed_hi=60.0)
    game.enemies = survivors


# --- rendering (§8.4 telegraph language; Night City chassis, spec §4) ---
#
# Telegraph geometry, pulse timing, and hitboxes are unchanged from the
# original pass; only the chassis art and colors are retoned. Bodies stay
# dark with blazing optics so they pop against the dark asphalt.
#
# Per-enemy telegraph/body drawing is a method on Enemy; the per-kind
# chassis art is an overridden hook on each subclass.

def _pulse(progress):
    """Three pulses across a windup, peaking at 33 / 66 / 100 %."""
    phase = (progress * 3.0) % 1.0
    return max(0.0, 1.0 - phase * 2.5)


def _tele_color(intensity):
    base = config.TELEGRAPH_RED
    dim = (96, 26, 26)
    return tuple(int(dim[i] + (base[i] - dim[i]) * intensity) for i in range(3))


def _sector_pts(center, facing, r, arc_deg, steps=14):
    pts = [center]
    half = math.radians(arc_deg) / 2.0
    for i in range(steps + 1):
        a = facing - half + (2.0 * half) * i / steps
        pts.append((center[0] + math.cos(a) * r, center[1] + math.sin(a) * r))
    return pts


def render(game, screen, offset):
    """Draw portals, then every windup telegraph, then every body.

    The per-enemy halves are Enemy methods; the isinstance filters
    keep the DummyTarget stand-ins that tests inject into game.enemies
    out of the draw.
    """
    ox, oy = offset
    _render_portals(game, screen, ox, oy)
    for e in game.enemies:
        if isinstance(e, Enemy):
            e._render_telegraph(screen, ox, oy)
    for e in game.enemies:
        if isinstance(e, Enemy):
            e._render_aura(game, screen, ox, oy)
            e._render_body(game, screen, ox, oy)


def _render_portals(game, screen, ox, oy):
    for p in game.portals:
        elapsed = p.total - p.t
        if elapsed < p.wait or p.telegraph <= 0.0:
            continue  # stagger wait: the telegraph has not started
        prog = min(1.0, (elapsed - p.wait) / p.telegraph)
        x = int(p.pos[0]) + ox
        y = int(p.pos[1]) + oy
        r = int(6 + 26 * prog)
        # neon restyle: dim outer halo + amber ring + warm core glyph
        pygame.draw.circle(screen, theme.dim(config.PORTAL_COLOR, 0.30),
                           (x, y), r + 3, 1)
        pygame.draw.circle(screen, config.PORTAL_COLOR, (x, y), r, 2)
        pygame.draw.circle(screen, config.PORTAL_CORE, (x, y),
                           max(1, int(r * 0.5)), 1)
        for i in range(4):
            a = prog * 2.0 * math.pi + i * math.pi / 2.0
            p1 = (x + int(math.cos(a) * (r - 4)), y + int(math.sin(a) * (r - 4)))
            p2 = (x + int(math.cos(a) * (r + 4)), y + int(math.sin(a) * (r + 4)))
            pygame.draw.line(screen, config.PORTAL_CORE, p1, p2, 1)