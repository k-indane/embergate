"""Game loop: fixed timestep, states, input injection, rendering.

GAME_DESIGN.md §10.2 (update order) and §10.3 (fixed timestep). Tests drive
the simulation through InputState and Game.step() directly, with no clock
and no window events.
"""

import os
import random
from dataclasses import dataclass
from enum import Enum

import pygame

from . import audio, config, settings as settings_mod, theme
from .dungeon import OPP, generate_dungeon
from .entities.enemies import (render as render_enemies,
                               reset_taunt_cache, spawn_enemy,
                               update_enemies, update_portals)
from .entities.pickups import drop_coins
from .entities.pickups import render as render_pickups
from .entities.pickups import update_pickups
from .entities.player import Player, render as render_player
from .entities.projectiles import update_projectiles
from .mathx import Vec2
from .systems import combat
from .systems import events as events_mod
from .systems import flames as flames_mod
from .systems import music as music_mod
from .systems import shop as shop_mod, ui
from .systems.atmosphere import Atmosphere
from .systems.camera import Shake
from .systems.cutscene import Cutscene
from .systems.encounters import (FINAL_BOSS_KIND, boss_plan, final_plan,
                                 room_plan)
from .systems.fx import FX
from .systems.scene import Scene, spec_from_config
from .systems.waves import WaveDirector
from .world import Arena


class State(str, Enum):
    MENU = "MENU"  # pre-launch weapon select
    PLAY = "PLAY"
    PAUSE = "PAUSE"
    SHOP = "SHOP"  # trade panel open at a supply post (sim frozen)
    END = "END"


@dataclass
class InputState:
    """One frame of input.

    The event pump fills this every frame; headless tests set fields
    directly and call Game.step(). Edge-triggered flags are consumed and
    cleared by step().
    """

    move: Vec2 = (0.0, 0.0)  # raw WASD vector; the player normalizes it
    mouse: Vec2 = (640.0, 360.0)
    light: bool = False
    heavy: bool = False
    ability: bool = False
    dodge: bool = False
    switch_to: int | None = None

    def clear_edges(self) -> None:
        self.light = False
        self.heavy = False
        self.ability = False
        self.dodge = False
        self.switch_to = None


class Game:
    def __init__(self, headless: bool = False, seed: int | None = None,
                 auto_waves: bool = True, show_menu: bool = False,
                 settings: settings_mod.RunSettings | None = None,
                 run_number: int = 0):
        if headless:
            os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
            os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        pygame.init()
        ui.reset_cache()     # fonts/overlays from a previous quit are stale
        theme.reset_cache()  # theme font caches go stale the same way
        reset_taunt_cache()  # caption surfaces go stale the same way
        audio.reset()     # mixer Sounds from a previous quit are stale
        self.headless = headless
        # Ember & Flame addendum: music is presentation-only and never
        # plays in a headless game (invariant); reset() also drops any
        # stale test seams from a previous Game.
        music_mod.reset()
        music_mod.set_enabled(not headless)
        self.screen = pygame.display.set_mode(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT)
        )
        pygame.display.set_caption(config.TITLE)
        self.clock = pygame.time.Clock()
        # run_number advances the seed per restart so consecutive runs
        # generate different dungeons while EMBERGATE_SEED stays the
        # deterministic base (run 0 reproduces the seed exactly).
        base_seed = config.SEED if seed is None else seed
        seed_val = int(base_seed) + int(run_number)
        self.run_seed = seed_val
        self.rng = random.Random(seed_val)
        # Run settings: the menu edits `pending_settings` (a snapshot of the
        # session instance CURRENT, or an injected object); _menu_confirm
        # copies the confirmed values back into CURRENT so restarts keep
        # the tuning, and snapshots them into `self.settings` — the live
        # run never sees a later menu edit.
        self.pending_settings = (settings_mod.CURRENT.snapshot()
                                 if settings is None else settings)
        self.settings = settings_mod.clamp_all(
            self.pending_settings.snapshot())
        self.room_index = 0
        # Room: one RoomSpec drives both the baked scene and the arena
        # (doors, obstacles, play rect). Without start_run() the game
        # stays on the frozen demo room; a run swaps in dungeon specs.
        self.dungeon = None
        # Run progress: rooms entered and rooms fully cleared (the end
        # screen reports cleared/total; a shop counts on entry).
        self._visited_rooms: set = set()
        self._cleared_rooms: set = set()
        # Mid-run Warden scaling (gatekeeper room) + shop/cutscene state
        # (supply posts, final-room intro). Set per room by _load_room.
        self.gatekeeper = False
        self.shop = None
        self.cutscene = None
        # Ember & Flame addendum: the typed event seam (systems/events)
        # and the run's owned-flame set. The owned set is run state —
        # start_run resets it (decision D2); crafted flames subscribe
        # their handlers on the bus through the flames registry.
        self.events = events_mod.EventBus()
        self.flames_owned: set = set()
        # Sticky per-post FLAMES offers (room_index -> flame ids): run
        # state, reset by start_run; a crafted flame keeps showing
        # FORGED at that post on re-visits and posts stay stable.
        self.flame_offers_by_post: dict = {}
        # Run-long purchase bonuses (supply posts): max HP and weapon
        # damage. Reset per run by start_run; read by Player.max_hp and
        # combat._player_damage_mult.
        self.bonus_max_hp = 0.0
        self.bonus_dmg_mult = 1.0
        spec = spec_from_config(seed_val)
        self.arena = Arena(spec)
        self.scene = Scene(spec)
        self.scene.bake()
        # Room-transition fade state ("out" -> load -> "in" -> done).
        self.transition_phase: str | None = None
        self.transition_t = 0.0
        self._next_room: tuple | None = None
        self._auto_waves = auto_waves
        self.atmos = Atmosphere()
        self.player = Player(game=self)
        self.input = InputState()
        self.camera = Shake(self.rng)
        self.fx = FX(self.rng)
        self.menu_sel: int = 0   # weapon-select cursor (MENU state only)
        self.menu_t: float = 0.0  # cosmetic clock for the menu backdrop
        self.menu_mode: str = "weapons"  # "weapons" | "settings"
        self.menu_focus: int = 0         # focused slider index (SLIDERS)
        self.menu_drag: int | None = None  # slider being mouse-dragged
        if show_menu:
            self.state = State.MENU
        else:
            self.state = State.PLAY
        self.ticks = 0
        self.freeze = 0.0  # hitstop remaining (§8.1)
        self.slowmo_t = 0.0  # real seconds of slow-mo remaining (§3.3)
        self.running = False
        self.zones: list = []
        self.portals: list = []
        self.next_eid: int = 1
        self.enemies: list = []
        self.projectiles: list = []
        self.pickups: list = []
        self.runes: dict = {"edge": 0, "haste": 0, "timing": 0}
        self.stats = {
            "kills": 0,
            "perfect_dodges": 0,
            "hits_taken": 0,
            "dodges": 0,
            "ricochets": 0,
            "coins": 0,
            "purchases": 0,
            "time": 0.0,
            "weapons_used": set(),
            "kills_by_weapon": {w.name: 0 for w in config.WEAPONS},
        }
        self.waves = WaveDirector(self, enabled=auto_waves)
        self.restart_requested = False
        self._slider_drag = None  # pause slider being dragged ('sfx'|'music')

    # --- Effects API (used by systems and entities) ---

    def add_hitstop(self, amount: float) -> None:
        """Extend the global freeze up to the 0.09 cap (§8.1 stacking rule)."""
        self.freeze = min(config.HITSTOP_CAP, self.freeze + amount)

    def add_shake(self, mag: float, dur: float) -> None:
        self.camera.add(mag, dur)

    def start_slowmo(self) -> None:
        self.slowmo_t = config.SLOWMO_DURATION

    def on_enemy_killed(self, enemy) -> None:
        """Coin drops (§7.3). Clear rewards land in the wave director."""
        audio.play("enemy_kill")
        count, value = config.LOOT_COINS.get(
            getattr(enemy, "KIND", ""), (0, 0))
        if count:
            drop_coins(self, enemy.pos, count, value)

    @property
    def boss_enemy(self):
        """The living boss for the HUD boss bar (None otherwise)."""
        for e in self.enemies:
            if getattr(e, "boss", False) and e.alive:
                return e
        return None

    @property
    def rooms_cleared(self):
        """Distinct rooms fully cleared this run (shops count on entry)."""
        return len(self._cleared_rooms)

    def mark_room_cleared(self, index=None):
        """Record one room as cleared (idempotent per room)."""
        idx = self.room_index if index is None else index
        self._cleared_rooms.add(idx)

    # --- Run flow: dungeon, rooms, transitions (plan §2) -------------------

    def start_run(self, seed: int | None = None,
                  settings: settings_mod.RunSettings | None = None) -> None:
        """Begin a full dungeon run: generate the room graph from
        (seed, settings), reset run state, load room 0."""
        if seed is not None:
            self.run_seed = int(seed)
        if settings is not None:
            self.settings = settings_mod.clamp_all(settings.snapshot())
        self.dungeon = generate_dungeon(self.run_seed, self.settings)
        self._visited_rooms = set()
        self._cleared_rooms = set()
        self.transition_phase = None
        self.transition_t = 0.0
        self._next_room = None
        self.runes = {"edge": 0, "haste": 0, "timing": 0}
        self.bonus_max_hp = 0.0
        self.bonus_dmg_mult = 1.0
        self.cutscene = None
        # Ember & Flame addendum: the owned-flame set is run state (D2)
        # — a restart forges a clean slate and unsubscribes every
        # handler; run music starts here (menu stays silent, D4).
        flames_mod.reset(self)
        self.flame_offers_by_post = {}  # sticky offers are run state too
        music_mod.begin_run()
        self.stats = {
            "kills": 0,
            "perfect_dodges": 0,
            "hits_taken": 0,
            "dodges": 0,
            "ricochets": 0,
            "coins": 0,
            "purchases": 0,
            "time": 0.0,
            "weapons_used": set(),
            "kills_by_weapon": {w.name: 0 for w in config.WEAPONS},
        }
        self.player.hp = float(self.settings.player_hp)
        self._load_room(0, entry_side=None)
        self.state = State.PLAY

    def _room_plan(self, index):
        """(wave plan, is_boss) for one dungeon room, dispatched by the
        room's kind (start/combat -> generated plan; gatekeeper -> the
        Warden; boss -> the final boss; shop -> no encounter). The plan
        rng is a dedicated (run seed, index)-derived stream — never
        game.rng."""
        if self.dungeon is None:
            return None, False
        node = self.dungeon.node(index)
        kind = node.kind
        if kind == "shop":
            return None, False
        spec = node.spec
        rng = random.Random(self.run_seed ^ (0x9E3779B1 * (index + 1)))
        if kind == "boss":
            return final_plan(self.settings, spec.spawn_points, rng), True
        if kind == "gatekeeper":
            return boss_plan(self.settings, spec.spawn_points, rng,
                             add_count=2), True
        return room_plan(self.settings, index, spec.spawn_points, rng), \
            False

    def _load_room(self, index: int, entry_side: str | None = None) -> None:
        """Build arena/scene/director for one room and reposition the
        player. The player instance survives (run progress: hp, runes,
        weapon); per-room entity state resets. `entry_side` is the wall
        side the player re-enters through."""
        self.room_index = index
        if self.dungeon is not None:
            spec = self.dungeon.node(index).spec
            kind = self.dungeon.kind(index)
        else:
            spec = spec_from_config(self.run_seed)
            kind = "combat"
        self._visited_rooms.add(index)
        self.gatekeeper = (kind == "gatekeeper")
        self.shop = None
        self.cutscene = None
        self.arena = Arena(spec)
        self.scene = Scene(spec)
        self.scene.bake()
        if kind == "shop" and self.dungeon is not None:
            # Supply post: FENCE-9's stall at the room centre; the trade
            # panel is player-driven (E in range), the sim never waits.
            self.shop = shop_mod.make_shop(self, self.dungeon.number(index),
                                           index)
        if kind == "boss":
            # The final hall: the Emberwright's intro cutscene owns the
            # entrance; he spawns when it ends (the wave plan carries no
            # orders — see encounters.final_plan). V.mp3 starts here
            # (D4): the boss track rides the cutscene into the fight.
            self.cutscene = Cutscene(self)
            music_mod.begin_boss()
        self.enemies = []
        self.portals = []
        self.projectiles = []
        self.pickups = []
        self.zones = []
        p = self.player
        p.vel = (0.0, 0.0)
        p.kb = (0.0, 0.0)
        p.dodging = False
        p.dodge_t = 0.0
        p.dodge_cd = 0.0
        p.dodge_charges = p.max_dodge_charges  # fleetfoot survives room swaps
        p.lunge_vel = None
        spot = None
        if entry_side is not None:
            door = next((d for d in self.arena.doors
                         if d.side == entry_side), None)
            if door is not None:
                l, t, r, b = spec.play
                inset = 56.0
                if entry_side == "left":
                    spot = (l + inset, door.center)
                elif entry_side == "right":
                    spot = (r - inset, door.center)
                elif entry_side == "top":
                    spot = (door.center, t + inset)
                else:
                    spot = (door.center, b - inset)
        if spot is None:
            spot = self.arena.center
        p.pos = self.arena.resolve(spot, p.radius)
        plan, boss = self._room_plan(index)
        self.waves = WaveDirector(
            self, enabled=self._auto_waves, plan=plan, room_kind=kind,
            room_count=(len(self.dungeon.nodes)
                        if self.dungeon is not None else 1))
        # The room is fully built: fire the seam (run start loads room
        # 0 through here; the boss kind rides the cutscene above).
        self.events.fire(events_mod.ROOM_START, index=index, kind=kind)

    def begin_room_transition(self, door) -> None:
        """Walk-through on a non-final room: fade out, load the next
        room, fade in. The player re-enters on the opposite side of the
        door they left through (matching wall gap, plan §2)."""
        if self.transition_phase is not None or self.dungeon is None:
            return
        next_index = self.dungeon.node(self.room_index).neighbors.get(
            door.side)
        if next_index is None:
            return  # no neighbour on this side: stay put (defensive)
        self._next_room = (next_index, OPP[door.side])
        self.transition_phase = "out"
        self.transition_t = config.ROOM_FADE_TIME
        audio.play("door")

    def _tick_transition(self) -> None:
        """Fade timer: no entity sim while fading; fx/camera continue."""
        self.transition_t -= config.STEP
        self.fx.update(config.STEP)
        self.camera.update(config.STEP)
        if self.transition_t <= 0.0:
            if self.transition_phase == "out":
                if self._next_room is None:
                    self.transition_phase = None
                    return
                index, side = self._next_room
                self._next_room = None
                self._load_room(index, entry_side=side)
                self.transition_phase = "in"
                self.transition_t = config.ROOM_FADE_TIME
            else:
                self.transition_phase = None
        self.input.clear_edges()
        self.ticks += 1

    @property
    def timescale(self) -> float:
        return config.SLOWMO_TIMESCALE if self.slowmo_t > 0.0 else 1.0

    # --- Logic ---

    def _spawn_final_boss(self):
        """The cutscene ends: the Emberwright materializes at the anvil
        and speaks. The wave plan carries no orders — he IS the room."""
        pos = self.arena.resolve(self.arena.center, 40.0)
        e = spawn_enemy(self, FINAL_BOSS_KIND, pos)
        voice = getattr(e, "VOICE", None)
        if voice:
            audio.play(voice)

    def step(self) -> None:
        """One fixed logic tick (STEP seconds of real time)."""
        if self.cutscene is not None:
            # Final-room intro: the sim is frozen (the smith is still
            # speaking); cutscene, fx and camera tick. When it ends,
            # the Emberwright spawns and normal simulation resumes.
            self.cutscene.update(self, config.STEP)
            self.fx.update(config.STEP)
            self.camera.update(config.STEP)
            if self.cutscene.done:
                self._spawn_final_boss()
                self.cutscene = None
            else:
                self.input.clear_edges()
                self.ticks += 1
            return
        if self.state is State.SHOP:
            # Trading freezes the sim clock entirely (the merchant
            # waits); fx/camera keep ticking so the panel never looks
            # dead, and edges clear so nothing latches into the resume.
            self.fx.update(config.STEP)
            self.camera.update(config.STEP)
            self.input.clear_edges()
            self.ticks += 1
            return
        if self.transition_phase is not None:
            # Room-transition fade: entity sim is paused entirely.
            self._tick_transition()
            return
        self._consume_input()
        if self.slowmo_t > 0.0:
            self.slowmo_t = max(0.0, self.slowmo_t - config.STEP)
        dt = config.STEP * self.timescale
        if self.freeze > 0.0:
            # Hitstop: entities, AI, and projectiles pause; fx keep running.
            self.freeze = max(0.0, self.freeze - config.STEP)
            self.fx.update(config.STEP)
            self.camera.update(config.STEP)
        else:
            # Update order (§10.2): player, weapons resolve, enemies,
            # projectiles, statuses, pickups, particles, camera, waves.
            self.player.atk.update(dt)
            self.player.update(dt, self.input.move, self.input.mouse, self.arena)
            self.player.atk.resolve_active()
            cur = self.player.atk.current
            if cur is not None:
                self.stats["weapons_used"].add(
                    config.WEAPONS[cur.weapon].name)
            update_portals(self, dt)
            update_enemies(self, dt)
            update_projectiles(self, dt)
            combat.update_zones(self, dt)
            for e in self.enemies:
                combat.update_status_timers(self, e, dt)
            update_pickups(self, dt)
            self.fx.update(dt)
            self.camera.update(dt)
            shop_mod.update(self, dt)
            self.waves.update(dt)
            if self.waves.ended:
                self.state = State.END
                music_mod.end_run()  # D4: music stops at run end
            self.stats["time"] += config.STEP
        self.input.clear_edges()
        self.ticks += 1

    def _consume_input(self) -> None:
        if self.state is not State.PLAY:
            return
        inp = self.input
        if inp.dodge and not self.player.atk.dodge_locked():
            self.player.try_dodge(inp.move)
        for kind in ("light", "heavy", "ability"):
            if getattr(inp, kind):
                # press_attack routes dodge buffer/cancel, then the
                # executor starts or queues the attack.
                self.player.press_attack(kind)
        if inp.switch_to is not None:
            self.player.atk.switch_to(inp.switch_to)

    # --- Rendering ---

    def render(self) -> None:
        """Night City draw order (spec §6): (1+2) baked static room with
        puddle reflection masks, (3) props/cover dynamics, (4) entities
        with additive glow, (5) atmosphere, (6) steel HUD overlay."""
        s = self.screen
        if self.state is State.MENU:
            # The baked room is the menu backdrop; the dark overlay and
            # all menu chrome are drawn inside ui.draw_menu.
            s.fill(config.BG_COLOR)
            self.scene.draw_static(s, 0, 0)
            self.scene.draw_dynamic(s, 0, 0, self.menu_t,
                                    self.arena.doors)
            self.atmos.draw(s, 0, 0, self.menu_t, self.scene)
            ui.draw_menu(self, s)
            return
        ox, oy = (int(round(c)) for c in self.camera.offset)
        t = self.stats["time"]
        # (1)+(2) static room: asphalt, curbs, markings, perimeter
        # storefronts, cover, puddle neon masks — baked once, one blit.
        s.fill(config.BG_COLOR)
        self.scene.draw_static(s, ox, oy)
        # (3) cover/prop dynamics: pillar lights, beacons, exit gates
        self.scene.draw_dynamic(s, ox, oy, t, self.arena.doors)
        # Supply post (shop rooms): FENCE-9's stall — presentation only,
        # no collision, drawn under entities like any floor prop.
        if self.shop is not None:
            shop_mod.render_merchant(self, s, (ox, oy))
        # Pickups: coins, hearts, runes (§7.3)
        render_pickups(self, s, (ox, oy))
        # Zones (flame telegraph, comet residue, Cinder scorch)
        for z in self.zones:
            zx, zy = int(z["pos"][0]) + ox, int(z["pos"][1]) + oy
            if z["kind"] == "flame":
                prog = 1.0 - max(0.0, z["delay"]) / z["total_delay"]
                r = max(3, int(z["radius"] * (0.35 + 0.65 * prog)))
                pygame.draw.circle(s, (88, 26, 22), (zx, zy), r)  # filled
                pygame.draw.circle(s, config.TELEGRAPH_RED, (zx, zy), r, 2)
                pygame.draw.circle(s, theme.dim(theme.LASER_RED, 0.30),
                                   (zx, zy), max(2, r - 3), 1)
            elif z["kind"] == "zone":
                pygame.draw.circle(s, (110, 52, 18),
                                   (zx, zy), int(z["radius"]))  # residue
                pygame.draw.circle(s, (255, 140, 50),
                                   (zx, zy), int(z["radius"]), 2)
                pygame.draw.circle(s, theme.dim((255, 140, 50), 0.35),
                                   (zx, zy), max(2, int(z["radius"]) - 4), 1)
            elif z["kind"] == "meteor":
                # Emberwright meteor telegraph: a forge-gold ring that
                # tightens as the fuse burns down, over a dark pit.
                prog = 1.0 - max(0.0, z["delay"]) / z["total_delay"]
                r = max(4, int(z["radius"]))
                pygame.draw.circle(s, (40, 16, 10), (zx, zy), r)  # pit
                pygame.draw.circle(s, theme.dim(config.EMBERWRIGHT_COLOR,
                                                0.45 + 0.4 * prog),
                                   (zx, zy), r, 2)
                # the falling-metal core: grows as impact nears
                pygame.draw.circle(s, config.EMBERWRIGHT_CORE_COLOR,
                                   (zx, zy), max(2, int(r * prog)), 1)
            else:  # scorch: an ember pool still biting
                r = int(z["radius"])
                pygame.draw.circle(s, (52, 18, 10), (zx, zy), r)
                pygame.draw.circle(s, theme.dim((255, 96, 48), 0.55),
                                   (zx, zy), r, 2)
                # ember specks twinkling on a fixed pattern (no RNG)
                tw = int(self.stats["time"] * 4)
                for i, (dx, dy) in enumerate(((0.4, 0.1), (-0.3, 0.45),
                                              (0.15, -0.4), (-0.5, -0.15))):
                    if (tw + i) % 3 == 0:
                        pygame.draw.circle(s, (255, 140, 50),
                                           (zx + int(dx * r),
                                            zy + int(dy * r)), 1)
        # (4) enemies, projectiles, player — additive glow
        render_enemies(self, s, (ox, oy))
        for pr in self.projectiles:
            px, py = int(pr.pos[0]) + ox, int(pr.pos[1]) + oy
            r = max(2, int(pr.radius))
            pygame.draw.circle(s, theme.dim(pr.color, 0.30), (px, py),
                               r + 3, 1)  # halo
            pygame.draw.circle(s, pr.color, (px, py), r)
            pygame.draw.circle(s, theme.lighten(pr.color, 0.6), (px, py),
                               max(1, r // 2))  # hot core
        render_player(self, s, (ox, oy))
        # Supply-post message plate rides above entities (the player
        # standing at the counter must not occlude the merchant).
        if self.shop is not None:
            shop_mod.render_merchant_plate(self, s, (ox, oy))
        # Floating text, particles, beams (§8.3)
        self.fx.render(s, (ox, oy))
        # (5) atmosphere: steam wisps, rain streaks, cables, vignette
        self.atmos.draw(s, ox, oy, t, self.scene)
        # (6) steel HUD overlay and screens (§9, §7.4)
        if self.state is State.END:
            ui.draw_end_screen(self, s)
        else:
            ui.draw_hud(self, s)
            if self.state is State.PAUSE:
                ui.draw_pause(self, s)
            if self.state is State.SHOP:
                shop_mod.render_overlay(self, s)
            if self.waves.end_fade_t > 0.0:
                ui.draw_end_fade(self, s)
            if self.transition_phase is not None:
                ui.draw_transition(self, s)
        # The final room's intro rides over everything (letterbox,
        # captions, name card); the sim underneath is frozen — see step().
        if self.cutscene is not None:
            self.cutscene.render(self, s)

    # --- Run loop ---

    def run(self, max_ticks: int | None = None) -> None:
        self.running = True
        acc = 0.0
        while self.running:
            frame_dt = min(self.clock.tick(config.FPS) / 1000.0, 0.1)
            self._pump_events()
            music_mod.tick()  # manual loop per D5 (no-op when disabled)
            if self.state is State.PLAY:
                acc += frame_dt
                while acc >= config.STEP:
                    self.step()
                    acc -= config.STEP
                    if max_ticks is not None and self.ticks >= max_ticks:
                        self.running = False
                        break
            elif self.state is State.MENU:
                self.menu_t += frame_dt  # backdrop animation clock only
            if not self.headless:
                self.render()
                pygame.display.flip()
            if not self.running:
                break
        pygame.quit()

    def _pump_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                if self.cutscene is not None:
                    # The final-room intro owns the keyboard: skip keys
                    # jump to the fight; everything else is ignored so no
                    # gameplay edge latches behind the cutscene.
                    if event.key in (pygame.K_e, pygame.K_SPACE,
                                     pygame.K_RETURN, pygame.K_KP_ENTER,
                                     pygame.K_ESCAPE):
                        self.cutscene.skip()
                    continue
                if event.key == pygame.K_ESCAPE:
                    if self.state is State.SHOP:
                        shop_mod.close(self)
                        self.state = State.PLAY
                    elif self.state is State.PLAY:
                        self.state = State.PAUSE
                    elif self.state is State.PAUSE:
                        self.state = State.PLAY
                    else:
                        self.running = False  # END/MENU: quit
                elif (self.state is State.SHOP
                        and event.key in (pygame.K_e, pygame.K_RETURN)):
                    shop_mod.close(self)
                    self.state = State.PLAY
                elif (self.state is State.SHOP
                        and event.key in (pygame.K_1, pygame.K_2,
                                          pygame.K_3, pygame.K_4,
                                          pygame.K_5, pygame.K_6,
                                          pygame.K_7, pygame.K_8,
                                          pygame.K_9)):
                    # 1-6 buy a coin row; 7-9 forge a FLAMES slot.
                    idx = (pygame.K_1, pygame.K_2, pygame.K_3,
                           pygame.K_4, pygame.K_5, pygame.K_6,
                           pygame.K_7, pygame.K_8,
                           pygame.K_9).index(event.key)
                    if idx < 6:
                        shop_mod.buy(self, idx)
                    else:
                        shop_mod.craft(self, idx - 6)
                elif event.key == pygame.K_r and self.state in (State.END,
                                                                State.PAUSE):
                    self.running = False
                    self.restart_requested = True
                elif event.key == pygame.K_q and self.state is State.PAUSE:
                    self.running = False  # quit from pause (§2)
                elif event.key == pygame.K_m:
                    audio.toggle_drone()  # global: toggles in MENU too
                elif self.state is State.MENU:
                    self._menu_keydown(event.key)  # menu owns the rest
                elif self.state is State.PLAY:
                    # Gameplay edges latch only in PLAY: an edge posted
                    # in PAUSE/END would otherwise fire on resume.
                    if event.key in (pygame.K_LSHIFT, pygame.K_RSHIFT):
                        self.input.dodge = True
                    elif event.key == pygame.K_SPACE:
                        self.input.ability = True
                    elif event.key == pygame.K_e and self.shop is not None:
                        # Supply post: E toggles the trade panel when
                        # in range (try_interact no-ops elsewhere).
                        if shop_mod.try_interact(self) and self.shop \
                                is not None and self.shop.opened:
                            self.state = State.SHOP
                    elif event.key == pygame.K_1:
                        self.input.switch_to = 0
                    elif event.key == pygame.K_2:
                        self.input.switch_to = 1
                    elif event.key == pygame.K_3:
                        self.input.switch_to = 2
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:
                    if self.state is State.MENU:
                        # Sliders take priority: a click on (or near) any
                        # slider row focuses it and sets the value.
                        hit = ui.menu_slider_hit(event.pos)
                        if hit is not None:
                            self.menu_focus = hit
                            self.menu_drag = hit
                            self._menu_slider_set_x(hit, event.pos[0])
                        else:
                            for i, rect in enumerate(ui.menu_card_rects()):
                                if rect.collidepoint(event.pos):
                                    self.menu_sel = i  # card click: select
                                    break
                            else:
                                if ui.menu_start_rect().collidepoint(
                                        event.pos):
                                    self._menu_confirm()
                    elif self.state is State.SHOP:
                        row = shop_mod.row_hit(event.pos)
                        if row is not None:
                            shop_mod.buy(self, row)
                        else:
                            forge = shop_mod.flame_hit(event.pos)
                            if forge is not None:
                                shop_mod.craft(self, forge)
                    elif self.state is State.PAUSE:
                        drag = ui.slider_at(event.pos)
                        if drag is not None:
                            self._slider_drag = drag
                            self._slider_apply(drag, event.pos[0])
                    elif self.state is State.PLAY:
                        self.input.light = True
                elif self.state is State.PLAY:
                    # RMB heavy and wheel-switch edges: PLAY-only, same
                    # reasoning as the keyboard edges above.
                    if event.button == 3:
                        self.input.heavy = True
                    elif event.button == 4:  # wheel up: previous weapon (§2)
                        self.input.switch_to = (
                            self.player.weapon_index - 1) % len(config.WEAPONS)
                    elif event.button == 5:  # wheel down: next weapon
                        self.input.switch_to = (
                            self.player.weapon_index + 1) % len(config.WEAPONS)
            elif event.type == pygame.MOUSEMOTION:
                if self._slider_drag is not None and event.buttons[0]:
                    self._slider_apply(self._slider_drag, event.pos[0])
                elif (self.state is State.MENU and self.menu_drag is not None
                        and event.buttons[0]):
                    self._menu_slider_set_x(self.menu_drag, event.pos[0])
            elif event.type == pygame.MOUSEBUTTONUP:
                if event.button == 1:
                    self._slider_drag = None
                    self.menu_drag = None
        keys = pygame.key.get_pressed()
        mx = int(keys[pygame.K_d]) - int(keys[pygame.K_a])
        my = int(keys[pygame.K_s]) - int(keys[pygame.K_w])
        self.input.move = (float(mx), float(my))
        self.input.mouse = tuple(float(c) for c in pygame.mouse.get_pos())
        # Held LMB re-presses light every frame; the executor's buffer and
        # queue chain it within the combo window (§4.1). MOUSEBUTTONDOWN
        # above still covers clicks shorter than one frame. PLAY-only:
        # dragging the pause sliders must not fire the weapon.
        if self.state is State.PLAY and pygame.mouse.get_pressed()[0]:
            self.input.light = True

    def _slider_apply(self, which, x):
        """One pause-slider drag step: map x onto `which` and set it."""
        v = ui.slider_from_x(which, x)
        if which == "sfx":
            audio.set_volume(v)
        else:
            music_mod.set_music_volume(v)

    # --- Weapon-select menu (MENU state) ---

    def _menu_keydown(self, key: int) -> None:
        """Menu keys. Weapons mode: arrows/1-3 move the cursor, Enter
        confirms. Settings mode (TAB): up/down move the slider focus,
        left/right adjust it. R resets every slider to its default; Esc
        quits. Selection never starts the run; only confirm does."""
        n = len(config.WEAPONS)
        n_sliders = len(settings_mod.SLIDERS)
        if key == pygame.K_TAB:
            self.menu_mode = ("settings" if self.menu_mode == "weapons"
                              else "weapons")
        elif key in (pygame.K_UP, pygame.K_w):
            self.menu_focus = (self.menu_focus - 1) % n_sliders
        elif key in (pygame.K_DOWN, pygame.K_s):
            self.menu_focus = (self.menu_focus + 1) % n_sliders
        elif key in (pygame.K_LEFT, pygame.K_a):
            if self.menu_mode == "settings":
                self._menu_slider_adjust(self.menu_focus, -1)
            else:
                self.menu_sel = (self.menu_sel - 1) % n
        elif key in (pygame.K_RIGHT, pygame.K_d):
            if self.menu_mode == "settings":
                self._menu_slider_adjust(self.menu_focus, +1)
            else:
                self.menu_sel = (self.menu_sel + 1) % n
        elif key in (pygame.K_1, pygame.K_2, pygame.K_3):
            idx = (pygame.K_1, pygame.K_2, pygame.K_3).index(key)
            if idx < n:
                self.menu_sel = idx
        elif key == pygame.K_r:
            self.pending_settings.reset()
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self._menu_confirm()
        elif key == pygame.K_ESCAPE:
            self.running = False  # quit from the menu, as from END

    def _menu_slider_adjust(self, index: int, direction: int) -> None:
        """Keyboard slider nudge: one step grid unit per press."""
        spec = settings_mod.SLIDERS[index]
        cur = getattr(self.pending_settings, spec.key)
        self.pending_settings.set(spec.key, cur + direction * spec.step)

    def _menu_slider_set_x(self, index: int, x: float) -> None:
        """Mouse slider set: map a track x pixel onto the value range."""
        spec = settings_mod.SLIDERS[index]
        track = ui.menu_slider_track_rect(index)
        frac = 0.0 if track.w <= 0 else (x - track.x) / float(track.w)
        self.pending_settings.set(
            spec.key, spec.lo + frac * (spec.hi - spec.lo))

    def _menu_confirm(self) -> None:
        """Start the run with the selected weapon and the tuned settings.
        weapon_index is set directly — no atk.switch_to, so no raise
        animation and no cooldown side effects at run start. The confirmed
        sliders copy back into the session instance so a restart keeps
        the tuning."""
        self.settings = settings_mod.clamp_all(
            self.pending_settings.snapshot())
        for name in settings_mod.field_names():
            setattr(settings_mod.CURRENT, name,
                    getattr(self.settings, name))
        self.player.hp = float(self.settings.player_hp)
        self.player.weapon_index = self.menu_sel
        self.start_run()