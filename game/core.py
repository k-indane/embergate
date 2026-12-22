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
from .entities.enemies import (render as render_enemies, update_enemies,
                               update_portals)
from .entities.pickups import drop_coins
from .entities.pickups import render as render_pickups
from .entities.pickups import update_pickups
from .entities.player import Player, render as render_player
from .entities.projectiles import update_projectiles
from .mathx import Vec2
from .systems import combat, ui
from .systems.atmosphere import Atmosphere
from .systems.camera import Shake
from .systems.fx import FX
from .systems.scene import Scene, spec_from_config
from .systems.waves import WaveDirector
from .world import Arena


class State(str, Enum):
    MENU = "MENU"  # pre-launch weapon select
    PLAY = "PLAY"
    PAUSE = "PAUSE"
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
                 settings: settings_mod.RunSettings | None = None):
        if headless:
            os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
            os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        pygame.init()
        ui.reset_cache()     # fonts/overlays from a previous quit are stale
        theme.reset_cache()  # theme font caches go stale the same way
        audio.reset()     # mixer Sounds from a previous quit are stale
        self.headless = headless
        self.screen = pygame.display.set_mode(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT)
        )
        pygame.display.set_caption(config.TITLE)
        self.clock = pygame.time.Clock()
        seed_val = config.SEED if seed is None else seed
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
        # (doors, obstacles, play rect). M4 swaps spec_from_config for the
        # dungeon generator; the spec interface is already procedural.
        spec = spec_from_config(seed_val)
        self.arena = Arena(spec)
        self.scene = Scene(spec)
        self.scene.bake()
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
        self.runes = {"edge": False, "haste": False, "timing": False}
        self.stats = {
            "kills": 0,
            "perfect_dodges": 0,
            "hits_taken": 0,
            "dodges": 0,
            "ricochets": 0,
            "coins": 0,
            "time": 0.0,
            "weapons_used": set(),
            "kills_by_weapon": {w.name: 0 for w in config.WEAPONS},
        }
        self.waves = WaveDirector(self, enabled=auto_waves)
        self.restart_requested = False
        self._volume_drag = False  # pause-menu slider is being dragged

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
    def timescale(self) -> float:
        return config.SLOWMO_TIMESCALE if self.slowmo_t > 0.0 else 1.0

    # --- Logic ---

    def step(self) -> None:
        """One fixed logic tick (STEP seconds of real time)."""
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
            self.waves.update(dt)
            if self.waves.ended:
                self.state = State.END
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
        # Pickups: coins, hearts, runes (§7.3)
        render_pickups(self, s, (ox, oy))
        # Zones (flame telegraph, comet residue)
        for z in self.zones:
            zx, zy = int(z["pos"][0]) + ox, int(z["pos"][1]) + oy
            if z["kind"] == "flame":
                prog = 1.0 - max(0.0, z["delay"]) / z["total_delay"]
                r = max(3, int(z["radius"] * (0.35 + 0.65 * prog)))
                pygame.draw.circle(s, (88, 26, 22), (zx, zy), r)  # filled
                pygame.draw.circle(s, config.TELEGRAPH_RED, (zx, zy), r, 2)
                pygame.draw.circle(s, theme.dim(theme.LASER_RED, 0.30),
                                   (zx, zy), max(2, r - 3), 1)
            else:
                pygame.draw.circle(s, (110, 52, 18),
                                   (zx, zy), int(z["radius"]))  # residue
                pygame.draw.circle(s, (255, 140, 50),
                                   (zx, zy), int(z["radius"]), 2)
                pygame.draw.circle(s, theme.dim((255, 140, 50), 0.35),
                                   (zx, zy), max(2, int(z["radius"]) - 4), 1)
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
            if self.waves.end_fade_t > 0.0:
                ui.draw_end_fade(self, s)

    # --- Run loop ---

    def run(self, max_ticks: int | None = None) -> None:
        self.running = True
        acc = 0.0
        while self.running:
            frame_dt = min(self.clock.tick(config.FPS) / 1000.0, 0.1)
            self._pump_events()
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
                if event.key == pygame.K_ESCAPE:
                    if self.state is State.PLAY:
                        self.state = State.PAUSE
                    elif self.state is State.PAUSE:
                        self.state = State.PLAY
                    else:
                        self.running = False  # END/MENU: quit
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
                    elif (self.state is State.PAUSE
                            and ui.volume_slider_hit(event.pos)):
                        self._volume_drag = True
                        audio.set_volume(ui.volume_from_x(event.pos[0]))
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
                if self._volume_drag and event.buttons[0]:
                    audio.set_volume(ui.volume_from_x(event.pos[0]))
                elif (self.state is State.MENU and self.menu_drag is not None
                        and event.buttons[0]):
                    self._menu_slider_set_x(self.menu_drag, event.pos[0])
            elif event.type == pygame.MOUSEBUTTONUP:
                if event.button == 1:
                    self._volume_drag = False
                    self.menu_drag = None
        keys = pygame.key.get_pressed()
        mx = int(keys[pygame.K_d]) - int(keys[pygame.K_a])
        my = int(keys[pygame.K_s]) - int(keys[pygame.K_w])
        self.input.move = (float(mx), float(my))
        self.input.mouse = tuple(float(c) for c in pygame.mouse.get_pos())
        # Held LMB re-presses light every frame; the executor's buffer and
        # queue chain it within the combo window (§4.1). MOUSEBUTTONDOWN
        # above still covers clicks shorter than one frame. PLAY-only:
        # dragging the pause volume slider must not fire the weapon.
        if self.state is State.PLAY and pygame.mouse.get_pressed()[0]:
            self.input.light = True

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
        self.state = State.PLAY