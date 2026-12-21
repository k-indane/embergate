"""Game loop: fixed timestep, states, input injection, rendering.

GAME_DESIGN.md §10.2 (update order) and §10.3 (fixed timestep). Tests drive
the simulation through InputState and Game.step() directly, with no clock
and no window events.
"""

import math
import os
import random
from dataclasses import dataclass
from enum import Enum

import pygame

from . import audio, config
from .entities.enemies import (render as render_enemies, update_enemies,
                               update_portals)
from .entities.pickups import drop_coins
from .entities.pickups import render as render_pickups
from .entities.pickups import update_pickups
from .entities.player import Player
from .entities.projectiles import update_projectiles
from .mathx import Vec2
from .systems import combat, ui
from .systems.camera import Shake
from .systems.fx import FX
from .systems.waves import WaveDirector
from .world import Arena


class State(str, Enum):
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
                 auto_waves: bool = True):
        if headless:
            os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
            os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        pygame.init()
        ui.reset_cache()  # fonts/overlays from a previous quit are stale
        audio.reset()     # mixer Sounds from a previous quit are stale
        self.headless = headless
        self.screen = pygame.display.set_mode(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT)
        )
        pygame.display.set_caption(config.TITLE)
        self.clock = pygame.time.Clock()
        self.rng = random.Random(config.SEED if seed is None else seed)
        self.arena = Arena()
        self.player = Player(game=self)
        self.input = InputState()
        self.camera = Shake(self.rng)
        self.fx = FX(self.rng)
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
            "coins": 0,
            "time": 0.0,
            "weapons_used": set(),
            "kills_by_weapon": {w.name: 0 for w in config.WEAPONS},
        }
        self.waves = WaveDirector(self, enabled=auto_waves)
        self.restart_requested = False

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
        ox, oy = (int(round(c)) for c in self.camera.offset)
        s = self.screen
        s.fill(config.BG_COLOR)
        # Floor
        pygame.draw.rect(
            s,
            config.FLOOR_COLOR,
            (
                int(config.PLAY_LEFT) + ox,
                int(config.PLAY_TOP) + oy,
                int(config.PLAY_RIGHT - config.PLAY_LEFT),
                int(config.PLAY_BOTTOM - config.PLAY_TOP),
            ),
        )
        # Walls
        w = int(config.WALL_THICKNESS)
        pygame.draw.rect(s, config.WALL_COLOR, (ox, oy, config.WINDOW_WIDTH, w))
        pygame.draw.rect(
            s, config.WALL_COLOR,
            (ox, int(config.PLAY_BOTTOM) + oy, config.WINDOW_WIDTH, w),
        )
        pygame.draw.rect(s, config.WALL_COLOR, (ox, oy, w, config.WINDOW_HEIGHT))
        rx = int(config.PLAY_RIGHT) + ox
        pygame.draw.rect(s, config.WALL_COLOR, (rx, oy, w, int(config.DOOR_Y0)))
        pygame.draw.rect(
            s, config.WALL_COLOR,
            (rx, int(config.DOOR_Y1) + oy, w,
             config.WINDOW_HEIGHT - int(config.DOOR_Y1)),
        )
        # Door (§7.4: locked seal, slide animation, light spill beyond)
        door = self.arena.door
        if door.open:
            y0 = int(config.DOOR_Y0) + oy
            gap = int(config.DOOR_Y1 - config.DOOR_Y0)
            h = int(gap * (1.0 - door.anim))
            band = (gap - h) // 2  # warm light in the revealed part
            if band > 0:
                warm = (128, 100, 50)
                pygame.draw.rect(s, warm, (rx, y0, w, band))
                pygame.draw.rect(s, warm, (rx, y0 + gap - band, w, band))
            if h > 0:
                cy = y0 + gap // 2
                pygame.draw.rect(s, config.DOOR_OPEN_COLOR,
                                 (rx, cy - h // 2, w, h))
        else:
            pygame.draw.rect(
                s, config.DOOR_LOCKED_COLOR,
                (rx, int(config.DOOR_Y0) + oy, w,
                 int(config.DOOR_Y1 - config.DOOR_Y0)),
            )
        # Pillars
        for px, py in config.PILLARS:
            pygame.draw.circle(
                s, config.PILLAR_COLOR,
                (int(px) + ox, int(py) + oy), int(config.PILLAR_RADIUS),
            )
        # Pickups: coins, hearts, runes (§7.3)
        render_pickups(self, s, (ox, oy))
        # Zones (flame telegraph, comet residue)
        for z in self.zones:
            zx, zy = int(z["pos"][0]) + ox, int(z["pos"][1]) + oy
            if z["kind"] == "flame":
                prog = 1.0 - max(0.0, z["delay"]) / z["total_delay"]
                r = max(3, int(z["radius"] * (0.35 + 0.65 * prog)))
                pygame.draw.circle(s, (96, 28, 24), (zx, zy), r)  # filled
                pygame.draw.circle(s, config.TELEGRAPH_RED, (zx, zy), r, 2)
            else:
                pygame.draw.circle(s, (118, 56, 18),
                                   (zx, zy), int(z["radius"]))  # residue fill
                pygame.draw.circle(s, (255, 122, 42),
                                   (zx, zy), int(z["radius"]), 2)
        # Enemies: portals, windup telegraphs, bodies (§8.4)
        render_enemies(self, s, (ox, oy))
        # Projectiles
        for pr in self.projectiles:
            pygame.draw.circle(
                s, pr.color,
                (int(pr.pos[0]) + ox, int(pr.pos[1]) + oy),
                max(2, int(pr.radius)),
            )
        # Player
        p = self.player
        px, py = int(p.pos[0]) + ox, int(p.pos[1]) + oy
        color = config.DODGE_COLOR if p.dodging else config.PLAYER_COLOR
        pygame.draw.circle(s, color, (px, py), int(p.radius))
        tip = (
            px + int(math.cos(p.aim) * (p.radius + 8)),
            py + int(math.sin(p.aim) * (p.radius + 8)),
        )
        pygame.draw.line(s, color, (px, py), tip, 3)
        # Reticle (§2: the ring is the aim cue; no laser line)
        mx, my = int(self.input.mouse[0]) + ox, int(self.input.mouse[1]) + oy
        pygame.draw.circle(s, config.AIM_COLOR, (mx, my), 6, 1)
        # Floating text, particles, beams
        self.fx.render(s, (ox, oy))
        # HUD and overlays (§9, §7.4)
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
                        self.running = False  # END: quit
                elif event.key == pygame.K_r and self.state in (State.END,
                                                                State.PAUSE):
                    self.running = False
                    self.restart_requested = True
                elif event.key == pygame.K_q and self.state is State.PAUSE:
                    self.running = False  # quit from pause (§2)
                elif event.key == pygame.K_m:
                    audio.toggle_drone()
                elif event.key in (pygame.K_LSHIFT, pygame.K_RSHIFT):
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
                    self.input.light = True
                elif event.button == 3:
                    self.input.heavy = True
                elif event.button == 4:  # wheel up: previous weapon (§2)
                    self.input.switch_to = (self.player.weapon_index - 1) % 3
                elif event.button == 5:  # wheel down: next weapon
                    self.input.switch_to = (self.player.weapon_index + 1) % 3
        keys = pygame.key.get_pressed()
        mx = int(keys[pygame.K_d]) - int(keys[pygame.K_a])
        my = int(keys[pygame.K_s]) - int(keys[pygame.K_w])
        self.input.move = (float(mx), float(my))
        self.input.mouse = tuple(float(c) for c in pygame.mouse.get_pos())
        # Held LMB re-presses light every frame; the executor's buffer and
        # queue chain it within the combo window (§4.1). MOUSEBUTTONDOWN
        # above still covers clicks shorter than one frame.
        if pygame.mouse.get_pressed()[0]:
            self.input.light = True