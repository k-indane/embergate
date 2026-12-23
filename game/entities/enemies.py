"""Enemy entities: shared FSM skeleton plus the roster kinds.

GAME_DESIGN.md §6. One Enemy base owns the shared rules (§6.1): think
ticks staggered by eid, separation steering, wall/pillar push-out with
stuck jitter, threat scanning, FLINCH from stagger only, spawn
portal -> SPAWN materialization, the global two-token WINDUP cap, and
the per-enemy dodge rate limit. Subclasses own bands, attacks, and
evade triggers (§6.2-§6.4).

Roster expansion (FULL_GAME_DESIGN.md §9): beyond the three demo
archetypes and the Warden, the roster carries Cinder, Bulwark, Siphon,
Splitter (+ Shardling offspring), Hookline, Deadbolt, and Nexus. Every
kind also owns a personality: a TAUNTS line pool and a VOICE trill cue.
The base class runs the taunt-caption system (small text above the
head, capped globally) and calls each kind's hooks on materialization,
death, windup, and render.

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
import random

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
    # Personality (FULL_GAME_DESIGN.md §9): taunt line pool + the
    # signature voice trill played on materialization and on each
    # caption. Kinds without a pool simply never caption.
    TAUNTS = ()
    VOICE = None
    # Windup telegraph sound per attack name; base keeps the demo trio.
    ATTACK_SOUNDS = {"orb": "orb_windup", "slam": "slam_windup",
                     "charge": "charge_scrape"}
    # ATTACK-phase impact flash: None, or ("sector", radius, arc_deg)
    # or ("circle", radius). Drawn by the base telegraph pass.
    ATTACK_FLASH = None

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

        # Taunt captions: a private RNG seeded off the run seed + eid so
        # caption draws never touch game.rng (simulation determinism is
        # untouched); the first greeting lands after TAUNT_FIRST_RANGE.
        self._taunt_rng = random.Random(
            (getattr(game, "run_seed", 0) * 1000003 + self.eid * 7919)
            & 0x7FFFFFFF)
        self.taunt_t = self._taunt_rng.uniform(*config.TAUNT_FIRST_RANGE)
        self.taunt_line = ""
        self.taunt_left = 0.0
        self._taunt_idx = -1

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
        self._tick_taunt(game, dt)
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

    # --- taunt captions (FULL_GAME_DESIGN.md §9) ---

    def _tick_taunt(self, game, dt):
        """Caption lifecycle: count down an active line; when idle, wait
        out the gap, then speak if the floor has room for one more voice.
        Committed sequences and SPAWN stay quiet — captions read best
        between attacks."""
        if self.taunt_left > 0.0:
            self.taunt_left = max(0.0, self.taunt_left - dt)
            if self.taunt_left <= 0.0:
                self.taunt_line = ""
            return
        if self.state == SPAWN or self.state in _COMMITTED:
            return
        self.taunt_t -= dt
        if self.taunt_t > 0.0:
            return
        if not self._taunt_slots_free(game):
            self.taunt_t = config.TAUNT_RETRY  # someone else is talking
            return
        self._speak(game)

    def _taunt_slots_free(self, game):
        active = sum(1 for e in game.enemies
                     if e is not self and getattr(e, "taunt_left", 0.0) > 0.0)
        return active < config.TAUNT_MAX_ACTIVE

    def _speak(self, game):
        pool = self.TAUNTS
        if not pool:
            self.taunt_t = 5.0
            return
        idx = self._taunt_rng.randrange(len(pool))
        if len(pool) > 1:
            while idx == self._taunt_idx:
                idx = self._taunt_rng.randrange(len(pool))
        self._taunt_idx = idx
        self.taunt_line = pool[idx]
        self.taunt_left = config.TAUNT_TIME
        if self.VOICE:
            audio.play(self.VOICE)
        gap = self._taunt_rng.uniform(*config.TAUNT_GAP_RANGE)
        if self.elite:
            gap *= config.TAUNT_ELITE_INTERVAL_MULT
        self.taunt_t = gap

    def on_death(self, game):
        """Death-time hook (Cinder detonates, Splitter divides). Called
        by the death sweep in update_enemies before the body is removed."""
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
        cue = self.ATTACK_SOUNDS.get(attack)
        if cue:
            audio.play(cue)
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
            self._render_attack_flash(screen, ox, oy)
            return
        prog = self.state_t / self.windup_total if self.windup_total > 0 else 1.0
        inten = _pulse(prog)
        color = _tele_color(0.35 + 0.65 * inten)
        width = 1 + int(3 * inten)
        x = int(self.pos[0]) + ox
        y = int(self.pos[1]) + oy
        self._draw_windup_shape(screen, ox, oy, prog, color, width, x, y)

    def _render_attack_flash(self, screen, ox, oy):
        """ATTACK-phase impact flash from the kind's ATTACK_FLASH table:
        ("sector", radius, arc_deg) or ("circle", radius)."""
        if self.state != ATTACK or self.ATTACK_FLASH is None:
            return
        spec = self.ATTACK_FLASH
        if spec[0] == "sector":
            pts = [(int(x) + ox, int(y) + oy) for x, y in
                   _sector_pts(self.pos, self.facing, spec[1], spec[2])]
            pygame.draw.polygon(screen, _tele_color(0.55), pts)  # impact flash
            pygame.draw.polygon(screen, config.TELEGRAPH_RED, pts, 3)
        elif spec[0] == "circle":
            x = int(self.pos[0]) + ox
            y = int(self.pos[1]) + oy
            r = int(spec[1])
            pygame.draw.circle(screen, _tele_color(0.55), (x, y), r)
            pygame.draw.circle(screen, config.TELEGRAPH_RED, (x, y), r, 3)

    def _draw_windup_shape(self, screen, ox, oy, prog, color, width, x, y):
        """Telegraph geometry per attack. Base covers the demo four;
        roster kinds override and may call super() for shared shapes."""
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

    def _render_overlay(self, game, screen, ox, oy):
        """Per-kind post-body overlay hook (Siphon's beam, Hookline's
        chain, ...). Default: nothing."""
        return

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
    VOICE = "voice_hexcaller"
    # Arrogant cult-technician: the orb does the looking, he does the
    # condescending.
    TAUNTS = (
        "the orb sees for you",
        "your aura is mediocre",
        "kneel and be parsed",
        "the violet calculus always wins",
        "you were calculated to fall",
    )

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
    ATTACK_FLASH = ("sector", config.ACOL_SLAM_RADIUS, config.ACOL_SLAM_ARC)
    VOICE = "voice_acolyte"
    # Booming foundry-preacher: declares, doesn't banter.
    TAUNTS = (
        "THE FOUNDRY REMEMBERS",
        "stand still, it is faster",
        "I have counted your bones",
        "weak. my anvil is stronger.",
        "you come to the furnace?",
    )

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
    VOICE = "voice_warden"
    BAR_NAME = "THE WARDEN"
    # The gate itself: terse, monumental, final.
    TAUNTS = (
        "I am the gate",
        "you knock. briefly.",
        "the wall remembers you",
        "stand. and be judged.",
        "all who pass are weighed",
    )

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
        # Gatekeeper room (mid-run): a scaled-down check, not the final
        # gate itself — less HP, softer hits (long-run addendum).
        if getattr(game, "gatekeeper", False):
            self.hp *= config.WARDEN_GATEKEEPER_HP_MULT
            self.max_hp = self.hp
            self._last_hp = self.hp
            self.dmg_mult *= config.WARDEN_GATEKEEPER_DMG_MULT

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
        # The gate speaks for the first and last time.
        self.taunt_line = "I am the gate"
        self.taunt_left = config.TAUNT_TIME + 0.6
        self.taunt_t = 8.0


class Emberwright(Enemy):
    """THE EMBERWRIGHT — the final boss of room 20 (2026-12-21
    operator addendum): the smith who forged every gate in the run.

    A unique chassis — furnace torso over a crucible core, anvil
    pauldrons, a forge-hammer, and the gate-frames of every door the
    runner broke orbiting his back — with three acts and seven moves:

    1. Anvil Slam      the hammer sweep (sector melee, wide arc).
    2. Gate-Shard Volley  a parryable fan of forge shards — the run's
       ricochet mechanic answers it: a dodge bats them back.
    3. Temper Strike   a committed dash trailing fire; the wall stop
       staggers him (the punish window, the charge's contract).
    4. Forge Nova      (act 2) the crucible vents: an expanding ring
       bands the room — dodge i-frames pass through it.
    5. Shard Call      (act 2) the orbiting gate-frames give birth to
       shard sentinels (capped: the duel stays a duel).
    6. Meteor Forge    (act 3) telegraphed impacts rain and leave
       ember pools.
    7. The Making      (<15% HP) the last-act hammer chain.

    Harder than any boss before: ~1.5x the Warden's HP at default
    settings, three escalating acts, and a spoken intro (the room's
    cutscene owns his entrance; the wave plan carries no orders).
    """

    KIND = "emberwright"
    COLOR = config.EMBERWRIGHT_COLOR
    CHASSIS_TONE = (40, 35, 32)     # dark iron — the forge glows within
    EVADE_CHANCE_DEFAULT = 0.0      # the smith does not dodge; he tanks
    RICOCHET_PROJECTILES = True     # the shard volley is parryable (§3.3)
    VOICE = "voice_emberwright"
    BAR_NAME = "THE EMBERWRIGHT"
    bar_color = config.EMBERWRIGHT_COLOR
    PHASE_MARKS = (config.EMBERWRIGHT_PHASE2_AT,
                   config.EMBERWRIGHT_PHASE3_AT)
    ATTACK_FLASH = ("sector", config.EMBERWRIGHT_SLAM_RADIUS,
                    config.EMBERWRIGHT_SLAM_ARC)
    ATTACK_SOUNDS = {"slam": "slam_windup", "volley": "shard_volley",
                     "strike": "charge_scrape", "nova": "forge_nova",
                     "summon": "gate_call", "meteor": "meteor_wind"}
    # The smith's voice: scripture and workshop, measured, respectful
    # of strength. He is not cruel — he is the keeper of the last gate.
    TAUNTS = (
        "every gate I forge ends here",
        "you are the flaw in my work",
        "I tempered these halls in fire and stubbornness",
        "the anvil does not ask the metal",
        "you have been loud, runner",
        "I counted every door you broke. proudly.",
        "fire does not hate the forge. it answers.",
        "walk softer, little unmaking",
    )
    PHASE_NAMES = {2: "THE REFORGING", 3: "WHITE-HOT"}
    PHASE_LINES = {
        2: ("I will reforge what you unmade.",
            "Let there be another gate."),
        3: ("You have been very loud, runner. "
            "Let me make you quiet.",),
    }
    DEATH_LINE = "carry it well. — the last gate opens."

    def __init__(self, game, pos):
        super().__init__(game, pos)
        s = getattr(game, "settings", None)
        self.power = (float(getattr(s, "boss_power", 1.2))
                      if s is not None else 1.0)
        self.hp = float(config.ACOL_HP * status_mult(game)
                        * config.EMBERWRIGHT_HP_MULT * self.power)
        self.max_hp = self.hp
        self._last_hp = self.hp
        self.radius = config.ACOL_RADIUS * config.EMBERWRIGHT_SIZE_MULT
        self.dmg_mult = config.EMBERWRIGHT_DMG_MULT * self.power
        self.boss = True
        self.phase = 1
        self.making = False
        self._chain = False
        self.cds = {"slam": 0.0, "volley": 0.0, "strike": 0.0,
                    "nova": 0.0, "summon": 0.0, "meteor": 0.0}
        # move state
        self.nova_r = 0.0
        self.nova_hit = False
        self.trail_t = 0.0
        self._hammer_swing = 0.0   # cosmetic: hammer angle offset

    # --- acts ----------------------------------------------------------------

    def update(self, game, dt):
        super().update(game, dt)
        if not self.alive:
            return
        frac = self.hp / max(1e-6, self.max_hp)
        if self.phase == 1 and frac <= config.EMBERWRIGHT_PHASE2_AT:
            self._enter_phase(game, 2)
        elif self.phase == 2 and frac <= config.EMBERWRIGHT_PHASE3_AT:
            self._enter_phase(game, 3)
        if (self.phase >= 3 and not self.making
                and frac <= config.EMBERWRIGHT_MAKING_AT):
            self._the_making(game)

    def _enter_phase(self, game, phase):
        """Act break: a stinger (burst, ring, shake, toll) and a spoken
        line — the boss bar's PHASE_MARKS ticks are where these land."""
        self.phase = phase
        accent = (config.EMBERWRIGHT_PHASE3_COLOR if phase == 3
                  else config.EMBERWRIGHT_COLOR)
        self.color = accent
        self.bar_color = accent
        if phase == 3:
            self.speed_mult *= 1.15
        game.fx.burst(self.pos, accent, 26, life=0.55)
        game.fx.ring(self.pos, self.radius + 26.0, accent, life=0.40)
        game.add_shake(6.0, 0.40)
        audio.play("phase_break")
        line = self._taunt_rng.choice(self.PHASE_LINES[phase])
        self.taunt_line = line
        self.taunt_left = config.TAUNT_TIME + 1.4
        self.taunt_t = 7.0
        game.fx.float_text(self.pos, self.PHASE_NAMES[phase], accent)

    def _the_making(self, game):
        """The last act's desperation: slams can chain immediately."""
        self.making = True
        self._chain = True
        game.fx.float_text(self.pos, "THE MAKING",
                           config.EMBERWRIGHT_PHASE3_COLOR)
        audio.play("phase_break")

    def on_death(self, game):
        """His gates collapse with him: every shard sentinel falls, and
        the smith speaks the last line."""
        for e in game.enemies:
            if (e is not self and e.alive
                    and getattr(e, "KIND", "") == "shardling"):
                e.alive = False
        game.fx.float_text(self.pos, self.DEATH_LINE,
                           config.EMBERWRIGHT_CORE_COLOR)
        audio.play("phase_break")

    # --- movement bands -------------------------------------------------------

    def _choose_movement(self, game, dist):
        if dist > 400.0:
            self._enter_state(APPROACH)
        else:
            self._enter_state(STRAFE)

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        if self.state == APPROACH:
            self.vel = vscale(axis, config.EMBERWRIGHT_WALK)
            return
        # orbit the forge line at the strafe radius, correcting radially
        self.flip_t -= dt
        if self.flip_t <= 0.0:
            self.orbit_dir *= -1.0
            self.flip_t = 2.8
        tangent = (-axis[1] * self.orbit_dir, axis[0] * self.orbit_dir)
        err = d - config.EMBERWRIGHT_STRAFE_RADIUS
        radial = clamp(err * 1.6, -config.EMBERWRIGHT_STRAFE_SPEED,
                       config.EMBERWRIGHT_STRAFE_SPEED)
        self.vel = vadd(vscale(tangent, config.EMBERWRIGHT_STRAFE_SPEED),
                        vscale(axis, radial))

    # --- attack selection (priority: close melee first, acts gate the rest) ---

    def _try_attack(self, game, dist):
        if self.stagger_t > 0.0:
            return False
        token = self._token_available(game)
        if (dist < config.EMBERWRIGHT_SLAM_RANGE
                and self.cds["slam"] <= 0.0 and token):
            self._enter_windup(game, "slam")
            return True
        if (130.0 <= dist <= 430.0 and self.cds["volley"] <= 0.0
                and token):
            self._enter_windup(game, "volley")
            return True
        if (self.phase >= 2 and 160.0 <= dist <= 470.0
                and self.cds["nova"] <= 0.0 and token):
            self._enter_windup(game, "nova")
            return True
        if (self.phase >= 3 and self.cds["meteor"] <= 0.0 and token
                and game.rng.random() < 0.55):
            self._enter_windup(game, "meteor")
            return True
        if (config.EMBERWRIGHT_STRIKE_RANGE_LO <= dist
                <= config.EMBERWRIGHT_STRIKE_RANGE_HI
                and self.cds["strike"] <= 0.0 and token):
            self._enter_windup(game, "strike")
            return True
        if self.phase >= 2 and self.cds["summon"] <= 0.0:
            adds = sum(1 for e in game.enemies
                       if e.alive and getattr(e, "KIND", "") == "shardling")
            if adds < config.EMBERWRIGHT_SUMMON_ALIVE_CAP:
                self._enter_windup(game, "summon")
                return True
        return False

    def _windup_duration(self, attack):
        return {
            "slam": config.EMBERWRIGHT_SLAM_WINDUP,
            "volley": config.EMBERWRIGHT_SHARD_WINDUP,
            "strike": config.EMBERWRIGHT_STRIKE_WINDUP,
            "nova": config.EMBERWRIGHT_NOVA_WINDUP,
            "summon": 0.60,
            "meteor": config.EMBERWRIGHT_METEOR_WINDUP,
        }[attack]

    def _attack_cooldown(self, attack):
        base = {
            "slam": config.EMBERWRIGHT_SLAM_CD,
            "volley": config.EMBERWRIGHT_SHARD_CD,
            "strike": config.EMBERWRIGHT_STRIKE_CD,
            "nova": config.EMBERWRIGHT_NOVA_CD,
            "summon": config.EMBERWRIGHT_SUMMON_CD,
            "meteor": config.EMBERWRIGHT_METEOR_CD,
        }[attack]
        if self.phase >= 3:
            base *= config.EMBERWRIGHT_PHASE3_CD_MULT
        return base

    def _finish_windup(self, game):
        a = self.attack
        if a == "slam":
            game.add_shake(4.0, 0.12)
            self._enter_attack(game, config.EMBERWRIGHT_SLAM_ACTIVE)
        elif a == "volley":
            self._fire_volley(game)
            self._enter_attack(game, 0.12)
        elif a == "strike":
            self.trail_t = 0.0
            self._enter_attack(game, config.EMBERWRIGHT_STRIKE_TIME)
        elif a == "nova":
            self.nova_r = 0.0
            self.nova_hit = False
            audio.play("forge_nova")
            self._enter_attack(game, config.EMBERWRIGHT_NOVA_TIME)
        elif a == "summon":
            self._call_shards(game)
            self._enter_attack(game, 0.20)
        elif a == "meteor":
            self._rain_meteors(game)
            self._enter_attack(game, 0.25)

    def _tick_attack(self, game, dt):
        self.state_t += dt
        a = self.attack
        if a == "slam":
            self.vel = (0.0, 0.0)
            self._physics(game, dt)
            self._slam_contact(game)
            if self.state_t >= self.active_total:
                self._after_slam(game)
        elif a == "volley":
            self.vel = (0.0, 0.0)
            self._physics(game, dt)
            if self.state_t >= self.active_total:
                self._enter_recover(game, 0.40)
        elif a == "strike":
            self.vel = vscale(self.locked_dir,
                              config.EMBERWRIGHT_STRIKE_SPEED)
            prev = self.pos
            self._physics(game, dt)
            self._trail_drop(game, dt)
            self._strike_contact(game, prev)
            if self._dash_blocked(prev, config.EMBERWRIGHT_STRIKE_SPEED):
                self._strike_wall_stop(game)
            elif self.state_t >= self.active_total:
                self._enter_recover(game, 0.45)
        elif a == "nova":
            self.vel = (0.0, 0.0)
            self._physics(game, dt)
            span = config.EMBERWRIGHT_NOVA_TIME
            self.nova_r = (config.EMBERWRIGHT_NOVA_MAX
                           * min(1.0, self.state_t / span))
            self._nova_band(game)
            if self.state_t >= span:
                self._enter_recover(game, 0.55)
        else:  # summon / meteor: the effect already fired
            self.vel = (0.0, 0.0)
            self._physics(game, dt)
            if self.state_t >= self.active_total:
                self._enter_recover(game, 0.50)

    # --- move 1: the anvil slam ------------------------------------------------

    def _slam_contact(self, game):
        if self.hit_done:
            return
        p = game.player
        if not p.alive:
            return
        if sector_overlap(self.pos, self.facing,
                          config.EMBERWRIGHT_SLAM_RADIUS,
                          config.EMBERWRIGHT_SLAM_ARC, 0.0, p.pos):
            self.hit_done = True
            away = vsub(p.pos, self.pos)
            if vlength(away) < 0.001:
                away = self.locked_dir
            combat.damage_player(game, config.EMBERWRIGHT_SLAM_DAMAGE,
                                 kb_dir=away, owner=self,
                                 knockback=config.EMBERWRIGHT_SLAM_KB)
            game.add_shake(5.0, 0.18)
            game.fx.ring(self.pos, config.EMBERWRIGHT_SLAM_RADIUS * 0.8,
                         config.EMBERWRIGHT_CORE_COLOR, life=0.25)
            audio.play("charge_thud")

    def _after_slam(self, game):
        """The Making: in the last act the hammer can fall twice."""
        if (self._chain
                and game.rng.random() < config.EMBERWRIGHT_MAKING_CHAIN_CHANCE
                and self._token_available(game)):
            self._chain = False
            self._enter_windup(game, "slam")
            return
        self._enter_recover(game, config.EMBERWRIGHT_SLAM_RECOVER)

    # --- move 2: the gate-shard volley ------------------------------------------

    def _fire_volley(self, game):
        count = config.EMBERWRIGHT_SHARD_COUNT[self.phase - 1]
        base = angle_to(self.pos, game.player.pos)
        spread = math.radians(config.EMBERWRIGHT_SHARD_SPREAD)
        audio.play("shard_volley")
        for i in range(count):
            k = 0.0 if count == 1 else (i / (count - 1.0) - 0.5)
            a = base + spread * k
            d = (math.cos(a), math.sin(a))
            pos = vadd(self.pos,
                       vscale(d, self.radius + config.EMBERWRIGHT_SHARD_RADIUS + 3.0))
            game.projectiles.append(Projectile(
                pos=pos,
                vel=vscale(d, config.EMBERWRIGHT_SHARD_SPEED),
                radius=config.EMBERWRIGHT_SHARD_RADIUS,
                damage=config.EMBERWRIGHT_SHARD_DAMAGE,
                knockback=config.EMBERWRIGHT_SHARD_KB,
                owner="enemy",
                lifetime=config.EMBERWRIGHT_SHARD_LIFETIME,
                owner_ref=self,
                color=config.EMBERWRIGHT_SHARD_COLOR,
                ricochet=self.RICOCHET_PROJECTILES,
            ))
        game.fx.burst(self.pos, config.EMBERWRIGHT_SHARD_COLOR, 8,
                      life=0.2)

    # --- move 3: the temper strike ------------------------------------------------

    def _trail_drop(self, game, dt):
        self.trail_t -= dt
        if self.trail_t > 0.0:
            return
        self.trail_t = config.EMBERWRIGHT_STRIKE_TRAIL_EVERY
        game.zones.append({
            "kind": "scorch",
            "pos": self.pos,
            "radius": config.EMBERWRIGHT_TRAIL_RADIUS,
            "life": config.EMBERWRIGHT_TRAIL_LIFE,
            "total_life": config.EMBERWRIGHT_TRAIL_LIFE,
            "tick_every": config.EMBERWRIGHT_TRAIL_TICK,
            "tick_dmg": config.EMBERWRIGHT_TRAIL_DAMAGE,
            "next": config.EMBERWRIGHT_TRAIL_TICK,
            "owner": self,
        })

    def _strike_contact(self, game, prev):
        if self.hit_done:
            return
        p = game.player
        if not p.alive:
            return
        if point_seg_dist(p.pos, prev, self.pos) <= p.radius + self.radius:
            self.hit_done = True
            combat.damage_player(game, config.EMBERWRIGHT_STRIKE_DAMAGE,
                                 kb_dir=self.locked_dir, owner=self,
                                 knockback=config.EMBERWRIGHT_STRIKE_KB)
            game.add_shake(4.0, 0.15)

    def _strike_wall_stop(self, game):
        self.vel = (0.0, 0.0)
        combat.apply_effects(self, ("stagger:0.30",))
        game.add_shake(5.0, 0.15)
        game.fx.burst(self.pos, config.EMBERWRIGHT_CORE_COLOR, 10,
                      life=0.3)
        audio.play("charge_thud")
        self._enter_recover(game, 0.60)

    # --- move 4: the forge nova -----------------------------------------------------

    def _nova_band(self, game):
        if self.nova_hit:
            return
        p = game.player
        if not p.alive:
            return
        d = vdist(self.pos, p.pos)
        band = config.EMBERWRIGHT_NOVA_BAND + p.radius
        if abs(d - self.nova_r) <= band:
            self.nova_hit = True
            away = vsub(p.pos, self.pos)
            if vlength(away) < 0.001:
                away = (1.0, 0.0)
            combat.damage_player(game, config.EMBERWRIGHT_NOVA_DAMAGE,
                                 kb_dir=away, owner=self,
                                 knockback=config.EMBERWRIGHT_NOVA_KB)
            game.add_shake(5.0, 0.2)

    # --- move 5: the shard call --------------------------------------------------------

    def _call_shards(self, game):
        audio.play("gate_call")
        alive = sum(1 for e in game.enemies
                    if e.alive and getattr(e, "KIND", "") == "shardling")
        n = min(config.EMBERWRIGHT_SUMMON_COUNT,
                max(0, config.EMBERWRIGHT_SUMMON_ALIVE_CAP - alive))
        for i in range(n):
            # the orbiting gate-frames give birth: spawn on their ring
            a = self.facing + math.pi + (i - 0.5) * 1.6
            spot = vadd(self.pos,
                        vscale((math.cos(a), math.sin(a)),
                                self.radius + 34.0))
            spot = game.arena.resolve(spot, 14.0)
            queue_spawn(game, "shardling", spot, delay=0.35 + i * 0.4)
        game.fx.ring(self.pos, self.radius + 30.0,
                     config.EMBERWRIGHT_SHARD_COLOR, life=0.35)

    # --- move 6: the meteor forge ------------------------------------------------------

    def _rain_meteors(self, game):
        """Telegraphed impacts: biased toward the runner's ground with a
        spread, staggered fuses, ember pools on impact (zone kind
        'meteor' — combat.update_zones resolves them)."""
        audio.play("meteor_wind")
        p = game.player
        l, t, r, b = game.arena.play
        pad = config.EMBERWRIGHT_METEOR_RADIUS + 12.0
        for i in range(config.EMBERWRIGHT_METEOR_COUNT):
            # private stream: meteor spread never touches game.rng
            rng = self._taunt_rng
            cx = p.pos[0] + rng.uniform(-170.0, 170.0)
            cy = p.pos[1] + rng.uniform(-130.0, 130.0)
            cx = clamp(cx, l + pad, r - pad)
            cy = clamp(cy, t + pad, b - pad)
            fuse = rng.uniform(*config.EMBERWRIGHT_METEOR_FUSE) \
                + i * 0.22
            game.zones.append({
                "kind": "meteor",
                "pos": (cx, cy),
                "radius": config.EMBERWRIGHT_METEOR_RADIUS,
                "delay": fuse,
                "total_delay": fuse,
                "damage": config.EMBERWRIGHT_METEOR_DAMAGE,
                "knockback": config.EMBERWRIGHT_METEOR_KB,
                "owner": self,
            })
        game.add_shake(3.0, 0.2)

    # --- telegraphs ---------------------------------------------------------------------

    def _draw_windup_shape(self, screen, ox, oy, prog, color, width, x, y):
        a = self.attack
        if a == "slam":
            pts = [(int(px) + ox, int(py) + oy) for px, py in
                   _sector_pts(self.pos, self.facing,
                               config.EMBERWRIGHT_SLAM_RADIUS,
                               config.EMBERWRIGHT_SLAM_ARC)]
            pygame.draw.polygon(screen, _tele_color(0.30), pts)
            pygame.draw.polygon(screen, color, pts, width)
        elif a == "volley":
            # the fan: shard lanes toward the runner, widening with prog
            base = angle_to(self.pos, self.game.player.pos)
            spread = math.radians(config.EMBERWRIGHT_SHARD_SPREAD)
            count = config.EMBERWRIGHT_SHARD_COUNT[self.phase - 1]
            reach = 90.0 + 60.0 * prog
            for i in range(count):
                k = 0.0 if count == 1 else (i / (count - 1.0) - 0.5)
                ang = base + spread * k
                end = (x + int(math.cos(ang) * reach),
                       y + int(math.sin(ang) * reach))
                pygame.draw.line(screen, _tele_color(0.25), (x, y), end, 1)
                pygame.draw.line(screen, _tele_color(0.5 + 0.4 * _pulse(prog)),
                                 (x, y), end, width)
        elif a == "strike":
            length = (config.EMBERWRIGHT_STRIKE_SPEED
                      * config.EMBERWRIGHT_STRIKE_TIME)
            end = (x + int(self.locked_dir[0] * length),
                   y + int(self.locked_dir[1] * length))
            pygame.draw.line(screen, theme.dim(color, 0.4), (x, y), end,
                             width + 2)
            pygame.draw.line(screen, color, (x, y), end, width)
        elif a == "nova":
            # the crucible flares; the vent ring previews at the band
            r = int(16.0 + 30.0 * prog)
            pygame.draw.circle(screen, _tele_color(0.35), (x, y), r)
            pygame.draw.circle(screen, color, (x, y), r, width)
            rr = int(config.EMBERWRIGHT_NOVA_MAX * 0.35 * prog)
            pygame.draw.circle(screen, _tele_color(0.30), (x, y), rr, 1)
        elif a == "summon":
            # the gate-frames on his back blaze open
            for i in range(3):
                ang = self.facing + math.pi + (i - 1) * 1.6
                gx = x + int(math.cos(ang) * (self.radius + 16))
                gy = y + int(math.sin(ang) * (self.radius + 16))
                pygame.draw.circle(screen, _tele_color(0.4 + 0.4 * prog),
                                   (gx, gy), 6 + int(4 * prog), 1)
        elif a == "meteor":
            # the hall's sky opens: a flare over the runner + rim glow
            p = self.game.player
            pygame.draw.circle(screen, _tele_color(0.20),
                               (int(p.pos[0]) + ox, int(p.pos[1]) + oy),
                               int(40.0 + 30.0 * prog), 2)

    # --- overlays -------------------------------------------------------------------------

    def _render_overlay(self, game, screen, ox, oy):
        if self.state != ATTACK:
            return
        x, y = int(self.pos[0]) + ox, int(self.pos[1]) + oy
        if self.attack == "nova":
            # the vent ring: white-gold band sweeping the hall
            r = int(self.nova_r)
            if r > 2:
                band = config.EMBERWRIGHT_NOVA_BAND
                col = config.EMBERWRIGHT_PHASE3_COLOR \
                    if self.phase >= 3 else config.EMBERWRIGHT_CORE_COLOR
                pygame.draw.circle(screen, theme.dim(col, 0.5),
                                   (x, y), max(1, r - band // 2), 2)
                pygame.draw.circle(screen, col, (x, y), r, 3)
                pygame.draw.circle(screen, theme.lighten(col, 0.5),
                                   (x, y), min(r + band // 2,
                                               config.EMBERWRIGHT_NOVA_MAX),
                                   1)
        elif self.attack == "strike":
            # the temper trail glows under the dash
            theme.glow(screen, (x, y), 10, config.EMBERWRIGHT_CORE_COLOR,
                       rings=2, step=4)

    def _render_aura(self, game, screen, ox, oy):
        """The forge aura: a heat ring under the body that quickens with
        the act (the base elite/boss ring reads as the Warden's). In the
        last act it overloads — a white-hot halo radiates off the body
        so the whole smith sits inside visible furnace light."""
        if not self.alive:
            return
        t = game.stats["time"]
        x, y = int(self.pos[0]) + ox, int(self.pos[1]) + oy
        r = int(self.radius) + 7
        col = (config.EMBERWRIGHT_PHASE3_COLOR if self.phase >= 3
               else config.EMBERWRIGHT_AURA_COLOR)
        k = 0.55 + 0.45 * math.sin(t * (3.0 + 1.2 * self.phase))
        pygame.draw.circle(screen, theme.dim(col, 0.30 * k), (x, y), r, 2)
        frames = 3 + self.phase  # the gate-frames orbit faster per act
        for i in range(frames):
            a = t * (0.7 + 0.35 * self.phase) + i * 2.0 * math.pi / frames
            p1 = (x + int(math.cos(a) * (r - 3)),
                  y + int(math.sin(a) * (r - 3)))
            p2 = (x + int(math.cos(a) * (r + 4)),
                  y + int(math.sin(a) * (r + 4)))
            pygame.draw.line(screen, theme.dim(col, 0.75), p1, p2, 1)

    # --- chassis art: the smith himself (detailed character design) -------------------

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        """Furnace torso over a crucible core: dark-iron hull with
        molten veins, an anvil pauldron pair, a smith's helm with a
        vertical slit of fire-light, the forge-hammer (animated swing),
        and the orbiting gate-frames of every door the runner broke."""
        t = game.stats["time"]
        fx_, fy_ = math.cos(self.facing), math.sin(self.facing)
        px_, py_ = -fy_, fx_
        accent = self.color
        core = (config.EMBERWRIGHT_PHASE3_COLOR if self.phase >= 3
                else config.EMBERWRIGHT_CORE_COLOR)
        # The last act's metal runs white-hot: a subtle heat tint over
        # the dark iron. The white-hot read comes from the burning rim,
        # the overloaded core and the radiating halo — NOT from a pale
        # hull fill, which would collapse the silhouette into a blob.
        if self.phase >= 3:
            hull = theme.mix(hull, config.EMBERWRIGHT_PHASE3_COLOR, 0.22)
        # hull
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 2)
        pygame.draw.circle(screen, hull, (x, y), r)
        if flash:
            return
        if self.phase >= 3:
            # white-hot overload: layered heat rings radiate from the
            # hull edge. Drawn here — after the base floor bloom — so
            # the glow reads as furnace light emitted by the body, not
            # a guide ring buried under the grounding shadow. The
            # innermost ring is thick and near-white so it still reads
            # against the meteor telegraphs of the last act.
            for hr, hw, hk in ((4, 4, 0.9), (10, 3, 0.62), (16, 2, 0.42),
                               (22, 1, 0.26)):
                pygame.draw.circle(screen, theme.dim(core, hk), (x, y),
                                   r + hr, hw)
            # white-hot rim: the heated metal's edge glows
            pygame.draw.circle(screen, core, (x, y), r - 1, 2)
        # molten veins: cracks from the core to the rim, pulsing. The
        # floor stays lit so they read as fire in the seams, not dark
        # segment lines, even at the trough of the flicker.
        for i in range(6):
            a = i * math.pi / 3.0 + 0.3
            glow_k = 0.65 + 0.30 * math.sin(t * 5.0 + i * 1.7)
            p1 = (x + int(math.cos(a) * r * 0.30),
                  y + int(math.sin(a) * r * 0.30))
            p2 = (x + int(math.cos(a) * (r - 2)),
                  y + int(math.sin(a) * (r - 2)))
            pygame.draw.line(screen, theme.dim(core, glow_k), p1, p2, 2)
        # furnace torso band: the forge door across the chest, drawn
        # UNDER the core so the crucible reads as a full radial mouth
        band = pygame.Rect(x - int(r * 0.72), y - int(r * 0.10),
                           int(r * 1.44), int(r * 0.42))
        pygame.draw.rect(screen, (58, 52, 48), band)
        pygame.draw.rect(screen, theme.OUTLINE, band, 1)
        pygame.draw.line(screen, theme.dim(core, 0.9),
                         (band.x + 3, band.centery),
                         (band.right - 3, band.centery), 2)
        # crucible core: the furnace mouth (bright, breathing). It
        # overloads act by act — the last act's mouth runs wide.
        pulse = 0.75 + 0.25 * math.sin(t * (4.0 + self.phase))
        cr = max(4, int(r * (0.30 + 0.05 * self.phase)))
        pygame.draw.circle(screen, theme.dim(core, 0.85), (x, y), cr)
        pygame.draw.circle(screen, theme.lighten(core, 0.35), (x, y),
                           max(2, int(cr * pulse)))
        pygame.draw.circle(screen, (255, 250, 235), (x, y),
                           max(1, int(cr * 0.4)))
        theme.glow(screen, (x, y), cr, core,
                   rings=3 if self.phase >= 3 else 2,
                   step=6 if self.phase >= 3 else 4)
        # anvil pauldrons: angular steel shoulders with a gold top edge
        for sgn in (1, -1):
            sx = x + px_ * sgn * r * 0.78
            sy = y + py_ * sgn * r * 0.78
            plate = [(int(sx - fx_ * 7 - px_ * sgn * 9),
                      int(sy - fy_ * 7 - py_ * sgn * 9)),
                     (int(sx + fx_ * 5 - px_ * sgn * 11),
                      int(sy + fy_ * 5 - py_ * sgn * 11)),
                     (int(sx + fx_ * 9 + px_ * sgn * 4),
                      int(sy + fy_ * 9 + py_ * sgn * 4)),
                     (int(sx - fx_ * 4 + px_ * sgn * 10),
                      int(sy - fy_ * 4 + py_ * sgn * 10))]
            pygame.draw.polygon(screen, (72, 66, 60), plate)
            pygame.draw.polygon(screen, theme.OUTLINE, plate, 1)
            pygame.draw.line(screen, theme.GOLD_BRIGHT, plate[0], plate[1], 2)
        # smith's helm: crest ridge + the vertical slit of fire-light
        hx = x + int(fx_ * r * 0.42)
        hy = y + int(fy_ * r * 0.42)
        pygame.draw.line(screen, (96, 88, 80),
                         (hx - int(px_ * r * 0.30), hy - int(py_ * r * 0.30)),
                         (hx + int(px_ * r * 0.30), hy + int(py_ * r * 0.30)),
                         3)
        slit_glow = 0.7 + 0.3 * math.sin(t * 6.0)
        pygame.draw.line(screen, theme.dim(core, slit_glow),
                         (hx - int(px_ * r * 0.22) + int(fx_ * 3),
                          hy - int(py_ * r * 0.22) + int(fy_ * 3)),
                         (hx + int(px_ * r * 0.22) + int(fx_ * 3),
                          hy + int(py_ * r * 0.22) + int(fy_ * 3)), 3)
        pygame.draw.line(screen, (255, 246, 224),
                         (hx - int(px_ * r * 0.12) + int(fx_ * 4),
                          hy - int(py_ * r * 0.12) + int(fy_ * 4)),
                         (hx + int(px_ * r * 0.12) + int(fx_ * 4),
                          hy + int(py_ * r * 0.12) + int(fy_ * 4)), 1)
        # the forge-hammer: swing animated off the windup/attack phase
        swing = self._hammer_offset(game)
        ha = self.facing + swing
        hand = (x + int(math.cos(ha) * r * 0.55),
                y + int(math.sin(ha) * r * 0.55))
        head_c = (x + int(math.cos(ha) * (r + 12)),
                  y + int(math.sin(ha) * (r + 12)))
        pygame.draw.line(screen, (86, 74, 58), hand, head_c, 4)  # haft
        pygame.draw.line(screen, (140, 120, 92), hand, head_c, 1)
        # head: steel block with a gold band and a hot edge
        perp = (-math.sin(ha), math.cos(ha))
        hwx, hwy = math.cos(ha) * 7, math.sin(ha) * 7
        block = [(int(head_c[0] - hwx + perp[0] * 9),
                  int(head_c[1] - hwy + perp[1] * 9)),
                 (int(head_c[0] + hwx + perp[0] * 9),
                  int(head_c[1] + hwy + perp[1] * 9)),
                 (int(head_c[0] + hwx - perp[0] * 9),
                  int(head_c[1] + hwy - perp[1] * 9)),
                 (int(head_c[0] - hwx - perp[0] * 9),
                  int(head_c[1] - hwy - perp[1] * 9))]
        pygame.draw.polygon(screen, (96, 100, 108), block)
        pygame.draw.polygon(screen, theme.OUTLINE, block, 1)
        pygame.draw.line(screen, theme.GOLD_BRIGHT, block[0], block[1], 2)
        pygame.draw.line(screen, theme.dim(core, 0.9), block[2], block[3], 2)
        # the orbiting gate-frames: doors he forged, doors the runner
        # broke — they ride his back and quicken with the act
        frames = 3 + self.phase
        for i in range(frames):
            a = t * (0.7 + 0.35 * self.phase) + i * 2.0 * math.pi / frames
            gx = x + int(math.cos(a) * (r + 15))
            gy = y + int(math.sin(a) * (r + 15))
            w, h = 5, 8
            col = theme.dim(config.EMBERWRIGHT_SHARD_COLOR,
                            0.5 + 0.3 * math.sin(t * 3.0 + i))
            pygame.draw.rect(screen, col, (gx - w, gy - h, w * 2, h), 1)
            pygame.draw.line(screen, col, (gx - w, gy - h),
                             (gx + w, gy - h), 1)

    def _hammer_offset(self, game):
        """Cosmetic swing: raised through the windup, fallen through
        the slam/strike attack, at rest otherwise."""
        if self.state == WINDUP and self.attack in ("slam", "strike"):
            prog = (self.state_t / self.windup_total
                    if self.windup_total > 0 else 1.0)
            return -1.1 * prog          # raised back over the shoulder
        if self.state == ATTACK and self.attack in ("slam", "strike"):
            prog = (self.state_t / self.active_total
                    if self.active_total > 0 else 1.0)
            return -1.1 + 1.9 * min(1.0, prog * 2.2)   # fallen forward
        return 0.35                      # at rest, resting on the shoulder


class Stalker(Enemy):
    """Fast melee skirmisher (§6.4). Orbit footsies, committed lunge
    lines, projectile-hop evade."""

    KIND = "stalker"
    COLOR = config.STALK_COLOR
    CHASSIS_TONE = theme.CHASSIS_DARK
    EVADE_CHANCE_DEFAULT = config.STALK_EVADE_CHANCE
    VOICE = "voice_stalker"
    # Twitchy insect skitter: all speed, no manners.
    TAUNTS = (
        "too slow too slow too slow",
        "the biting is the fun part",
        "we count your ribs later",
        "skitter — gotcha?",
        "your sprint is cute",
    )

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


class Cinder(Enemy):
    """Unstable suicide racer: sprints in on a weaving line, lights its
    fuse up close, and detonates in a ring that leaves a scorch pool.
    Killing it does not defuse it — the dead-man's switch still goes
    off, smaller."""

    KIND = "cinder"
    COLOR = config.CINDER_COLOR
    CHASSIS_TONE = theme.CHASSIS_AMBER_DARK
    EVADE_CHANCE_DEFAULT = 0.0
    ATTACK_SOUNDS = {"fuse": "cinder_fuse"}
    VOICE = "voice_cinder"
    # Manic showman: counts itself up to the boom.
    TAUNTS = (
        "one more step = one big boom",
        "I am the fireworks",
        "huggies!! (explosive)",
        "tick. tick. TICK—",
        "you look flammable",
    )

    def __init__(self, game, pos):
        super().__init__(game, pos)
        self.hp = float(config.CINDER_HP * status_mult(game))
        self.radius = config.CINDER_RADIUS
        self.cds = {"fuse": 0.0}
        self._last_hp = self.hp
        self._detonated = False

    # --- movement: a committed weaving line ---

    def _choose_movement(self, game, dist):
        self._enter_state(APPROACH)

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        perp = (-axis[1], axis[0])
        weave = math.sin(game.stats["time"] * 9.0 + self.eid) * 0.35
        self.vel = vadd(vscale(axis, config.CINDER_WALK),
                        vscale(perp, config.CINDER_WALK * weave))

    # --- attack: the one-way fuse ---

    def _try_attack(self, game, dist):
        if (dist < config.CINDER_FUSE_RANGE
                and self.cds.get("fuse", 0.0) <= 0.0
                and self._token_available(game)):
            self._enter_windup(game, "fuse")
            return True
        return False

    def _windup_duration(self, attack):
        return config.CINDER_FUSE_WINDUP

    def _attack_cooldown(self, attack):
        return 999.0  # the fuse is a one-way trip

    def _finish_windup(self, game):
        self._detonate(game, config.CINDER_BLAST_RADIUS,
                      config.CINDER_BLAST_DAMAGE)
        self.alive = False  # self-destruct; the death sweep cleans up

    def _detonate(self, game, radius, damage):
        if self._detonated:
            return
        self._detonated = True
        p = game.player
        away = vsub(p.pos, self.pos)
        d = vlength(away)
        if p.alive and d <= radius + p.radius:
            combat.damage_player(game, damage,
                                 kb_dir=away if d > 0.001 else (1.0, 0.0),
                                 owner=self, knockback=config.CINDER_BLAST_KB)
        game.add_shake(5.0, 0.22)
        audio.play("cinder_boom")
        game.fx.burst(self.pos, config.CINDER_COLOR, 18, life=0.45)
        game.fx.ring(self.pos, radius, config.CINDER_COLOR, life=0.30)
        game.zones.append({
            "kind": "scorch",
            "pos": self.pos,
            "radius": config.CINDER_SCORCH_RADIUS,
            "life": config.CINDER_SCORCH_LIFE,
            "total_life": config.CINDER_SCORCH_LIFE,
            "tick_every": config.CINDER_SCORCH_TICK,
            "tick_dmg": config.CINDER_SCORCH_DAMAGE,
            "next": config.CINDER_SCORCH_TICK,
            "owner": self,
        })

    def on_death(self, game):
        # Killed by the player: the dead-man's switch still goes off.
        self._detonate(game, config.CINDER_DEATH_RADIUS,
                      config.CINDER_DEATH_DAMAGE)

    # --- telegraph: the blast ring fills as the fuse burns ---

    def _draw_windup_shape(self, screen, ox, oy, prog, color, width, x, y):
        r = max(3, int(config.CINDER_BLAST_RADIUS * prog))
        blink = 0.5 + 0.5 * math.sin(prog * 34.0)
        pygame.draw.circle(screen, _tele_color(0.12 + 0.22 * blink),
                           (x, y), r)
        pygame.draw.circle(screen, color, (x, y), r, width)
        pygame.draw.circle(screen, _tele_color(0.6), (x, y),
                           max(2, int(r * 0.35)), 1)

    # --- chassis art: pressure-cracked bomb-bot with a fuse antenna ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        t = game.stats["time"]
        fx_, fy_ = math.cos(self.facing), math.sin(self.facing)
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 1)
        pygame.draw.circle(screen, hull, (x, y), r)
        if not flash:
            for i in range(5):
                a = (i * 2.0 * math.pi / 5.0 + 0.4
                     + 0.08 * math.sin(t * 6.0 + i))
                glow_k = 0.45 + 0.35 * math.sin(t * 9.0 + i * 2.1)
                p1 = (x + int(math.cos(a) * r * 0.25),
                      y + int(math.sin(a) * r * 0.25))
                p2 = (x + int(math.cos(a) * (r - 1)),
                      y + int(math.sin(a) * (r - 1)))
                pygame.draw.line(screen,
                                 theme.dim(config.CINDER_COLOR, glow_k),
                                 p1, p2, 1)
            pygame.draw.circle(screen, theme.dim(config.CINDER_COLOR, 0.5),
                               (x, y), max(2, int(r * 0.42)), 1)
            pygame.draw.circle(screen, config.CINDER_COLOR, (x, y),
                               max(1, int(r * 0.24)))
            pygame.draw.circle(screen, (255, 236, 214), (x, y), 1)
            # fuse antenna sparking at the tip
            ax = x + int(fx_ * (r + 6))
            ay = y + int(fy_ * (r + 6))
            pygame.draw.line(screen, (96, 74, 52),
                             (x + int(fx_ * r * 0.6),
                              y + int(fy_ * r * 0.6)),
                             (ax, ay), 2)
            if (game.ticks // 3) % 2 == 0:
                theme.glow(screen, (ax, ay), 1, (255, 200, 90),
                           rings=1, step=2)


class Bulwark(Enemy):
    """Shielded line-bot: shuffles forward behind a front shield that
    blunts damage arriving from the player's side. Stagger drops the
    shield; flank it or break it. Shove clears space up close."""

    KIND = "bulwark"
    COLOR = config.BULWARK_COLOR
    CHASSIS_TONE = theme.CHASSIS_STEEL
    EVADE_CHANCE_DEFAULT = 0.0  # the wall does not dodge
    ATTACK_SOUNDS = {"shove": "bulwark_shove"}
    ATTACK_FLASH = ("sector", config.BULWARK_SHOVE_RADIUS,
                    config.BULWARK_SHOVE_ARC)
    VOICE = "voice_bulwark"
    # Municipal drone: polite, immovable, unbothered.
    TAUNTS = (
        "move along, civilian",
        "the wall does not negotiate",
        "permit denied",
        "stand down. or don't.",
        "this sidewalk is municipal",
    )

    def __init__(self, game, pos):
        super().__init__(game, pos)
        self.hp = float(config.BULWARK_HP * status_mult(game))
        self.radius = config.BULWARK_RADIUS
        self.cds = {"shove": 0.0}
        self._last_hp = self.hp
        # Shield plumbing read by combat.hit_enemy: hits whose kb_dir
        # points away from the player side are cut while shielded.
        self.shield_dir = (1.0, 0.0)
        self.shield_reduction = config.BULWARK_SHIELD_REDUCTION
        self.shield_down_t = 0.0

    @property
    def shielded(self):
        return self.shield_down_t <= 0.0

    def update(self, game, dt):
        super().update(game, dt)
        if not self.alive:
            return
        if self.shield_down_t > 0.0:
            self.shield_down_t = max(0.0, self.shield_down_t - dt)
            if self.shield_down_t <= 0.0:
                # Shield re-locks with a ring of sparks.
                game.fx.ring(self.pos, self.radius + 8.0,
                             config.BULWARK_COLOR, life=0.30)
        elif self.stagger_t > 0.0:
            # Stagger is the shield-break: the plate hangs open.
            self.shield_down_t = config.BULWARK_SHIELD_BREAK
            game.fx.burst(self.pos, config.BULWARK_COLOR, 10, life=0.35)
            audio.play("charge_thud")

    # --- movement bands ---

    def _choose_movement(self, game, dist):
        if dist > config.BULWARK_SHOVE_RANGE:
            self._enter_state(APPROACH)
        else:
            self._enter_state(STRAFE)  # orbit while the shove cools

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        if d > 0.001:
            self.shield_dir = vunit(to_p)  # the plate tracks the player
        if self.state == APPROACH:
            self.vel = vscale(axis, config.BULWARK_WALK)
            return
        self.flip_t -= dt
        if self.flip_t <= 0.0:
            self.orbit_dir *= -1.0
            self.flip_t = 2.4
        tangent = (-axis[1] * self.orbit_dir, axis[0] * self.orbit_dir)
        err = d - config.BULWARK_STRAFE_RADIUS
        radial = clamp(err * 2.0, -config.BULWARK_STRAFE_SPEED,
                       config.BULWARK_STRAFE_SPEED)
        self.vel = vadd(vscale(tangent, config.BULWARK_STRAFE_SPEED),
                        vscale(axis, radial))

    # --- attack: the space-clearing shove ---

    def _try_attack(self, game, dist):
        if (dist < config.BULWARK_SHOVE_RANGE
                and self.cds.get("shove", 0.0) <= 0.0
                and self._token_available(game)):
            self._enter_windup(game, "shove")
            return True
        return False

    def _windup_duration(self, attack):
        return config.BULWARK_SHOVE_WINDUP

    def _attack_cooldown(self, attack):
        return config.BULWARK_SHOVE_CD

    def _finish_windup(self, game):
        self._enter_attack(game, config.BULWARK_SHOVE_ACTIVE)

    def _tick_attack(self, game, dt):
        self.state_t += dt
        self.vel = (0.0, 0.0)
        self._physics(game, dt)
        self._shove_contact(game)
        if self.state_t >= self.active_total:
            self._enter_recover(game, config.BULWARK_SHOVE_RECOVER)

    def _shove_contact(self, game):
        if self.hit_done:
            return
        p = game.player
        if not p.alive:
            return
        if sector_overlap(self.pos, self.facing, config.BULWARK_SHOVE_RADIUS,
                          config.BULWARK_SHOVE_ARC, 0.0, p.pos):
            self.hit_done = True
            away = vsub(p.pos, self.pos)
            if vlength(away) < 0.001:
                away = self.locked_dir
            combat.damage_player(game, config.BULWARK_SHOVE_DAMAGE,
                                 kb_dir=away, owner=self,
                                 knockback=config.BULWARK_SHOVE_KB)
            game.add_shake(3.0, 0.12)
            audio.play("charge_thud")

    # --- telegraph: the shove wedge ---

    def _draw_windup_shape(self, screen, ox, oy, prog, color, width, x, y):
        pts = [(int(px) + ox, int(py) + oy) for px, py in
               _sector_pts(self.pos, self.facing,
                           config.BULWARK_SHOVE_RADIUS,
                           config.BULWARK_SHOVE_ARC)]
        pygame.draw.polygon(screen, _tele_color(0.30), pts)
        pygame.draw.polygon(screen, color, pts, width)

    # --- chassis art: riot bot with a tracked front plate ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        fx_, fy_ = math.cos(self.facing), math.sin(self.facing)
        px_, py_ = -fy_, fx_
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 2)
        pygame.draw.circle(screen, hull, (x, y), r)
        if not flash:
            pygame.draw.circle(screen, theme.CHASSIS_STEEL, (x, y), r, 2)
            # hazard chevrons on the back half
            for sgn in (1, -1):
                bx = x - fx_ * r * 0.55 + px_ * sgn * r * 0.4
                by = y - fy_ * r * 0.55 + py_ * sgn * r * 0.4
                pygame.draw.line(screen, theme.AMBER,
                                 (int(bx - px_ * 3), int(by - py_ * 3)),
                                 (int(bx + px_ * 3), int(by + py_ * 3)), 2)
            # narrow visor slit
            ex = x + fx_ * r * 0.5
            ey = y + fy_ * r * 0.5
            pygame.draw.line(
                screen, theme.dim(config.BULWARK_COLOR, 0.45),
                (int(ex - px_ * r * 0.35), int(ey - py_ * r * 0.35)),
                (int(ex + px_ * r * 0.35), int(ey + py_ * r * 0.35)), 3)
            pygame.draw.line(
                screen, config.BULWARK_COLOR,
                (int(ex - px_ * r * 0.25), int(ey - py_ * r * 0.25)),
                (int(ex + px_ * r * 0.25), int(ey + py_ * r * 0.25)), 1)
        # front shield plate: a thick bright arc on the shield side
        sa = math.atan2(self.shield_dir[1], self.shield_dir[0])
        if self.shielded:
            half = math.radians(52)
            pts = [(x + math.cos(sa - half + 2 * half * i / 10.0) * (r + 5),
                    y + math.sin(sa - half + 2 * half * i / 10.0) * (r + 5))
                   for i in range(11)]
            pygame.draw.lines(screen, theme.OUTLINE, False, pts, 6)
            pygame.draw.lines(screen,
                              theme.lighten(config.BULWARK_COLOR, 0.15),
                              False, pts, 3)
            pygame.draw.lines(screen,
                              theme.lighten(config.BULWARK_COLOR, 0.65),
                              False, pts, 1)
        else:
            # broken shield: two sparking stubs at the rim
            for sgn in (1, -1):
                a = sa + sgn * math.radians(64)
                sx = x + int(math.cos(a) * (r + 2))
                sy = y + int(math.sin(a) * (r + 2))
                pygame.draw.circle(screen,
                                   theme.dim(config.BULWARK_COLOR, 0.5),
                                   (sx, sy), 2, 1)


class Siphon(Enemy):
    """Leech caster: keeps mid range and channels a drain beam that
    hurts the player and heals Siphon. The beam angle locks late in
    the windup — step out of the line or dodge the cast."""

    KIND = "siphon"
    COLOR = config.SIPHON_COLOR
    CHASSIS_TONE = theme.CHASSIS_VIOLET_DARK
    EVADE_CHANCE_DEFAULT = config.SIPHON_EVADE_CHANCE
    ATTACK_SOUNDS = {"drain": "siphon_drain"}
    VOICE = "voice_siphon"
    # Needy parasite: everything is about the snack.
    TAUNTS = (
        "yours... is mine now",
        "give me the warm part",
        "I can smell your HP",
        "thanks for the snack",
        "drink deep, I guess",
    )

    def __init__(self, game, pos):
        super().__init__(game, pos)
        self.hp = float(config.SIPHON_HP * status_mult(game))
        self.max_hp = self.hp
        self._last_hp = self.hp
        self.radius = config.SIPHON_RADIUS
        self.cds = {"drain": 0.0}
        self._beam_next = 0.0

    # --- movement bands (hexcaller-style kiting) ---

    def _choose_movement(self, game, dist):
        if self.state == RETREAT:
            if dist > config.SIPHON_RETREAT_STOP or self._cornered(game):
                self._enter_state(STRAFE)
            return
        if dist < config.SIPHON_RETREAT_BELOW and not self._cornered(game):
            self._enter_state(RETREAT)
        elif dist > config.SIPHON_APPROACH_ABOVE:
            self._enter_state(APPROACH)
        else:
            self._enter_state(STRAFE)

    def _cornered(self, game):
        x, y = self.pos
        l, t, r, b = game.arena.play
        wall = min(x - l, r - x, y - t, b - y)
        return wall < config.SIPHON_CORNERED_WALL

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        if self.state == APPROACH:
            self.vel = vscale(axis, config.SIPHON_WALK)
        elif self.state == RETREAT:
            self.vel = vscale(axis, -config.SIPHON_RETREAT)
        else:
            self.flip_t -= dt
            if self.flip_t <= 0.0:
                self.orbit_dir *= -1.0
                self.flip_t = game.rng.uniform(1.6, 2.4)
            tangent = (-axis[1] * self.orbit_dir, axis[0] * self.orbit_dir)
            self.vel = vscale(tangent, config.SIPHON_STRAFE)

    # --- attack: the drain beam ---

    def _try_attack(self, game, dist):
        if self.state not in (STRAFE, APPROACH):
            return False
        if self.cds.get("drain", 0.0) > 0.0:
            return False
        if not (config.SIPHON_ENGAGE_LO <= dist <= config.SIPHON_ENGAGE_HI):
            return False
        if game.player.iframes_active:
            # Hold-fire: no cast into committed dodges (§6.2 rule).
            self.hold_fire_t = 0.25
            return False
        if self.hold_fire_t > 0.0:
            return False
        if not self._token_available(game):
            return False
        self._enter_windup(game, "drain")
        return True

    def _windup_duration(self, attack):
        return config.SIPHON_DRAIN_WINDUP

    def _attack_cooldown(self, attack):
        return config.SIPHON_DRAIN_CD

    def _windup_held(self, game):
        prog = (self.state_t / self.windup_total
                if self.windup_total > 0 else 1.0)
        return (game.player.iframes_active
                and prog < config.SIPHON_DRAIN_LOCK_AT)

    def _windup_track(self, game):
        prog = (self.state_t / self.windup_total
                if self.windup_total > 0 else 1.0)
        if prog < config.SIPHON_DRAIN_LOCK_AT:
            self.facing = angle_to(self.pos, game.player.pos)
            self.locked_dir = (math.cos(self.facing), math.sin(self.facing))

    def _finish_windup(self, game):
        audio.play("siphon_beam")
        self._beam_next = config.SIPHON_BEAM_TICK
        self._enter_attack(game, config.SIPHON_BEAM_TIME)

    def _tick_attack(self, game, dt):
        self.state_t += dt
        self.vel = (0.0, 0.0)
        self._physics(game, dt)
        if self.state_t >= self._beam_next:
            self._beam_next += config.SIPHON_BEAM_TICK
            self._beam_tick(game)
        if self.state_t >= self.active_total:
            self._enter_recover(game, config.SIPHON_DRAIN_RECOVER)

    def _beam_end(self, game):
        """Beam tip, clipped at walls and pillars so cover works."""
        pl, pt, pr, pb = game.arena.play
        step = 8.0
        reach = config.SIPHON_BEAM_LEN
        x, y = self.pos
        for i in range(1, int(reach / step) + 1):
            sx = x + self.locked_dir[0] * i * step
            sy = y + self.locked_dir[1] * i * step
            if (sx < pl or sx > pr or sy < pt or sy > pb
                    or game.arena.circle_blocked((sx, sy), 2.0)):
                return (x + self.locked_dir[0] * (i - 1) * step,
                        y + self.locked_dir[1] * (i - 1) * step)
        return (x + self.locked_dir[0] * reach,
                y + self.locked_dir[1] * reach)

    def _beam_tick(self, game):
        p = game.player
        if not p.alive:
            return
        end = self._beam_end(game)
        if (point_seg_dist(p.pos, self.pos, end)
                > p.radius + config.SIPHON_BEAM_HW):
            return
        dealt = combat.damage_player(game, config.SIPHON_BEAM_DAMAGE,
                                     kb_dir=self.locked_dir, owner=self,
                                     knockback=0.0)
        if dealt > 0.0:
            heal = dealt * config.SIPHON_LEECH
            self.hp = min(self.max_hp, self.hp + heal)
            self._last_hp = self.hp  # a heal is not a damage flash
            game.fx.float_text(self.pos,
                               "+" + str(int(round(heal))),
                               config.SIPHON_COLOR)

    # --- evade: sidestep a rusher ---

    def _evade_trigger(self, game, dist):
        return dist < config.SIPHON_EVADE_RANGE

    def _evade_direction(self, game):
        axis = vunit(vsub(game.player.pos, self.pos))
        if vlength(axis) < 0.001:
            axis = (1.0, 0.0)
        perp = (-axis[1], axis[0])
        side = 1.0 if game.rng.random() < 0.5 else -1.0
        return vscale(perp, side)

    def _evade_params(self):
        return (config.SIPHON_EVADE_SPEED, config.SIPHON_EVADE_TIME,
                config.SIPHON_EVADE_COOLDOWN)

    # --- telegraph: the sight line along the locked beam ---

    def _draw_windup_shape(self, screen, ox, oy, prog, color, width, x, y):
        end = self._beam_end(self.game)
        ex, ey = int(end[0]) + ox, int(end[1]) + oy
        pygame.draw.line(screen, _tele_color(0.22), (x, y), (ex, ey), 1)
        pygame.draw.line(screen, _tele_color(0.30 + 0.40 * _pulse(prog)),
                         (x, y), (ex, ey), width)

    # --- overlay: the live beam ---

    def _render_overlay(self, game, screen, ox, oy):
        if self.state != ATTACK or self.attack != "drain":
            return
        x, y = int(self.pos[0]) + ox, int(self.pos[1]) + oy
        end = self._beam_end(game)
        ex, ey = int(end[0]) + ox, int(end[1]) + oy
        t = game.stats["time"]
        pygame.draw.line(screen, theme.dim(config.SIPHON_COLOR, 0.28),
                         (x, y), (ex, ey), 7)
        pygame.draw.line(screen, config.SIPHON_COLOR, (x, y), (ex, ey), 3)
        pygame.draw.line(screen, theme.lighten(config.SIPHON_COLOR, 0.6),
                         (x, y), (ex, ey), 1)
        # leech motes crawling back along the beam (presentation only)
        for i in range(3):
            k = (t * 1.7 + i / 3.0) % 1.0
            mx = x + int((ex - x) * (1.0 - k))
            my = y + int((ey - y) * (1.0 - k))
            pygame.draw.circle(screen,
                               theme.lighten(config.SIPHON_COLOR, 0.5),
                               (mx, my), 2)

    # --- chassis art: floating leech with trailing cables ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        t = game.stats["time"] * 3.0 + self.eid
        bob = int(2.0 * math.sin(t))
        y += bob
        fx_, fy_ = math.cos(self.facing), math.sin(self.facing)
        px_, py_ = -fy_, fx_
        # trailing cables behind the facing
        for sgn in (1, -1):
            c0 = (x - fx_ * r * 0.8 + px_ * sgn * r * 0.4,
                  y - fy_ * r * 0.8 + py_ * sgn * r * 0.4)
            wig = 2.0 * math.sin(t + sgn * 1.7)
            c1 = (x - fx_ * (r + 8) + px_ * (sgn * r * 0.7 + wig),
                  y - fy_ * (r + 8) + py_ * (sgn * r * 0.7 + wig))
            pygame.draw.line(screen, theme.dim(config.SIPHON_COLOR, 0.4),
                             (int(c0[0]), int(c0[1])),
                             (int(c1[0]), int(c1[1])), 1)
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 1)
        pygame.draw.circle(screen, hull, (x, y), r)
        if not flash:
            # maw petals opening toward the facing
            base_a = math.atan2(fy_, fx_)
            for sgn in (-0.62, 0.0, 0.62):
                a = base_a + sgn
                p0 = (x + fx_ * r * 0.3 + px_ * sgn * r * 0.3,
                      y + fy_ * r * 0.3 + py_ * sgn * r * 0.3)
                p1 = (x + math.cos(a) * (r + 5),
                      y + math.sin(a) * (r + 5))
                pygame.draw.line(screen, theme.dim(config.SIPHON_COLOR, 0.7),
                                 p0, p1, 2)
                pygame.draw.circle(screen, config.SIPHON_COLOR,
                                   (int(p1[0]), int(p1[1])), 1)
            # one hungry eye
            ex = x + fx_ * r * 0.35
            ey = y + fy_ * r * 0.35
            pygame.draw.circle(screen, theme.dim(config.SIPHON_COLOR, 0.5),
                               (int(ex), int(ey)), 3)
            pygame.draw.circle(screen, config.SIPHON_COLOR,
                               (int(ex), int(ey)), 2)
            pygame.draw.circle(screen, (255, 226, 240), (int(ex), int(ey)), 1)


class Splitter(Enemy):
    """Mitosis bruiser: mediocre at everything, and killing it badly is
    the punishment — it divides into two Shardlings that inherit the
    grudge."""

    KIND = "splitter"
    COLOR = config.SPLIT_COLOR
    CHASSIS_TONE = theme.CHASSIS_DARK
    EVADE_CHANCE_DEFAULT = 0.0
    ATTACK_SOUNDS = {"lash": "splitter_lash"}
    ATTACK_FLASH = ("sector", config.SPLIT_LASH_RADIUS,
                    config.SPLIT_LASH_ARC)
    VOICE = "voice_splitter"
    # Giggling hive: one of us is always hungry.
    TAUNTS = (
        "one of us is always hungry",
        "hehehe — again!",
        "cut me and I double",
        "you make me multiply",
        "we are the party now",
    )

    def __init__(self, game, pos):
        super().__init__(game, pos)
        self.hp = float(config.SPLIT_HP * status_mult(game))
        self.max_hp = self.hp
        self._last_hp = self.hp
        self.radius = config.SPLIT_RADIUS
        self.cds = {"lash": 0.0}

    def _choose_movement(self, game, dist):
        if dist > config.SPLIT_LASH_RANGE + 30.0:
            self._enter_state(APPROACH)
        else:
            self._enter_state(STRAFE)

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        if self.state == APPROACH:
            self.vel = vscale(axis, config.SPLIT_WALK)
            return
        self.flip_t -= dt
        if self.flip_t <= 0.0:
            self.orbit_dir *= -1.0
            self.flip_t = game.rng.uniform(0.9, 1.5)
        tangent = (-axis[1] * self.orbit_dir, axis[0] * self.orbit_dir)
        speed = config.SPLIT_ORBIT_SPEED
        if d < config.SPLIT_ORBIT_LO:
            self.vel = vadd(vscale(tangent, speed), vscale(axis, -speed))
        elif d > config.SPLIT_ORBIT_HI:
            self.vel = vadd(vscale(tangent, speed), vscale(axis, speed))
        else:
            self.vel = vscale(tangent, speed)

    # --- attack: the membrane lash ---

    def _try_attack(self, game, dist):
        if (dist < config.SPLIT_LASH_RANGE
                and self.cds.get("lash", 0.0) <= 0.0
                and self._token_available(game)):
            self._enter_windup(game, "lash")
            return True
        return False

    def _windup_duration(self, attack):
        return config.SPLIT_LASH_WINDUP

    def _attack_cooldown(self, attack):
        return config.SPLIT_LASH_CD

    def _finish_windup(self, game):
        self._enter_attack(game, 0.10)

    def _tick_attack(self, game, dt):
        self.state_t += dt
        self.vel = (0.0, 0.0)
        self._physics(game, dt)
        if not self.hit_done:
            p = game.player
            if (p.alive and sector_overlap(
                    self.pos, self.facing, config.SPLIT_LASH_RADIUS,
                    config.SPLIT_LASH_ARC, 0.0, p.pos)):
                self.hit_done = True
                away = vsub(p.pos, self.pos)
                if vlength(away) < 0.001:
                    away = self.locked_dir
                combat.damage_player(game, config.SPLIT_LASH_DAMAGE,
                                     kb_dir=away, owner=self,
                                     knockback=config.SPLIT_LASH_KB)
        if self.state_t >= self.active_total:
            self._enter_recover(game, config.SPLIT_LASH_RECOVER)

    def on_death(self, game):
        # Mitosis: two Shardlings crawl out of the membrane.
        for _ in range(config.SPLIT_CHILDREN):
            ang = game.rng.uniform(0.0, 2.0 * math.pi)
            off = (math.cos(ang) * config.SPLIT_CHILD_OFFSET,
                   math.sin(ang) * config.SPLIT_CHILD_OFFSET)
            spot = game.arena.resolve(vadd(self.pos, off), 8.0)
            spawn_enemy(game, "shardling", spot)

    # --- chassis art: wobbling blob with a dividing nucleus ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        t = game.stats["time"] * 4.0 + self.eid
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 1)
        pygame.draw.circle(screen, hull, (x, y), r)
        if not flash:
            # the dividing nucleus: two glowing lobes drifting apart
            sep = (0.30 + 0.10 * math.sin(t * 0.7)) * r
            drift_a = t * 0.33
            for sgn in (1, -1):
                lx = x + sgn * sep * math.cos(drift_a)
                ly = y + sgn * sep * math.sin(drift_a)
                pygame.draw.circle(
                    screen, theme.dim(config.SPLIT_COLOR, 0.45),
                    (int(lx), int(ly)), max(2, int(r * 0.34)), 1)
                pygame.draw.circle(
                    screen, config.SPLIT_COLOR, (int(lx), int(ly)),
                    max(1, int(r * 0.16)))
            # membrane studs around the rim
            for i in range(6):
                a = i * math.pi / 3.0 + t * 0.2
                pygame.draw.circle(
                    screen, theme.dim(config.SPLIT_COLOR, 0.6),
                    (x + int(math.cos(a) * (r - 1)),
                     y + int(math.sin(a) * (r - 1))), 1)
            # seam warning: it brightens as the HP drops (about to split)
            hurt = 1.0 - clamp(self.hp / max(1e-9, self.max_hp), 0.0, 1.0)
            pygame.draw.line(
                screen, theme.dim(config.SPLIT_COLOR, 0.35 + 0.6 * hurt),
                (x, y - r + 2), (x, y + r - 2), 1)


class Shardling(Enemy):
    """Splitter offspring: tiny, fast, furious. Never appears in spawn
    plans — only mitosis makes more. Nips in short committed dashes."""

    KIND = "shardling"
    COLOR = config.SHARD_COLOR
    CHASSIS_TONE = theme.CHASSIS_DARK
    EVADE_CHANCE_DEFAULT = 0.0
    ATTACK_SOUNDS = {"nip": "shardling_nip"}
    VOICE = "voice_shardling"
    TAUNTS = (
        "again! again!",
        "tiny but furious",
        "us. everywhere. us.",
    )

    def __init__(self, game, pos):
        super().__init__(game, pos)
        self.hp = float(config.SHARD_HP * status_mult(game))
        self.radius = config.SHARD_RADIUS
        self.cds = {"nip": 0.0}
        self._last_hp = self.hp

    def _choose_movement(self, game, dist):
        if dist > config.SHARD_APPROACH_RANGE:
            self._enter_state(APPROACH)
        else:
            self._enter_state(STRAFE)

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        if self.state == APPROACH:
            self.vel = vscale(axis, config.SHARD_CHASE)
            return
        self.flip_t -= dt
        if self.flip_t <= 0.0:
            self.orbit_dir *= -1.0
            self.flip_t = game.rng.uniform(*config.SHARD_FLIP_RANGE)
        tangent = (-axis[1] * self.orbit_dir, axis[0] * self.orbit_dir)
        speed = config.SHARD_ORBIT
        if d < config.SHARD_ORBIT_LO:
            self.vel = vadd(vscale(tangent, speed), vscale(axis, -speed))
        elif d > config.SHARD_ORBIT_HI:
            self.vel = vadd(vscale(tangent, speed), vscale(axis, speed))
        else:
            self.vel = vscale(tangent, speed)

    # --- attack: the nip dash ---

    def _try_attack(self, game, dist):
        if (dist < config.SHARD_NIP_RANGE
                and self.cds.get("nip", 0.0) <= 0.0
                and self._token_available(game)):
            self._enter_windup(game, "nip")
            return True
        return False

    def _windup_duration(self, attack):
        return config.SHARD_NIP_WINDUP

    def _attack_cooldown(self, attack):
        return config.SHARD_NIP_CD

    def _finish_windup(self, game):
        self._enter_attack(game, config.SHARD_NIP_TIME)

    def _tick_attack(self, game, dt):
        self.state_t += dt
        self.vel = vscale(self.locked_dir, config.SHARD_NIP_SPEED)
        prev = self.pos
        self._physics(game, dt)
        p = game.player
        if (not self.hit_done and p.alive
                and point_seg_dist(p.pos, prev, self.pos)
                <= p.radius + self.radius):
            self.hit_done = True
            combat.damage_player(game, config.SHARD_NIP_DAMAGE,
                                 kb_dir=self.locked_dir, owner=self,
                                 knockback=config.SHARD_NIP_KB)
        if (self.state_t >= self.active_total
                or self._dash_blocked(prev, config.SHARD_NIP_SPEED)):
            self._enter_recover(game, config.SHARD_NIP_RECOVER)

    # --- chassis art: a jittery shard with one eye ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        t = game.stats["time"] * 20.0 + self.eid
        fx_, fy_ = math.cos(self.facing), math.sin(self.facing)
        for i in range(3):
            a = i * 2.0 * math.pi / 3.0 + 0.3 + 0.15 * math.sin(t + i * 2.0)
            tip = (x + int(math.cos(a) * (r + 4)),
                   y + int(math.sin(a) * (r + 4)))
            pygame.draw.line(screen, theme.dim(config.SHARD_COLOR, 0.55),
                             (x, y), tip, 1)
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 1)
        pygame.draw.circle(screen, hull, (x, y), r)
        if not flash:
            pygame.draw.circle(screen, theme.dim(config.SHARD_COLOR, 0.5),
                               (x, y), max(2, int(r * 0.6)), 1)
            ex = x + int(fx_ * r * 0.35)
            ey = y + int(fy_ * r * 0.35)
            pygame.draw.circle(screen, config.SHARD_COLOR, (ex, ey), 2)
            pygame.draw.circle(screen, (235, 255, 250), (ex, ey), 1)


class Hookline(Enemy):
    """Chain grappler: hurls a hooked weight that reels the player in,
    then bashs whatever got too close. Delightfully cat about it."""

    KIND = "hookline"
    COLOR = config.HOOK_COLOR
    CHASSIS_TONE = theme.CHASSIS_STEEL
    EVADE_CHANCE_DEFAULT = config.HOOK_EVADE_CHANCE
    ATTACK_SOUNDS = {"hook": "hookline_ratchet", "bash": "hookline_bash"}
    VOICE = "voice_hookline"
    # Cat with a string: toying, then the pounce.
    TAUNTS = (
        "c'mere, little rat",
        "I always reel you in",
        "got you!",
        "dinner bell — that's you",
        "the line is longer than you think",
    )

    def __init__(self, game, pos):
        super().__init__(game, pos)
        self.hp = float(config.HOOK_HP * status_mult(game))
        self.radius = config.HOOK_RADIUS
        self.cds = {"hook": 0.0, "bash": 0.0}
        self._last_hp = self.hp
        self._hook_pr = None
        self._hook_t = -99.0

    # --- movement bands ---

    def _choose_movement(self, game, dist):
        hook_ready = self.cds.get("hook", 0.0) <= 0.0
        if dist > config.HOOK_HOOK_HI:
            self._enter_state(APPROACH)
        elif not hook_ready and dist > 120.0:
            self._enter_state(APPROACH)  # close for a bash while reeling
        else:
            self._enter_state(STRAFE)

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        if self.state == APPROACH:
            self.vel = vscale(axis, config.HOOK_WALK)
            return
        self.flip_t -= dt
        if self.flip_t <= 0.0:
            self.orbit_dir *= -1.0
            self.flip_t = game.rng.uniform(1.2, 2.0)
        tangent = (-axis[1] * self.orbit_dir, axis[0] * self.orbit_dir)
        self.vel = vscale(tangent, config.HOOK_STRAFE)

    # --- attacks: the hook, then the bash ---

    def _try_attack(self, game, dist):
        now = game.stats["time"]
        reeled = now - self._hook_t < config.HOOK_COMBO_WINDOW
        # Bash: right after a landed hook, or in grappling range anyway.
        if (dist < config.HOOK_BASH_RANGE
                and self.cds.get("bash", 0.0) <= 0.0
                and (reeled or dist < 60.0)
                and self._token_available(game)):
            self._enter_windup(game, "bash")
            return True
        if (config.HOOK_HOOK_LO <= dist <= config.HOOK_HOOK_HI
                and self.cds.get("hook", 0.0) <= 0.0
                and self._token_available(game)):
            self._enter_windup(game, "hook")
            return True
        return False

    def _windup_duration(self, attack):
        return (config.HOOK_HOOK_WINDUP if attack == "hook"
                else config.HOOK_BASH_WINDUP)

    def _attack_cooldown(self, attack):
        return (config.HOOK_CD if attack == "hook"
                else config.HOOK_BASH_CD)

    def _finish_windup(self, game):
        if self.attack == "hook":
            self._fire_hook(game)
            self._enter_recover(game, config.HOOK_HOOK_RECOVER)
        else:
            self._enter_attack(game, config.HOOK_BASH_ACTIVE)

    def _fire_hook(self, game):
        d = self.locked_dir
        pos = vadd(self.pos,
                   vscale(d, self.radius + config.HOOK_PROJ_RADIUS + 2.0))
        pr = Projectile(
            pos=pos,
            vel=vscale(d, config.HOOK_PROJ_SPEED),
            radius=config.HOOK_PROJ_RADIUS,
            damage=config.HOOK_PROJ_DAMAGE,
            knockback=config.HOOK_PULL_KB,
            owner="enemy",
            lifetime=config.HOOK_PROJ_LIFETIME,
            owner_ref=self,
            color=theme.lighten(config.HOOK_COLOR, 0.25),
            pull=True,
        )
        game.projectiles.append(pr)
        self._hook_pr = pr
        self._hook_t = game.stats["time"]

    def _tick_attack(self, game, dt):
        self.state_t += dt
        self.vel = (0.0, 0.0)
        self._physics(game, dt)
        self._bash_contact(game)
        if self.state_t >= self.active_total:
            self._enter_recover(game, config.HOOK_BASH_RECOVER)

    def _bash_contact(self, game):
        if self.hit_done:
            return
        p = game.player
        if not p.alive:
            return
        reach = self.radius + config.HOOK_BASH_REACH
        if sector_overlap(self.pos, self.facing, reach, 360.0, 0.0, p.pos):
            self.hit_done = True
            away = vsub(p.pos, self.pos)
            if vlength(away) < 0.001:
                away = self.locked_dir
            combat.damage_player(game, config.HOOK_BASH_DAMAGE,
                                 kb_dir=away, owner=self,
                                 knockback=config.HOOK_BASH_KB)
            game.add_shake(3.5, 0.14)
            audio.play("hookline_thud")

    # --- evade: sidestep ---

    def _evade_trigger(self, game, dist):
        return dist < config.HOOK_EVADE_RANGE

    def _evade_direction(self, game):
        axis = vunit(vsub(game.player.pos, self.pos))
        if vlength(axis) < 0.001:
            axis = (1.0, 0.0)
        perp = (-axis[1], axis[0])
        side = 1.0 if game.rng.random() < 0.5 else -1.0
        return vscale(perp, side)

    def _evade_params(self):
        return (config.HOOK_EVADE_SPEED, config.HOOK_EVADE_TIME,
                config.HOOK_EVADE_COOLDOWN)

    # --- telegraphs: the aim line / the snapping reach ring ---

    def _draw_windup_shape(self, screen, ox, oy, prog, color, width, x, y):
        if self.attack == "hook":
            length = 130.0
            end = (x + int(self.locked_dir[0] * length),
                   y + int(self.locked_dir[1] * length))
            pygame.draw.line(screen, _tele_color(0.35), (x, y), end, width)
            pygame.draw.circle(screen, color, end,
                               max(2, int(3 + 2 * prog)), 1)
        else:
            reach = int(self.radius + config.HOOK_BASH_REACH)
            r = max(3, int(reach * (0.4 + 0.6 * prog)))
            pygame.draw.circle(screen, _tele_color(0.20), (x, y), r)
            pygame.draw.circle(screen, color, (x, y), r, width)

    def _render_attack_flash(self, screen, ox, oy):
        # The bash flash scales with the chassis (elites are bigger).
        if self.state != ATTACK or self.attack != "bash":
            return
        x = int(self.pos[0]) + ox
        y = int(self.pos[1]) + oy
        r = int(self.radius + config.HOOK_BASH_REACH)
        pygame.draw.circle(screen, _tele_color(0.55), (x, y), r)
        pygame.draw.circle(screen, config.TELEGRAPH_RED, (x, y), r, 3)

    # --- overlay: the chain riding to the hook ---

    def _render_overlay(self, game, screen, ox, oy):
        pr = self._hook_pr
        if pr is None or not pr.alive:
            return
        x, y = int(self.pos[0]) + ox, int(self.pos[1]) + oy
        ex, ey = int(pr.pos[0]) + ox, int(pr.pos[1]) + oy
        dx, dy = ex - x, ey - y
        n = max(1, int(math.hypot(dx, dy) / 9.0))
        for i in range(n + 1):
            k = i / n
            mx = x + int(dx * k)
            my = y + int(dy * k)
            col = (theme.dim(config.HOOK_COLOR, 0.75) if i % 2 == 0
                   else theme.dim(config.HOOK_COLOR, 0.4))
            pygame.draw.circle(screen, col, (mx, my), 1)

    # --- chassis art: winch bot with a spool and a hook arm ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        t = game.stats["time"]
        fx_, fy_ = math.cos(self.facing), math.sin(self.facing)
        px_, py_ = -fy_, fx_
        # spool drum on the back, spokes spinning while the hook recovers
        bx = x - fx_ * r * 0.6
        by = y - fy_ * r * 0.6
        pygame.draw.circle(screen, theme.OUTLINE, (int(bx), int(by)), 5)
        pygame.draw.circle(screen, (58, 52, 40), (int(bx), int(by)), 4)
        spin = t * (6.0 if self.cds.get("hook", 0.0) > 0.0 else 1.2)
        for i in range(3):
            a = spin + i * 2.0 * math.pi / 3.0
            pygame.draw.line(
                screen, theme.dim(config.HOOK_COLOR, 0.5),
                (int(bx), int(by)),
                (int(bx + math.cos(a) * 3), int(by + math.sin(a) * 3)), 1)
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 1)
        pygame.draw.circle(screen, hull, (x, y), r)
        if not flash:
            pygame.draw.circle(screen, theme.CHASSIS_STEEL, (x, y), r, 1)
            # hazard chevrons across the hull
            for sgn in (1, -1):
                cx = x + fx_ * r * 0.1 + px_ * sgn * r * 0.45
                cy = y + fy_ * r * 0.1 + py_ * sgn * r * 0.45
                pygame.draw.line(screen, config.HOOK_COLOR,
                                 (int(cx - fx_ * 3), int(cy - fy_ * 3)),
                                 (int(cx + fx_ * 3), int(cy + fy_ * 3)), 2)
            # hook arm: short boom + claw along the facing
            h1 = (x + fx_ * (r + 7), y + fy_ * (r + 7))
            pygame.draw.line(screen, (70, 66, 58),
                             (x + fx_ * r * 0.7, y + fy_ * r * 0.7),
                             h1, 3)
            base_a = math.atan2(fy_, fx_)
            for sgn in (1, -1):
                a = base_a + sgn * 0.5
                pygame.draw.line(
                    screen, theme.lighten(config.HOOK_COLOR, 0.3), h1,
                    (h1[0] + math.cos(a) * 4, h1[1] + math.sin(a) * 4), 1)
            # one amber optic
            ex = x + fx_ * r * 0.35 + px_ * r * 0.2
            ey = y + fy_ * r * 0.35 + py_ * r * 0.2
            pygame.draw.circle(screen, theme.dim(config.HOOK_COLOR, 0.5),
                               (int(ex), int(ey)), 2)
            pygame.draw.circle(screen, config.HOOK_COLOR,
                               (int(ex), int(ey)), 1)


class Deadbolt(Enemy):
    """Long-range marksman: keeps its distance, paints a laser sight
    through a long scope windup, then fires a fast shot that a dodge
    can parry back. Cold, procedural, unimpressed."""

    KIND = "deadbolt"
    COLOR = config.DEAD_COLOR
    CHASSIS_TONE = theme.CHASSIS_STEEL
    EVADE_CHANCE_DEFAULT = config.DEAD_EVADE_CHANCE
    RICOCHET_PROJECTILES = True
    ATTACK_SOUNDS = {"scope": "deadbolt_scope"}
    VOICE = "voice_deadbolt"
    # Cold professional: reads the kill out loud.
    TAUNTS = (
        "target acquired.",
        "one shot. one corpse.",
        "wind's fine. you're not.",
        "contract: your skull",
        "hold still. for the archive.",
    )

    def __init__(self, game, pos):
        super().__init__(game, pos)
        self.hp = float(config.DEAD_HP * status_mult(game))
        self.radius = config.DEAD_RADIUS
        self.cds = {"scope": 0.0}
        self._last_hp = self.hp

    # --- movement bands: keeps the lane long ---

    def _choose_movement(self, game, dist):
        if self.state == RETREAT:
            if dist > config.DEAD_RETREAT_STOP or self._cornered(game):
                self._enter_state(STRAFE)
            return
        if dist < config.DEAD_RETREAT_BELOW and not self._cornered(game):
            self._enter_state(RETREAT)
        elif dist > config.DEAD_APPROACH_ABOVE:
            self._enter_state(APPROACH)
        else:
            self._enter_state(STRAFE)

    def _cornered(self, game):
        x, y = self.pos
        l, t, r, b = game.arena.play
        wall = min(x - l, r - x, y - t, b - y)
        return wall < config.DEAD_CORNERED_WALL

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        if self.state == APPROACH:
            self.vel = vscale(axis, config.DEAD_WALK)
        elif self.state == RETREAT:
            self.vel = vscale(axis, -config.DEAD_RETREAT)
        else:
            self.flip_t -= dt
            if self.flip_t <= 0.0:
                self.orbit_dir *= -1.0
                self.flip_t = game.rng.uniform(1.8, 2.6)
            tangent = (-axis[1] * self.orbit_dir, axis[0] * self.orbit_dir)
            self.vel = vscale(tangent, config.DEAD_STRAFE)

    # --- attack: the painted shot ---

    def _try_attack(self, game, dist):
        if self.state not in (STRAFE, APPROACH):
            return False
        if self.cds.get("scope", 0.0) > 0.0:
            return False
        if not (120.0 <= dist <= config.DEAD_SHOT_RANGE):
            return False
        if not self._token_available(game):
            return False
        self._enter_windup(game, "scope")
        return True

    def _windup_duration(self, attack):
        return config.DEAD_SCOPE_WINDUP

    def _attack_cooldown(self, attack):
        return config.DEAD_SCOPE_CD

    def _windup_track(self, game):
        prog = (self.state_t / self.windup_total
                if self.windup_total > 0 else 1.0)
        if prog < config.DEAD_SCOPE_LOCK_AT:
            self.facing = angle_to(self.pos, game.player.pos)
            self.locked_dir = (math.cos(self.facing), math.sin(self.facing))

    def _finish_windup(self, game):
        d = self.locked_dir
        pos = vadd(self.pos,
                   vscale(d, self.radius + config.DEAD_SHOT_RADIUS + 2.0))
        audio.play("deadbolt_shot")
        game.projectiles.append(Projectile(
            pos=pos,
            vel=vscale(d, config.DEAD_SHOT_SPEED),
            radius=config.DEAD_SHOT_RADIUS,
            damage=config.DEAD_SHOT_DAMAGE,
            knockback=config.DEAD_SHOT_KB,
            owner="enemy",
            lifetime=config.DEAD_SHOT_LIFETIME,
            owner_ref=self,
            color=theme.lighten(config.DEAD_COLOR, 0.3),
            ricochet=self.RICOCHET_PROJECTILES,
        ))
        game.fx.burst(pos, config.DEAD_COLOR, 4, life=0.12)
        self._enter_recover(game, config.DEAD_SCOPE_RECOVER)

    # --- evade: disengage hop ---

    def _evade_trigger(self, game, dist):
        return dist < config.DEAD_EVADE_RANGE

    def _evade_direction(self, game):
        axis = vunit(vsub(game.player.pos, self.pos))
        if vlength(axis) < 0.001:
            axis = (1.0, 0.0)
        perp = (-axis[1], axis[0])
        side = 1.0 if game.rng.random() < 0.5 else -1.0
        return vscale(perp, side)

    def _evade_params(self):
        return (config.DEAD_EVADE_SPEED, config.DEAD_EVADE_TIME,
                config.DEAD_EVADE_COOLDOWN)

    # --- telegraph: the laser sight ---

    def _draw_windup_shape(self, screen, ox, oy, prog, color, width, x, y):
        length = config.DEAD_SHOT_RANGE
        end = (x + int(self.locked_dir[0] * length),
               y + int(self.locked_dir[1] * length))
        pygame.draw.line(screen, _tele_color(0.20), (x, y), end, 1)
        bright = _tele_color(0.30 + 0.55 * _pulse(prog))
        pygame.draw.line(screen, bright, (x, y), end, width)
        # charge dot at the muzzle
        pygame.draw.circle(screen, color, (x, y),
                           max(2, int(4 * (1.0 - prog) + 1)))

    # --- chassis art: slim tripod sniper with one cold lens ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        fx_, fy_ = math.cos(self.facing), math.sin(self.facing)
        px_, py_ = -fy_, fx_
        # tripod stabilizer legs
        for i in range(3):
            a = i * 2.0 * math.pi / 3.0 + math.pi / 6.0
            foot = (x + int(math.cos(a) * (r + 6)),
                    y + int(math.sin(a) * (r + 6)))
            pygame.draw.line(screen, (58, 64, 72), (x, y), foot, 1)
            pygame.draw.circle(screen, theme.dim(config.DEAD_COLOR, 0.6),
                               foot, 1)
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 1)
        pygame.draw.circle(screen, hull, (x, y), r)
        if not flash:
            pygame.draw.circle(screen, theme.CHASSIS_STEEL, (x, y), r, 1)
            # long barrel along the facing, thick enough to read at
            # chassis scale, with a muzzle glint
            b0 = (x + fx_ * (r - 2), y + fy_ * (r - 2))
            b1 = (x + fx_ * (r + 13), y + fy_ * (r + 13))
            pygame.draw.line(screen, theme.OUTLINE, b0, b1, 6)
            pygame.draw.line(screen, (66, 74, 84), b0, b1, 4)
            pygame.draw.circle(
                screen, theme.dim(config.DEAD_COLOR, 0.7),
                (x + int(fx_ * (r + 14)), y + int(fy_ * (r + 14))), 1)
            # scope eye: one cold cyan lens
            ex = x + fx_ * r * 0.3 + px_ * r * 0.35
            ey = y + fy_ * r * 0.3 + py_ * r *0.35
            pygame.draw.circle(screen, theme.dim(config.DEAD_COLOR, 0.45),
                               (int(ex), int(ey)), 3)
            pygame.draw.circle(screen, config.DEAD_COLOR,
                               (int(ex), int(ey)), 2)
            pygame.draw.circle(screen, (226, 248, 255),
                               (int(ex), int(ey)), 1)
            # antenna fin
            tip = (x - fx_ * (r + 5) + px_ * 3, y - fy_ * (r + 5) + py_ * 3)
            pygame.draw.line(
                screen, theme.dim(config.DEAD_COLOR, 0.5),
                (int(x - fx_ * r * 0.5), int(y - fy_ * r * 0.5)),
                (int(tip[0]), int(tip[1])), 1)


class Nexus(Enemy):
    """Cantor summoner: keeps back range and chants Stalkers out of the
    portals. Weak alone — the choir is the weapon. Kill the cantor to
    silence it."""

    KIND = "nexus"
    COLOR = config.NEXUS_COLOR
    CHASSIS_TONE = theme.CHASSIS_DARK
    EVADE_CHANCE_DEFAULT = config.NEXUS_EVADE_CHANCE
    ATTACK_SOUNDS = {"zap": "nexus_zap"}
    VOICE = "voice_nexus"
    # Hymnal cult leader: every death is a verse.
    TAUNTS = (
        "rise, my little sparks",
        "the choir needs more voices",
        "you cannot outlast the faithful",
        "worship the signal",
        "every death is a hymn",
    )

    def __init__(self, game, pos):
        super().__init__(game, pos)
        self.hp = float(config.NEXUS_HP * status_mult(game))
        self.radius = config.NEXUS_RADIUS
        self.cds = {"summon": 0.0, "zap": 0.0}
        self._last_hp = self.hp

    # --- movement bands: keeps back range ---

    def _choose_movement(self, game, dist):
        if self.state == RETREAT:
            if dist > config.NEXUS_RETREAT_STOP or self._cornered(game):
                self._enter_state(STRAFE)
            return
        if dist < config.NEXUS_RETREAT_BELOW and not self._cornered(game):
            self._enter_state(RETREAT)
        elif dist > config.NEXUS_APPROACH_ABOVE:
            self._enter_state(APPROACH)
        else:
            self._enter_state(STRAFE)

    def _cornered(self, game):
        x, y = self.pos
        l, t, r, b = game.arena.play
        wall = min(x - l, r - x, y - t, b - y)
        return wall < 40.0

    def _steer(self, game, dt):
        p = game.player
        to_p = vsub(p.pos, self.pos)
        d = vlength(to_p)
        axis = vunit(to_p) if d > 0.001 else (1.0, 0.0)
        if self.state == APPROACH:
            self.vel = vscale(axis, config.NEXUS_WALK)
        elif self.state == RETREAT:
            self.vel = vscale(axis, -config.NEXUS_RETREAT)
        else:
            self.flip_t -= dt
            if self.flip_t <= 0.0:
                self.orbit_dir *= -1.0
                self.flip_t = game.rng.uniform(1.6, 2.4)
            tangent = (-axis[1] * self.orbit_dir, axis[0] * self.orbit_dir)
            self.vel = vscale(tangent, config.NEXUS_STRAFE)

    # --- attacks: the chant, then the point-defence zap ---

    def _try_attack(self, game, dist):
        # The chant comes first when the choir is quiet and the floor
        # has room for one more voice (soft-cap rule, §7.2).
        alive = sum(1 for e in game.enemies if e.alive)
        if (self.cds.get("summon", 0.0) <= 0.0
                and alive + len(game.portals) < config.SOFT_CAP_ALIVE
                and dist > config.NEXUS_SUMMON_MIN_DIST
                and self._token_available(game)):
            self._enter_windup(game, "summon")
            return True
        if (dist < config.NEXUS_ZAP_RANGE
                and self.cds.get("zap", 0.0) <= 0.0
                and self._token_available(game)):
            self._enter_windup(game, "zap")
            return True
        return False

    def _windup_duration(self, attack):
        return (config.NEXUS_SUMMON_WINDUP if attack == "summon"
                else config.NEXUS_ZAP_WINDUP)

    def _attack_cooldown(self, attack):
        return (config.NEXUS_SUMMON_CD if attack == "summon"
                else config.NEXUS_ZAP_CD)

    def _finish_windup(self, game):
        if self.attack == "summon":
            self._chant(game)
            self._enter_recover(game, 0.40)
        else:
            self._fire_zap(game)
            self._enter_recover(game, config.NEXUS_ZAP_RECOVER)

    def _chant(self, game):
        audio.play("nexus_summon")
        game.fx.ring(self.pos, 34.0, config.NEXUS_COLOR, life=0.40)
        ang = game.rng.uniform(0.0, 2.0 * math.pi)
        lo, hi = config.NEXUS_SUMMON_OFFSET
        off_r = game.rng.uniform(lo, hi)
        spot = game.arena.resolve(
            vadd(self.pos, (math.cos(ang) * off_r, math.sin(ang) * off_r)),
            10.0)
        queue_spawn(game, "stalker", spot, delay=0.35)

    def _fire_zap(self, game):
        d = vunit(vsub(game.player.pos, self.pos))
        if vlength(d) < 0.001:
            d = (1.0, 0.0)
        pos = vadd(self.pos,
                   vscale(d, self.radius + config.NEXUS_ZAP_RADIUS + 2.0))
        game.projectiles.append(Projectile(
            pos=pos,
            vel=vscale(d, config.NEXUS_ZAP_SPEED),
            radius=config.NEXUS_ZAP_RADIUS,
            damage=config.NEXUS_ZAP_DAMAGE,
            knockback=config.NEXUS_ZAP_KB,
            owner="enemy",
            lifetime=config.NEXUS_ZAP_LIFETIME,
            owner_ref=self,
            color=theme.lighten(config.NEXUS_COLOR, 0.2),
            ricochet=True,
        ))

    # --- evade: warps a hop away from a rusher ---

    def _evade_trigger(self, game, dist):
        return dist < config.NEXUS_EVADE_RANGE

    def _evade_direction(self, game):
        axis = vunit(vsub(self.pos, game.player.pos))
        if vlength(axis) < 0.001:
            axis = (1.0, 0.0)
        return axis

    def _evade_params(self):
        return (config.NEXUS_EVADE_SPEED, config.NEXUS_EVADE_TIME,
                config.NEXUS_EVADE_COOLDOWN)

    # --- telegraphs: the growing halo / the zap bead ---

    def _draw_windup_shape(self, screen, ox, oy, prog, color, width, x, y):
        if self.attack == "summon":
            r = max(3, int(34 * prog))
            pygame.draw.circle(screen, _tele_color(0.18), (x, y), r)
            pygame.draw.circle(screen, color, (x, y), r, 2)
            # rotating glyph ticks on the rim
            for i in range(4):
                a = self.state_t * 3.0 + i * math.pi / 2.0
                p1 = (x + int(math.cos(a) * (r - 3)),
                      y + int(math.sin(a) * (r - 3)))
                p2 = (x + int(math.cos(a) * (r + 3)),
                      y + int(math.sin(a) * (r + 3)))
                pygame.draw.line(screen, color, p1, p2, 1)
        else:
            r = max(3, int(16 * (1.0 - prog) + 5))
            pygame.draw.circle(screen, _tele_color(0.18), (x, y), r)
            pygame.draw.circle(screen, color, (x, y), r, 2)

    # --- chassis art: floating robed cantor with a gold halo ---

    def _draw_chassis(self, game, screen, x, y, r, hull, flash):
        t = game.stats["time"]
        bob = int(2.0 * math.sin(t * 2.2 + self.eid))
        y += bob  # it floats; the shared shadow stays on the floor
        fx_, fy_ = math.cos(self.facing), math.sin(self.facing)
        px_, py_ = -fy_, fx_
        # halo ring hovering above the hood: bright double ring so the
        # cantor reads as holy at chassis scale
        hx, hy = x, y - r - 6
        pygame.draw.circle(screen, theme.dim(theme.GOLD_BRIGHT, 0.9),
                           (hx, hy), 7, 2)
        pygame.draw.circle(screen, theme.dim(theme.GOLD_BRIGHT, 0.45),
                           (hx, hy), 10, 1)
        pygame.draw.circle(screen, theme.OUTLINE, (x, y), r + 1)
        pygame.draw.circle(screen, hull, (x, y), r)
        if not flash:
            # robe fold lines on the back half
            back_a = math.atan2(fy_, fx_) + math.pi
            for sgn in (-0.5, 0.0, 0.5):
                a = back_a + sgn
                pygame.draw.line(
                    screen, theme.dim(config.NEXUS_COLOR, 0.35),
                    (x + int(math.cos(a) * r * 0.3),
                     y + int(math.sin(a) * r * 0.3)),
                    (x + int(math.cos(a) * (r - 1)),
                     y + int(math.sin(a) * (r - 1))), 1)
            # two warm eyes toward the facing
            for sgn in (1, -1):
                ex = x + fx_ * r * 0.4 + px_ * sgn * r * 0.3
                ey = y + fy_ * r * 0.4 + py_ * sgn * r * 0.3
                pygame.draw.circle(screen, theme.dim(config.NEXUS_COLOR, 0.5),
                                   (int(ex), int(ey)), 2)
                pygame.draw.circle(screen, config.NEXUS_COLOR,
                                   (int(ex), int(ey)), 1)
            # orbiting chant motes (presentation, no RNG)
            for i in range(3):
                a = t * 1.4 + i * 2.0 * math.pi / 3.0
                mx = x + int(math.cos(a) * (r + 7))
                my = y + int(math.sin(a) * (r + 7) * 0.5)
                pygame.draw.circle(screen,
                                   theme.dim(config.NEXUS_COLOR, 0.7),
                                   (mx, my), 1)


ENEMY_TYPES = {
    "hexcaller": Hexcaller,
    "acolyte": IronAcolyte,
    "stalker": Stalker,
    "warden": Warden,
    "emberwright": Emberwright,
    "cinder": Cinder,
    "bulwark": Bulwark,
    "siphon": Siphon,
    "splitter": Splitter,
    "shardling": Shardling,
    "hookline": Hookline,
    "deadbolt": Deadbolt,
    "nexus": Nexus,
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
            # Every kind announces its materialization with its voice.
            voice = getattr(e, "VOICE", None)
            if voice:
                audio.play(voice)


def update_enemies(game, dt):
    for e in list(game.enemies):
        if isinstance(e, Enemy):
            e.update(game, dt)
    survivors = []
    for e in game.enemies:
        if e.alive:
            survivors.append(e)
        elif isinstance(e, Enemy):
            # Death hooks first (Cinder's dead-man switch, the
            # Splitter's mitosis), then the standard burst (§8.3).
            e.on_death(game)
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
    """Draw portals, then every windup telegraph, then every body, then
    the taunt captions on top.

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
            e._render_overlay(game, screen, ox, oy)
    _render_taunts(game, screen, ox, oy)


def _render_taunts(game, screen, ox, oy):
    """Boxless taunt captions (operator addendum, decision D8): floating
    digital-face text with a slight dark outline (offset draws) plus a
    subtle leader line and dot tying the text to the speaker — no
    plate, no background rect. Fades in and out; clamped on-screen. The
    Warden gate line and the Emberwright phase lines ride this same
    path (they set taunt_line/taunt_left)."""
    for e in game.enemies:
        if not isinstance(e, Enemy) or e.taunt_left <= 0.0 or not e.taunt_line:
            continue
        surf = _caption_surface(e.taunt_line, theme.lighten(e.color, 0.55))
        w, h = surf.get_size()
        x = int(e.pos[0]) + ox - w // 2
        y = int(e.pos[1]) + oy - int(e.radius) - h - 14
        x, y = _taunt_clamp(x, y, w, h)
        fade = _taunt_fade(e.taunt_left)
        # Speaker tie: a short leader line + dot from the caption's
        # centre down to the speaker's head, dimmed with the fade and
        # guarded so a clamped caption never draws into the sprite.
        ex = int(e.pos[0]) + ox
        ey = int(e.pos[1]) + oy - int(e.radius) - 3
        if ey > y + h + 1:
            mark = theme.mix(config.FLOOR_COLOR,
                             theme.lighten(e.color, 0.35),
                             0.55 + 0.45 * fade)
            pygame.draw.line(screen, mark, (x + w // 2, y + h), (ex, ey), 1)
            pygame.draw.circle(screen, mark, (ex, ey), 1)
        surf.set_alpha(int(230 * max(0.0, fade)))
        screen.blit(surf, (x, y))


def _taunt_fade(taunt_left):
    """Pure: caption fade 0..1 — in over 0.15 s, out over the last
    0.35 s. Held boss/phase lines (taunt_left above TAUNT_TIME) show
    at once: the baseline renderer kept their text opaque through the
    overshoot, so a negative elapsed fades to 1.0, never 0. The fire
    instant (elapsed == 0) still starts the fade-in."""
    elapsed = config.TAUNT_TIME - taunt_left
    if elapsed < 0.0:
        return 1.0
    return min(1.0, elapsed / 0.15, taunt_left / 0.35)


def _taunt_clamp(x, y, w, h):
    """Pure: keep the caption on-screen (same bounds as the old plate)."""
    x = min(max(x, 2), config.WINDOW_WIDTH - w - 4)
    return x, max(2, y)


# Lazy caption cache: (line, color) -> outlined surface. The taunt pools
# are finite, so the cache is bounded; surfaces are pixel buffers and
# stay valid across a pygame quit/init cycle.
_TAUNT_CACHE: dict = {}
_TAUNT_OUTLINE = (8, 10, 14)


def _caption_surface(line, color):
    """Baked boxless caption (§10.6: no per-frame surface creation):
    the digital-face line with a slight dark border (eight offset
    draws — it reads on any floor). Cached per (line, color). The
    speaker-tie marker is drawn live in _render_taunts because it
    depends on the enemy's on-screen spot."""
    key = (line, color)
    surf = _TAUNT_CACHE.get(key)
    if surf is not None:
        return surf
    font = theme.font("digital", 13)
    core = font.render(line, True, color)
    outline = font.render(line, True, _TAUNT_OUTLINE)
    w, h = core.get_size()
    pad = 2
    surf = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1),
                   (-1, -1), (1, -1), (-1, 1), (1, 1)):
        surf.blit(outline, (pad + dx, pad + dy))
    surf.blit(core, (pad, pad))
    _TAUNT_CACHE[key] = surf
    return surf


def reset_taunt_cache():
    """Drop cached caption surfaces. Repo convention: every lazy cache
    is cleared on a new Game after a pygame quit/init cycle (the same
    reason ui.reset_cache and theme.reset_cache exist)."""
    _TAUNT_CACHE.clear()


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