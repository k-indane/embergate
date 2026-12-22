"""Attack executor: combo resolver, phase timelines, hit shapes, heavies,
abilities.

GAME_DESIGN.md §4. Weapon data lives in config.WEAPONS. The executor owns
runtime state: the current attack, combo windows and the input buffer,
per-weapon cooldowns, and switch lockouts. The player owns input routing
(dodge buffer and cancel); this module decides what an attack does once it
proceeds.

Field meanings per shape, where the design doc is loose:
- chain: radius = first-target scan from player, length = jump range,
  count = max targets.
- dash: lunge drives travel; radius is the path half-thickness.
- comet and fan recover values (0.20 / 0.10 s) are builder choices.
- 'pierce:1' damages exactly one enemy and passes through its body;
  'pierce:all' damages every enemy in the line.
"""

import math

from .. import audio, config, theme
from ..mathx import (
    point_seg_dist, rect_overlap, sector_overlap, vadd, vdist, vlength, vsub,
    vscale, vunit,
)
from ..systems import combat
from .projectiles import Projectile, parse_pierce

# Presentation-only cadence for the dash-slash afterimages: seconds of
# travel between fx.ghost spawns. Ghosts consume no RNG and touch no
# gameplay state, so headless/bot determinism is unaffected.
DASH_GHOST_STEP = 0.05


def parse_effects(effect: str) -> tuple:
    if not effect:
        return ()
    return tuple(tag for tag in effect.split(";") if tag)


class Attack:
    """One in-flight attack: a light hit, a heavy, or an ability."""

    __slots__ = ("kind", "weapon", "hit_index", "hit_id", "phase", "t",
                 "hit_targets", "queued_next", "buffered_press", "buffered_age",
                 "prev_pos")

    def __init__(self, kind, weapon, hit_index, hit_id):
        self.kind = kind  # 'light' | 'heavy' | 'ability'
        self.weapon = weapon
        self.hit_index = hit_index  # 0..2 for light, else -1
        self.hit_id = hit_id
        self.phase = "windup"
        self.t = 0.0  # seconds within the current phase
        self.hit_targets = set()  # per-hit-ID tracking (§4)
        self.queued_next = False
        self.buffered_press = False
        self.buffered_age = 0.0
        self.prev_pos = None


class AttackExecutor:
    def __init__(self, player, game=None):
        self.p = player
        self.game = game
        self.current: Attack | None = None
        self.next_hit = 0  # next light hit index (0..2)
        self.combo_expiry = -1.0
        self.heavy_cd = [0.0] * len(config.WEAPONS)
        self.ability_cd = [0.0] * len(config.WEAPONS)
        self.switch_lock = 0.0
        self.raise_t = 0.0
        self.time = 0.0
        self._hit_counter = 0

    # --- Input routing (called by Player) ---

    def press(self, kind: str) -> None:
        if self.raise_t > 0.0:
            return  # raise animation blocks attacking (§2)
        w = config.WEAPONS[self.p.weapon_index]
        if kind == "light":
            self._press_light(w)
        elif kind == "heavy":
            if self._committed() or self.heavy_cd[self.p.weapon_index] > 0.0:
                return
            self.heavy_cd[self.p.weapon_index] = w.heavy_cooldown
            if w.heavy.shape == "comet":
                audio.play("comet_wind")
            self._start("heavy", -1, w.heavy)
        elif kind == "ability":
            if self._committed():
                return
            if self.ability_cd[self.p.weapon_index] > 0.0:
                # A cooldown press used to be silent — it read as "the
                # ability does nothing". One light-grey ring at the player
                # is the in-world 'not ready' cue (the HUD radial shows
                # the arc); dimmer values drown on the dark floor. Radius
                # is nominal 32 because fx.ring draws radius*(0.5 + 0.5*k):
                # a smaller ring draws underneath the r14 player body early
                # in its life instead of around it. Rings consume no RNG;
                # _committed() rejects and the switch raise stay silent.
                if self.game is not None:
                    self.game.fx.ring(self.p.pos, 32.0,
                                      theme.lighten(theme.STEEL_EDGE, 0.25),
                                      life=0.25)
                return
            self.ability_cd[self.p.weapon_index] = w.ability_cooldown
            self._start("ability", -1, w.ability)

    def _committed(self) -> bool:
        """Heavy/ability in windup or active cannot be interrupted."""
        c = self.current
        return (c is not None and c.kind != "light"
                and c.phase in ("windup", "active"))

    def dodge_locked(self) -> bool:
        """True while a light attack's lunge is committed.

        §4.2: input steering is suspended during the lunge and dodge cannot
        cancel it. Only light hits with a lunge lock the dodge; everything
        else stays dodgeable.
        """
        c = self.current
        if c is None or c.kind != "light" or c.phase != "active":
            return False
        hit = config.WEAPONS[c.weapon].hits[c.hit_index]
        return hit.lunge > 0.0 and hit.active > 0.0

    def _press_light(self, w) -> None:
        c = self.current
        if c is None:
            if self.time > self.combo_expiry:
                self.next_hit = 0
            self._start("light", self.next_hit, w.hits[self.next_hit])
            return
        if c.kind != "light":
            return  # heavy/ability in progress: light input ignored
        if c.phase == "windup":
            # Early press: buffered up to INPUT_BUFFER, accepted when the
            # chain window opens at active start (§4).
            c.buffered_press = True
            c.buffered_age = 0.0
        elif c.phase in ("active", "recover"):
            c.queued_next = True

    def _start(self, kind, hit_index, hitdef) -> None:
        self._hit_counter += 1
        self.current = Attack(kind, self.p.weapon_index, hit_index,
                              self._hit_counter)
        self.p.lunge_vel = None
        self.p.move_mult = 1.0

    def _end_lunge(self) -> None:
        """End a committed lunge: clear the override and stop dead.

        Without the vel reset, the lunge speed persists into friction and
        the player slides hundreds of px past the attack (§4.2).
        """
        if self.p.lunge_vel is not None:
            self.p.lunge_vel = None
            self.p.vel = (0.0, 0.0)

    def on_dodge_start(self) -> None:
        self.current = None
        self._end_lunge()
        self.p.move_mult = 1.0

    def switch_to(self, index: int) -> None:
        if (index == self.p.weapon_index or self.switch_lock > 0.0
                or not (0 <= index < len(config.WEAPONS))):
            return
        self.on_dodge_start()
        self.p.weapon_index = index
        self.raise_t = config.SWITCH_RAISE_TIME
        self.switch_lock = config.SWITCH_LOCKOUT

    # --- Per-tick update (before player movement) ---

    def update(self, dt: float) -> None:
        self.time += dt
        n = len(config.WEAPONS)
        for i in range(n):
            self.heavy_cd[i] = max(0.0, self.heavy_cd[i] - dt)
            self.ability_cd[i] = max(0.0, self.ability_cd[i] - dt)
        self.switch_lock = max(0.0, self.switch_lock - dt)
        self.raise_t = max(0.0, self.raise_t - dt)
        c = self.current
        if c is None:
            self.p.move_mult = 1.0
            self._end_lunge()
            return
        w = config.WEAPONS[c.weapon]
        hit = self._hitdef(w, c)
        if (c.phase == "active" and hit.shape == "dash"
                and c.prev_pos is None):
            c.prev_pos = self.p.pos
        c.t += dt
        if c.kind == "light" and c.phase == "windup" and c.buffered_press:
            c.buffered_age += dt
        if c.phase == "windup":
            self.p.move_mult = self._windup_mult(w, c)
            if c.t >= hit.windup:
                c.t = 0.0
                c.phase = "active"
                self._on_active_start(w, c, hit)
        elif c.phase == "active":
            if hit.lunge > 0.0 and hit.active > 0.0:
                facing = (math.cos(self.p.aim), math.sin(self.p.aim))
                self.p.lunge_vel = vscale(facing, hit.lunge / hit.active)
            else:
                self._end_lunge()
            self.p.move_mult = w.light_move_mult if c.kind == "light" else 1.0
            # Dash-slash afterimages (presentation): one ghost per
            # DASH_GHOST_STEP of travel, quantised off c.t — no extra
            # state, no RNG (ghosts are pure fx).
            if (hit.shape == "dash" and self.game is not None
                    and int(c.t / DASH_GHOST_STEP)
                    > int((c.t - dt) / DASH_GHOST_STEP)):
                self.game.fx.ghost(self.p.pos, theme.GOLD_BRIGHT,
                                   radius=int(self.p.radius), life=0.2)
            if hit.active <= 0.0 or c.t >= hit.active:
                c.t = 0.0
                c.phase = "recover"
                self._end_lunge()
        elif c.phase == "recover":
            self.p.move_mult = 1.0
            if c.t >= hit.recover:
                self._complete(w, c)

    def _hitdef(self, w, c):
        if c.kind == "light":
            return w.hits[c.hit_index]
        if c.kind == "heavy":
            return w.heavy
        return w.ability

    def _windup_mult(self, w, c) -> float:
        if c.kind == "light":
            return w.light_move_mult
        if c.kind == "heavy":
            return w.heavy_windup_move_mult
        return 1.0

    def _complete(self, w, c) -> None:
        if c.kind == "light" and c.queued_next and c.hit_index < 2:
            self._start("light", c.hit_index + 1, w.hits[c.hit_index + 1])
        else:
            self.current = None
            self.combo_expiry = self.time + config.CHAIN_WINDOW
        self._end_lunge()
        self.p.move_mult = 1.0

    # --- Active-phase resolution (after player movement) ---

    def resolve_active(self) -> None:
        c = self.current
        if c is None or c.phase != "active":
            return
        w = config.WEAPONS[c.weapon]
        hit = self._hitdef(w, c)
        if hit.shape not in ("sector", "rect", "spin", "dash"):
            return  # projectile/chain/ground/comet/blink resolve at active start
        g, p = self.game, self.p
        # One enemy sweep per active hit; the shape picks the geometry
        # test (_shape_hit) and the damage arguments.
        dash = hit.shape == "dash"
        a = c.prev_pos if c.prev_pos is not None else p.pos
        facing = (math.cos(p.aim), math.sin(p.aim))
        effects = () if dash else parse_effects(hit.effect)
        heavy = hit.shape == "spin"
        for e in g.enemies:
            if not e.alive or e.eid in c.hit_targets:
                continue
            if not self._shape_hit(hit, e, a):
                continue
            c.hit_targets.add(e.eid)
            kb_dir = facing if dash else vsub(e.pos, p.pos)
            combat.hit_enemy(g, e, hit.damage, kb_dir, hit.knockback,
                             effects, heavy=heavy, weapon=w.name)

    def _shape_hit(self, hit, e, a) -> bool:
        """Geometry test for one enemy against the active hit shape.
        `a` is the dash path origin (prev_pos, or the player when unset)."""
        p = self.p
        if hit.shape == "sector":
            return sector_overlap(p.pos, p.aim, hit.radius, hit.arc_deg,
                                  hit.inner, e.pos)
        if hit.shape == "rect":
            return rect_overlap(p.pos, p.aim, hit.length, hit.half_width,
                                e.pos)
        if hit.shape == "spin":
            return vdist(p.pos, e.pos) <= hit.radius + e.radius
        # dash
        return point_seg_dist(e.pos, a, p.pos) <= hit.radius

    # --- Active-start effects ---

    def _on_active_start(self, w, c, hit) -> None:
        if w.name == "Ember Blade":
            audio.play("blade_swing")
        shape = hit.shape
        if shape in ("projectile", "beam"):
            self._spawn_projectiles(c, hit, w)
            if hit.active <= 0.0:
                c.phase = "recover"
        elif shape == "chain":
            self._resolve_chain(c, hit, w)
            c.phase = "recover"
        elif shape == "ground":
            self._spawn_ground_zone(c, hit)
            c.phase = "recover"
        elif shape == "comet":
            self._detonate_comet(c, hit)
            c.phase = "recover"
        elif shape == "blink":
            self._do_blink(hit)
            c.phase = "recover"
        if c.phase == "recover":
            c.t = 0.0
        # Buffered press acceptance: the chain window opens at active
        # start (§4).
        if (c.kind == "light" and c.buffered_press
                and c.buffered_age <= config.INPUT_BUFFER):
            c.queued_next = True

    def _clamped_mouse_point(self, max_range: float):
        p = self.p
        d = vsub(self.game.input.mouse, p.pos)
        dist = vlength(d)
        if dist == 0.0:
            return p.pos
        return vadd(p.pos, vscale(vunit(d), min(dist, max_range)))

    def _spawn_projectiles(self, c, hit, w) -> None:
        g, p = self.game, self.p
        count = max(1, hit.count)
        spread = math.radians(hit.spread_deg)
        pierce = parse_pierce(hit.effect)
        effects = parse_effects(hit.effect)
        for i in range(count):
            frac = (i / (count - 1) - 0.5) if count > 1 else 0.0
            ang = p.aim + frac * spread
            direction = (math.cos(ang), math.sin(ang))
            spawn = vadd(p.pos, vscale(direction, p.radius + hit.radius + 2.0))
            g.projectiles.append(Projectile(
                pos=spawn,
                vel=vscale(direction, hit.speed),
                radius=hit.radius,
                damage=hit.damage,
                knockback=hit.knockback,
                owner="player",
                lifetime=hit.lifetime,
                pierce=pierce,
                effects=effects,
                hit_id=c.hit_id,
                weapon=w.name,
            ))
        g.fx.muzzle_flash(p.pos, p.aim)
        if w.name == "Repeater":
            audio.play("repeat_fire")
        for tag in parse_effects(hit.effect):
            if tag.startswith("recoil:"):
                facing = (math.cos(p.aim), math.sin(p.aim))
                p.kb = vsub(p.kb, vscale(facing, float(tag.split(":", 1)[1])))

    def _resolve_chain(self, c, hit, w) -> None:
        """Instant chain lightning (§4.3 hit 2): nearest enemy within the
        scan radius, then jumps within the jump range, up to count targets."""
        g, p = self.game, self.p
        targets = []
        best, bestd = None, float("inf")
        for e in g.enemies:
            if not e.alive:
                continue
            d = vdist(p.pos, e.pos)
            if d <= hit.radius and d < bestd:
                best, bestd = e, d
        if best is None:
            return
        targets.append(best)
        prev = best
        for _ in range(hit.count - 1):
            nxt, nd = None, float("inf")
            for e in g.enemies:
                if not e.alive or e in targets:
                    continue
                d = vdist(prev.pos, e.pos)
                if d <= hit.length and d < nd:
                    nxt, nd = e, d
            if nxt is None:
                break
            targets.append(nxt)
            prev = nxt
        origin = p.pos
        for e in targets:
            combat.hit_enemy(g, e, hit.damage, vsub(e.pos, origin),
                             hit.knockback, parse_effects(hit.effect),
                             weapon=w.name)
            origin = e.pos
        g.fx.chain([p.pos] + [e.pos for e in targets])

    def _spawn_ground_zone(self, c, hit) -> None:
        g = self.game
        point = self._clamped_mouse_point(hit.clamp_range)
        g.zones.append({
            "kind": "flame",
            "pos": point,
            "radius": hit.radius,
            "delay": hit.delay,
            "total_delay": hit.delay,
            "damage": hit.damage,
            "knockback": hit.knockback,
            "effects": parse_effects(hit.effect),
        })

    def _detonate_comet(self, c, hit) -> None:
        g = self.game
        point = self._clamped_mouse_point(hit.clamp_range)
        combat.circle_damage(g, point, hit.radius, hit.damage, hit.knockback,
                             parse_effects(hit.effect), heavy=True)
        g.add_shake(7.0, 0.22)
        audio.play("comet_impact")
        g.fx.burst(point, (255, 174, 43), 24, life=0.5)
        g.fx.ring(point, hit.radius, (255, 174, 43), life=0.3)
        g.zones.append({
            "kind": "zone",
            "pos": point,
            "radius": hit.zone_radius,
            "life": hit.zone_life,
            "total_life": hit.zone_life,
            "tick_every": hit.zone_tick_every,
            "tick_dmg": hit.zone_tick,
            "next": hit.zone_tick_every,
        })

    def _do_blink(self, hit) -> None:
        g, p = self.game, self.p
        point = self._clamped_mouse_point(hit.clamp_range)
        point = g.arena.resolve(point, p.radius)
        old = p.pos
        g.fx.burst(p.pos, (160, 220, 255), 8, life=0.3)
        p.pos = point
        g.fx.burst(p.pos, (160, 220, 255), 8, life=0.3)
        # Teleport read (presentation only): beam along the jump path,
        # ring at the destination, afterimage at the origin. The ring is
        # wide enough (r34) that within a few ticks it draws clearly
        # outside the r14 player body instead of merging into it. The two
        # bursts above stay the blink's only RNG draws; beams, rings and
        # ghosts consume none.
        g.fx.chain([old, point], color=(190, 150, 255), life=0.15)
        g.fx.ring(point, 34.0, theme.VIOLET, life=0.35)
        g.fx.ghost(old, theme.VIOLET, radius=int(p.radius))