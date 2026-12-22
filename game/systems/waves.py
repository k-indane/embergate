"""Wave director: schedules, breather, tranche B, cache/door sequence.

GAME_DESIGN.md §7.2-§7.4 and §10.1. The director owns timing and
sequencing only: portals and enemies live in game.portals /
game.enemies, loot in game.pickups, the door in game.arena.door.

Interpretation notes (builder choices, mirrored in config.py):
- The soft cap gates spawn starts: an order waits while >= SOFT_CAP_ALIVE
  enemies are alive, then starts when the count drops.
- Tranche B's "3A alive <= 1" condition only counts once the 3A portals
  have materialized, so B cannot fire before 3A exists.
- "Coin burst (all remaining drops)" collects every coin still on the
  ground with a sparkle burst when wave 3 clears.
- Player death runs the same fade-to-end sequence as the walk-through,
  with victory False.
"""

from .. import audio, config
from ..entities.enemies import queue_spawn
from ..entities.pickups import Coin, Heart, Rune
from ..mathx import vadd, vsub, vunit, vscale

import math

PHASE_IDLE = "IDLE"
PHASE_SPAWNING = "SPAWNING"
PHASE_CLEARING = "CLEARING"
PHASE_BREATHER = "BREATHER"
PHASE_CACHE = "CACHE"

RUNE_KEYS = ("edge", "haste", "timing")


class WaveDirector:
    """Room director. Modes:

    - demo (``plan=None``): the frozen trial room — three scripted waves
      from config.WAVES, tranche B on wave 3, walk-through ends the run.
    - generated (``plan`` given, room_kind "combat"/"start"): one room
      of a dungeon run — waves come from the encounter plan
      (docs/PLAN_FULL_GAME.md §3), the final wave opens the Ember
      Cache, and walking through an open door hands the run to the
      Game's room transition.
    - gatekeeper (``room_kind="gatekeeper"``): the midpoint Warden
      fight. Same cache-and-go flow as a combat room — walking out
      continues the run.
    - shop (``room_kind="shop"``): a supply post. No waves, no cache;
      the doors open shortly after entry and the merchant trades.
    - boss (``room_kind="boss"``): the final room. Walking through an
      open door ends the run in victory.
    """

    def __init__(self, game, enabled=True, plan=None, room_kind="combat",
                 room_count=1):
        self.game = game
        self.enabled = enabled
        self.plan = plan
        self.room_kind = room_kind
        self.boss_room = room_kind in ("boss", "gatekeeper")
        self.shop_room = room_kind == "shop"
        self.final_room = room_kind == "boss"
        self.room_count = room_count
        self.phase = PHASE_IDLE
        self.wave = 0            # 1-based; tranche B keeps 3
        self.batch = "a"         # "a" = main wave, "b" = tranche B
        self.orders = []
        self.next_order = 0
        self.wave_start = 0.0
        self.breather_t = 0.0
        self.banner_text = ""
        self.banner_t = 0.0
        self.sub_banner_text = ""
        self.sub_banner_t = 0.0
        self.tranche_b_started = False
        self.cache_active = False
        self.door_delay_t = 0.0
        self.door_opened = False
        self.mote_t = 0.0
        self.end_fade_t = 0.0
        self.victory = False
        self.ended = False
        if self.shop_room:
            # A supply post has no encounter: the doors simply open a
            # moment after entry, and the room counts as cleared.
            self.door_delay_t = config.SHOP_DOOR_DELAY
            game.mark_room_cleared()

    def _wave_count(self):
        return 3 if self.plan is None else len(self.plan)

    def _is_final_wave(self):
        return self.wave >= self._wave_count()

    def update(self, dt):
        if not self.enabled:
            return
        g = self.game
        now = g.stats["time"]
        self.banner_t = max(0.0, self.banner_t - dt)
        self.sub_banner_t = max(0.0, self.sub_banner_t - dt)
        self._tick_door(dt)
        if self.ended:
            return

        # Run-over sequences (§7.4): walk-through or death -> fade -> END.
        if self.end_fade_t > 0.0:
            self.end_fade_t -= dt
            if self.end_fade_t <= 0.0:
                self.ended = True
            return
        if not g.player.alive:
            self.victory = False
            self.end_fade_t = config.END_FADE_TIME
            return
        p = g.player
        door = g.arena.door_through(p.pos)
        if door is not None:
            if self.shop_room:
                # Supply post: walking out continues the run.
                g.begin_room_transition(door)
            elif self.plan is None or self.final_room:
                # Demo walk-through, or the final boss room cleared.
                self.victory = True
                self.end_fade_t = config.END_FADE_TIME
            else:
                # Generated room or gatekeeper: hand the run to the
                # room transition.
                g.begin_room_transition(door)
            return

        if self.shop_room:
            return  # no waves, no cache: _tick_door runs above

        ph = self.phase
        if ph == PHASE_IDLE:
            self._start_wave(1)
        elif ph == PHASE_SPAWNING:
            self._tick_spawning(now)
            if self.next_order >= len(self.orders):
                self.phase = PHASE_CLEARING
        elif ph == PHASE_CLEARING:
            if (self.plan is None and self.wave == 3
                    and not self.tranche_b_started):
                self._tick_tranche_b(now)
                return
            if self._wipe_complete():
                if self._is_final_wave():
                    self._room_clear()
                else:
                    self._drop_heart()
                    audio.play("wave_clear")
                    self.phase = PHASE_BREATHER
                    self.breather_t = config.BREATHER_TIME
                    self.banner_text = (f"WAVE {self.wave + 1} / "
                                        f"{self._wave_count()}")
                    self.banner_t = config.BANNER_TIME
        elif ph == PHASE_BREATHER:
            self.breather_t -= dt
            if self.breather_t <= 0.0:
                self._start_wave(self.wave + 1)
        # PHASE_CACHE: the door timer runs in _tick_door.

    # --- scheduling ---

    def _start_wave(self, n):
        g = self.game
        self.wave = n
        self.batch = "a"
        self.phase = PHASE_SPAWNING
        if self.plan is None:
            self.orders = list(config.WAVES[n - 1])
        else:
            self.orders = list(self.plan[n - 1])
        self.next_order = 0
        self.wave_start = g.stats["time"]
        if n == 1:
            if self.room_kind == "gatekeeper":
                self.banner_text = "THE GATEKEEPER"
                self.sub_banner_text = "THE WARDEN HOLDS THE MID-GATE"
                self.sub_banner_t = config.BANNER_TIME + 0.8
            elif self.room_kind == "boss":
                self.banner_text = "FINAL ROOM"
            else:
                self.banner_text = f"WAVE 1 / {self._wave_count()}"
            self.banner_t = config.BANNER_TIME

    def _tick_spawning(self, now):
        g = self.game
        alive = sum(1 for e in g.enemies if e.alive)
        while self.next_order < len(self.orders):
            o = self.orders[self.next_order]
            if now < self.wave_start + o.delay:
                break
            if alive >= config.SOFT_CAP_ALIVE:
                break  # soft cap: pending spawns wait (§7.2)
            tag = "3a" if (self.plan is None and self.wave == 3
                           and self.batch == "a") else None
            queue_spawn(g, o.kind, o.point, 0.0, tag=tag,
                        elite=getattr(o, "elite", False))
            self.next_order += 1

    def _tick_tranche_b(self, now):
        g = self.game
        elapsed = now - self.wave_start
        materialized = elapsed >= config.ENEMY_PORTAL_TIME
        alive_a = sum(1 for e in g.enemies
                      if getattr(e, "tag", None) == "3a" and e.alive)
        if elapsed >= config.WAVE3_B_AT or (materialized
                                            and alive_a <= config.WAVE3_B_ALIVE):
            self.tranche_b_started = True
            self.batch = "b"
            self.orders = list(config.WAVE3_B)
            self.next_order = 0
            self.wave_start = now  # B stagger is relative to the trigger
            self.phase = PHASE_SPAWNING
            self.sub_banner_text = "FINAL TRANCHE"
            self.sub_banner_t = config.BANNER_TIME

    def _wipe_complete(self):
        g = self.game
        return not any(e.alive for e in g.enemies) and not g.portals

    # --- rewards and the door ---

    def _drop_heart(self):
        g = self.game
        # A pillar-adjacent point when the room has circle cover, else a
        # random spot biased to the outer ring; always offset toward the
        # room centre and resolved clear of obstacles.
        circles = g.arena.circles
        if circles:
            px, py = g.rng.choice(circles)[:2]
        else:
            l, t, r, b = g.arena.play
            px = g.rng.uniform(l + 90.0, r - 90.0)
            py = g.rng.uniform(t + 90.0, b - 90.0)
        toward = vunit(vsub(g.arena.center, (px, py)))
        spot = vadd((px, py), vscale(toward, 42.0))
        g.pickups.append(Heart(g.arena.resolve(spot, 8.0)))

    def _spawn_runes(self):
        """Three cache runes ring the room centre, seeded angles, each
        resolved clear of obstacles (demo used fixed spots; generated
        rooms place them procedurally)."""
        g = self.game
        cx, cy = g.arena.center
        base = g.rng.uniform(0.0, 2.0 * math.pi)
        for i, key in enumerate(RUNE_KEYS):
            ang = base + i * 2.0 * math.pi / 3.0
            spot = (cx + math.cos(ang) * 90.0, cy + math.sin(ang) * 90.0)
            g.pickups.append(Rune(g.arena.resolve(spot, 8.0), key))

    def _room_clear(self):
        """Final wave of a room cleared: coin burst, then the Ember
        Cache (demo called this the wave-3 clear)."""
        g = self.game
        g.mark_room_cleared()
        audio.play("wave_clear")
        # Coin burst: every remaining drop collects (§7.3).
        for pk in list(g.pickups):
            if isinstance(pk, Coin):
                pk.alive = False
                g.stats["coins"] += pk.value
                g.fx.burst(pk.pos, (255, 215, 0), 4, life=0.3)
        g.pickups = [pk for pk in g.pickups if pk.alive]
        self._spawn_runes()
        self.cache_active = True
        self.phase = PHASE_CACHE

    def on_rune_picked(self):
        if self.cache_active and not self.door_opened:
            self.door_delay_t = config.DOOR_OPEN_DELAY

    def _tick_door(self, dt):
        g = self.game
        doors = g.arena.doors
        if self.door_delay_t > 0.0:
            self.door_delay_t -= dt
            if self.door_delay_t <= 0.0 and not self.door_opened:
                for door in doors:
                    door.open = True
                self.door_opened = True
                g.add_shake(*config.DOOR_SHAKE)
                audio.play("door")
        if self.door_opened:
            for door in doors:
                if door.anim < 1.0:
                    door.anim = min(
                        1.0, door.anim + dt / config.DOOR_SLIDE_TIME)
            self.mote_t -= dt
            if self.mote_t <= 0.0:
                self.mote_t = config.DOOR_MOTE_INTERVAL
                l, t, r, b = g.arena.play
                for door in doors:
                    if door.side == "right":
                        pos = (r - 8.0, door.center)
                    elif door.side == "left":
                        pos = (l + 8.0, door.center)
                    elif door.side == "top":
                        pos = (door.center, t + 8.0)
                    else:
                        pos = (door.center, b - 8.0)
                    g.fx.burst(pos, config.PORTAL_CORE, 1, life=1.0)