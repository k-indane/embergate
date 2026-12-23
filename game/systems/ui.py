"""HUD, banners, weapon-select menu, pause overlay, end screen, and the
grade table.

GAME_DESIGN.md §9 (HUD), §7.4 (end screen and grades), retemed as
riveted Night City steel (operator spec §5): dark-steel bars frame the
top and bottom edges, widgets sit in recessed bezels. Every functional
element of the original HUD is preserved (HP bar + mercy flash, dodge
pip, ability radial + heavy arc — the weapon-slot tray is gone, the
run is locked to its starting weapon — coin counter, timer,
wave banners, rune prompt + hover labels); only the chrome changed.

Fonts and overlay surfaces are created lazily and cached once (§10.6:
no per-frame surface creation). Rust/rivet art draws from a fixed
seed, separate from the game RNG, so frames stay reproducible.
"""

import math
import random

import pygame

from .. import audio, config, theme
from ..entities.pickups import RUNE_COLORS, Rune
from . import music
from .flames import RUNE_KEYS

_HUD_OVERLAY = None
_PAUSE_OVERLAY = None
_FADE_OVERLAY = None
_MENU_OVERLAY = None
_END_BG = None    # baked death-screen backdrop (lazy, like the overlays)
_ART_SEED = 9137  # fixed: HUD rust/rivet art is deterministic across runs
_PROG_CACHE = {}  # lazy: 'Level 1 -> 2 -> 3' surfaces per rune level
_CHIP_CACHE = {}  # lazy: (key, level) -> baked always-on prompt chip
_PROMPT_CHIPS_Y = 244  # always-on chip row under the ember banner

RUNE_LABELS = {
    "edge": "Edge: +20% damage",
    "haste": "Haste: +15% move, +10% dodge speed",
    "timing": "Timing: dodge cooldown 0.55 to 0.42",
}

# --- Ember prompt level progression (operator addendum, decision D7) ------
# Pure presentation: the progression segments and their colors. The
# current level reads BLUE, the level you will become is highlighted
# (bright accent + glow), and a maxed rune reads red.
LEVEL_BLUE = (96, 168, 255)     # the level you are at
LEVEL_HOT = theme.GOLD_BRIGHT   # the level you will become
LEVEL_MAX = config.NUM_RED      # maxed: red text
LEVEL_DIM = (132, 140, 150)     # unearned levels

# --- 9-slot rune stack tracker (operator addendum) -------------------------
# Bottom-left above the HP tray: three sockets per rune color. Fixed
# geometry shared by the baked overlay (empty sockets) and the
# per-frame fills (stack levels).
_TRACKER_TRAY = pygame.Rect(14, 620, 188, 28)
_TRACKER_SLOT = 16
_TRACKER_GAP = 3
_TRACKER_GROUP_GAP = 8

GRADE_COLORS = {
    "S": (255, 210, 122),
    "A": (120, 220, 255),
    "B": (235, 235, 245),
    "C": (160, 160, 175),
}

# Weapon-select menu copy, keyed by weapon name (RUNE_LABELS precedent).
# Pure presentation: the strings paraphrase config.WEAPONS mechanics; a
# missing entry degrades to the weapon name so the menu can never crash.
WEAPON_MENU = {
    "Repeater": {
        "role": "RANGED — POKE & PUNISH",
        "light": "3-round burst; hit 3 pierces",
        "heavy": "Scattershot — 7-pellet fan, Sunder (+25% damage taken)",
        "ability": "Fan of Shots — 5-bolt spread",
        "accent": theme.NEON_CYAN,
    },
    "Ember Blade": {
        "role": "MELEE — SPACING & BURST",
        "light": "3-hit combo; every hit lunges forward; hit 3 staggers",
        "heavy": "Spin Cleave — 360° AoE + stagger",
        "ability": "Dash Slash — offensive dash, no i-frames",
        "accent": theme.GOLD_BRIGHT,
    },
    "Arcane Focus": {
        "role": "MAGE — ZONE CONTROL",
        "light": "Bolt, chain lightning, burning ground",
        "heavy": "Comet — big AoE + lingering burn zone",
        "ability": "Blink — teleport to cursor",
        "accent": theme.VIOLET,
    },
}


def reset_cache():
    """Drop cached fonts and overlay surfaces. They go stale across a
    pygame.quit()/init() cycle, so every new Game calls this."""
    global _HUD_OVERLAY, _PAUSE_OVERLAY, _FADE_OVERLAY, _MENU_OVERLAY, _END_BG
    _HUD_OVERLAY = None
    _PAUSE_OVERLAY = None
    _FADE_OVERLAY = None
    _MENU_OVERLAY = None
    _END_BG = None
    _PROG_CACHE.clear()
    _CHIP_CACHE.clear()
    _CHIP_BACKING.clear()


# --- Ember prompt progression + rune tracker pure functions ----------------

def progression_segments(level, cap=None):
    """Pure: the 'Level 1 -> 2 -> 3' segments for a rune at `level`.

    Each segment is (text, kind) with kind one of dim | blue (the
    level you are at) | hot (the level you will become, highlighted)
    | red (maxed). At cap the top number and the MAX tag read red;
    below cap the current number is blue and the next one is hot."""
    cap = config.RUNE_STACK_CAP if cap is None else cap
    level = max(0, min(cap, int(level)))
    segs = [("Level ", "dim")]
    for n in range(1, cap + 1):
        if n > 1:
            segs.append((" -> ", "dim"))
        if level >= cap:
            kind = "red" if n == cap else "dim"
        elif n == level:
            kind = "blue"
        elif n == level + 1:
            kind = "hot"
        else:
            kind = "dim"
        segs.append((str(n), kind))
    if level >= cap:
        segs.append((" MAX", "red"))
    return tuple(segs)


def _build_progression(level):
    """Bake the progression line once per level (§10.6: no per-frame
    surface creation; the hot number rides theme.neon_text's cache)."""
    font = theme.font("digital", 13)
    colors = {"dim": LEVEL_DIM, "blue": LEVEL_BLUE, "hot": LEVEL_HOT,
              "red": LEVEL_MAX}
    parts = []
    for text, kind in progression_segments(level):
        if kind == "hot":
            parts.append(theme.neon_text("digital", 13, text, LEVEL_HOT,
                                         glow=theme.AMBER, glow_steps=2))
        else:
            parts.append(font.render(text, True, colors[kind]))
    width = sum(p.get_width() for p in parts)
    height = max(p.get_height() for p in parts)
    out = pygame.Surface((width, height), pygame.SRCALPHA)
    x = 0
    for part in parts:
        out.blit(part, (x, (height - part.get_height()) // 2))
        x += part.get_width()
    return out


def _progression_surface(level):
    """Lazy-cached 'Level 1 -> 2 -> 3' surface for `level` (0..cap)."""
    level = max(0, min(config.RUNE_STACK_CAP, int(level)))
    surf = _PROG_CACHE.get(level)
    if surf is None:
        surf = _build_progression(level)
        _PROG_CACHE[level] = surf
    return surf


def _chip_surface(key, level):
    """Bake one always-visible prompt chip once per (key, level):
    the rune name beside its 'Level 1 -> 2 -> 3' progression. Reuses
    the baked progression surface (§10.6: no per-frame surface
    creation)."""
    ck = (key, max(0, min(config.RUNE_STACK_CAP, int(level))))
    surf = _CHIP_CACHE.get(ck)
    if surf is not None:
        return surf
    prog = _progression_surface(ck[1])
    kt = theme.font("industrial", 13).render(key.upper(), True,
                                             (150, 158, 170))
    h = max(kt.get_height(), prog.get_height())
    surf = pygame.Surface((kt.get_width() + 8 + prog.get_width(), h),
                          pygame.SRCALPHA)
    surf.blit(kt, (0, (h - kt.get_height()) // 2))
    surf.blit(prog, (kt.get_width() + 8, (h - prog.get_height()) // 2))
    _CHIP_CACHE[ck] = surf
    return surf


_CHIP_BACKING: dict = {}  # lazy: (w, h) -> faint dark strip behind the chips


def _chip_backing(w, h):
    """Faint dark strip so the chip row reads over busy floor art;
    baked per size (§10.6: no per-frame surface creation)."""
    key = (w, h)
    surf = _CHIP_BACKING.get(key)
    if surf is None:
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        # Opaque dark plate, same fill as the hover-label plate: bright
        # props passing behind the row (saw blades, hazard panels) can
        # never wash out the numbers.
        surf.fill((12, 15, 20, 255))
        _CHIP_BACKING[key] = surf
    return surf


def _draw_rune_chips(s, runes, y):
    """Three 'KEY Level 1 -> 2 -> 3' chips under the ember prompt
    (decision D7): the stack progression reads without hovering —
    current level blue, the level you will become highlighted,
    maxed red. The glyphs stay boxless; only a faint backing strip
    sits behind the row."""
    chips = [_chip_surface(k, runes.get(k, 0)) for k in RUNE_KEYS]
    gap = 18
    total = sum(c.get_width() for c in chips) + gap * (len(chips) - 1)
    x0 = config.WINDOW_WIDTH // 2 - total // 2
    h = max(c.get_height() for c in chips)
    s.blit(_chip_backing(total + 16, h + 10), (x0 - 8, y - 5))
    x = x0
    for c in chips:
        s.blit(c, (x, y + (h - c.get_height()) // 2))
        x += c.get_width() + gap


def rune_slot_rects():
    """Fixed geometry for the 9 tracker sockets (3 per rune color,
    edge/haste/timing groups), shared by the baked overlay and the
    per-frame fills."""
    rects = []
    x = _TRACKER_TRAY.x + 5
    y = _TRACKER_TRAY.y + 6
    for g in range(3):
        for i in range(3):
            rects.append(pygame.Rect(
                x + i * (_TRACKER_SLOT + _TRACKER_GAP), y,
                _TRACKER_SLOT, _TRACKER_SLOT))
        x += 3 * _TRACKER_SLOT + 2 * _TRACKER_GAP + _TRACKER_GROUP_GAP
    return tuple(rects)


def rune_slot_states(runer):
    """Pure: 9 (key, filled) states for the tracker — slot i of a rune
    key is filled while the stack level exceeds i (cap RUNE_STACK_CAP).
    A pure function of game.runes; nothing else feeds it."""
    states = []
    for key in ("edge", "haste", "timing"):
        level = max(0, min(config.RUNE_STACK_CAP,
                           int(runer.get(key, 0) or 0)))
        for i in range(config.RUNE_STACK_CAP):
            states.append((key, i < level))
    return tuple(states)


def grade(stats):
    """S/A/B/C from run time and hits taken (§7.4)."""
    t = stats["time"]
    hits = stats["hits_taken"]
    if t <= config.GRADE_S_TIME and hits <= config.GRADE_S_HITS:
        return "S"
    if t <= config.GRADE_A_TIME and hits <= config.GRADE_A_HITS:
        return "A"
    if t <= config.GRADE_B_TIME:
        return "B"
    return "C"


def grade_run(stats, rooms):
    """S/A/B/C for a full dungeon run: the per-room budgets scale the
    demo thresholds with run length (plan §3)."""
    t = stats["time"]
    hits = stats["hits_taken"]
    rooms = max(1, rooms)
    if t <= config.GRADE_S_ROOM_TIME * rooms and hits <= config.GRADE_S_HITS:
        return "S"
    if t <= config.GRADE_A_ROOM_TIME * rooms:
        return "A"
    if t <= config.GRADE_B_ROOM_TIME * rooms:
        return "B"
    return "C"


def draw_transition(game, s):
    """Room-transition fade: black out, swap rooms, black in."""
    global _FADE_OVERLAY
    if _FADE_OVERLAY is None:
        _FADE_OVERLAY = pygame.Surface(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT), pygame.SRCALPHA)
    total = config.ROOM_FADE_TIME
    if game.transition_phase == "out":
        k = 1.0 - max(0.0, game.transition_t) / total
    else:
        k = max(0.0, game.transition_t) / total
    _FADE_OVERLAY.fill((8, 10, 14, int(255 * min(1.0, max(0.0, k)))))
    s.blit(_FADE_OVERLAY, (0, 0))


def _draw_run_hud(game, s):
    """Room counter + boss bar (dungeon runs only). Room labels read
    the node's kind: supply posts, the gatekeeper, and the final room
    each get their own call-out; combat rooms show ROOM n/total."""
    if game.dungeon is None:
        return
    w = config.WINDOW_WIDTH
    total = len(game.dungeon.nodes)
    node = game.dungeon.node(game.room_index)
    kind = node.kind
    if kind == "shop":
        label = f"SUPPLY POST {node.number}/{total}"
    elif kind == "boss":
        label = "FINAL ROOM"
    elif kind == "gatekeeper":
        label = f"GATEKEEPER — ROOM {node.number}"
    else:
        label = f"ROOM {node.number}/{total}"
    surf = theme.neon_text("industrial", 22, label, theme.ICE_WHITE,
                           glow=theme.NEON_CYAN)
    s.blit(surf, (w // 2 - surf.get_width() // 2, 8))
    boss = game.boss_enemy
    if boss is not None:
        bw, bh = 420, 14
        bx = w // 2 - bw // 2
        by = 42
        frac = max(0.0, min(1.0, boss.hp / max(1e-6, boss.max_hp)))
        fill = getattr(boss, "bar_color", None)
        if fill is None:
            fill = (config.WARDEN_ENRAGE_COLOR
                    if getattr(boss, "enraged", False)
                    else config.WARDEN_COLOR)
        pygame.draw.rect(s, (30, 14, 12), (bx, by, bw, bh))
        fw = int(bw * frac)
        pygame.draw.rect(s, fill, (bx, by, fw, bh))
        pygame.draw.rect(s, theme.lighten(fill, 0.35), (bx, by, fw, 2))
        # phase-threshold ticks: the bar shows where acts break
        for mark in getattr(boss, "PHASE_MARKS", ()):
            tx = bx + int(bw * max(0.0, min(1.0, mark)))
            pygame.draw.line(s, (10, 12, 16), (tx, by - 2),
                             (tx, by + bh + 2), 2)
        pygame.draw.rect(s, theme.STEEL_EDGE,
                         (bx - 2, by - 2, bw + 4, bh + 4), 1)
        name = theme.font("industrial", 15).render(
            getattr(boss, "BAR_NAME", "THE WARDEN"), True, (255, 214, 186))
        s.blit(name, (bx, by + bh + 5))


def _clock(t):
    t = int(t)
    return f"{t // 60:02d}:{t % 60:02d}"


def _center_text(s, text, size, color, y, role="industrial"):
    surf = theme.font(role, size).render(text, True, color)
    s.blit(surf, (config.WINDOW_WIDTH // 2 - surf.get_width() // 2, y))


def _center_neon(s, text, role, size, color, glow, y):
    surf = theme.neon_text(role, size, text, color, glow=glow)
    s.blit(surf, (config.WINDOW_WIDTH // 2 - surf.get_width() // 2, y))


# --- Static steel chrome (built once, blitted per frame) -------------------

def _tray(s, rect):
    """Recessed steel widget tray with bevel and corner rivets."""
    pygame.draw.rect(s, (*theme.STEEL, 255), rect)
    pygame.draw.line(s, (*theme.lighten(theme.STEEL, 0.30), 255),
                     rect.topleft, rect.topright, 1)
    pygame.draw.line(s, (*theme.mix(theme.STEEL, (0, 0, 0), 0.45), 255),
                     rect.bottomleft, rect.bottomright, 1)
    pygame.draw.rect(s, (*theme.OUTLINE, 255), rect, 1)
    for rx, ry in ((rect.left + 4, rect.top + 4), (rect.right - 5, rect.top + 4),
                   (rect.left + 4, rect.bottom - 5),
                   (rect.right - 5, rect.bottom - 5)):
        pygame.draw.circle(s, (*theme.lighten(theme.STEEL, 0.5), 255),
                           (rx, ry), 1)


def _build_overlay():
    """Semi-transparent steel bars framing the top/bottom edges (spec
    §5) plus the opaque widget trays. Storefront neon bleeds through
    the bars; widgets stay crisp on top."""
    w, h = config.WINDOW_WIDTH, config.WINDOW_HEIGHT
    bar_h = int(config.WALL_THICKNESS)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    rng = random.Random(_ART_SEED)
    for by, trim in ((0, theme.NEON_CYAN), (h - bar_h, theme.NEON_PINK)):
        bar = pygame.Rect(0, by, w, bar_h)
        pygame.draw.rect(s, (*theme.STEEL, 160), bar)
        for _ in range(30):  # rust streaks
            rx = rng.uniform(0, w - 10)
            ry = by + rng.uniform(2, bar_h - 7)
            pygame.draw.rect(
                s, (*theme.mix(theme.STEEL, theme.RUST,
                               rng.uniform(0.45, 0.85)), 150),
                (int(rx), int(ry), rng.uniform(3, 9), rng.uniform(2, 5)))
        for rx in range(14, w, 34):  # rivets
            for ry in (by + 6, by + bar_h - 7):
                pygame.draw.circle(s, (*theme.lighten(theme.STEEL, 0.5), 235),
                                   (rx, ry), 1)
                pygame.draw.circle(
                    s, (*theme.mix(theme.STEEL, (0, 0, 0), 0.5), 235),
                    (rx, ry), 1, 1)
        ty = by + bar_h - 2 if by == 0 else by  # inner neon trim
        pygame.draw.rect(s, (*theme.dim(trim, 0.45), 210), (0, ty, w, 2))
        pygame.draw.rect(s, (*trim, 150), (0, ty, w, 1))
    # bottom-left: HP bezel + dash-orb tray
    tray = pygame.Rect(14, 652, 278, 42)
    _tray(s, tray)
    pygame.draw.rect(s, (14, 17, 22, 255), (20, 660, 228, 24))
    pygame.draw.circle(s, (14, 17, 22, 255), (262, 672), 12)
    # bottom-left above the HP tray: the 9-slot rune tracker sockets
    # (3 per rune color; the fills draw per frame from game.runes)
    _tray(s, _TRACKER_TRAY)
    for key, rect in zip(("edge",) * 3 + ("haste",) * 3
                         + ("timing",) * 3, rune_slot_rects()):
        pygame.draw.rect(s, (14, 17, 22, 255), rect)
        pygame.draw.rect(s, (*theme.dim(RUNE_COLORS[key], 0.40), 255),
                         rect, 1)
    # bottom-center: chamfered relic socket plate
    ax, ay = w // 2, 672
    plate = [(ax - 22, ay - 10), (ax - 14, ay - 20), (ax + 14, ay - 20),
             (ax + 22, ay - 10), (ax + 22, ay + 10), (ax + 14, ay + 20),
             (ax - 14, ay + 20), (ax - 22, ay + 10)]
    pygame.draw.polygon(s, (*theme.STEEL, 255), plate)
    pygame.draw.polygon(s, (*theme.lighten(theme.STEEL, 0.30), 255), plate, 1)
    inner = [(ax + (px - ax) * 0.72, ay + (py - ay) * 0.72)
             for px, py in plate]
    pygame.draw.polygon(s, (16, 19, 24, 255), inner)
    return s


def draw_hud(game, s):
    global _HUD_OVERLAY
    w = config.WINDOW_WIDTH
    p = game.player
    waves = game.waves
    if _HUD_OVERLAY is None:
        _HUD_OVERLAY = _build_overlay()
    s.blit(_HUD_OVERLAY, (0, 0))

    # --- top-left: gold coin + white counter + cyan shard (spec §5) ---
    theme.glow(s, (30, 20), 7, theme.GOLD, rings=1, step=3)
    pygame.draw.circle(s, (150, 110, 20), (30, 20), 8)
    pygame.draw.circle(s, (255, 215, 0), (30, 20), 7)
    pygame.draw.circle(s, (255, 244, 180), (28, 18), 2)
    count = str(game.stats["coins"])
    surf = theme.font("digital", 24).render(count, True, (240, 246, 252))
    s.blit(surf, (44, 8))
    sx = 44 + surf.get_width() + 12
    theme.glow(s, (sx + 6, 20), 6, theme.NEON_CYAN, rings=1, step=3)
    pygame.draw.polygon(s, theme.NEON_CYAN,
                        [(sx + 6, 13), (sx + 12, 20), (sx + 6, 27),
                         (sx, 20)])
    pygame.draw.polygon(s, theme.lighten(theme.NEON_CYAN, 0.5),
                        [(sx + 6, 16), (sx + 9, 20), (sx + 6, 24),
                         (sx + 3, 20)])

    # --- top-right: ice-white digital run timer ---
    t = _clock(game.stats["time"])
    surf = theme.neon_text("digital", 26, t, theme.ICE_WHITE,
                           glow=theme.NEON_CYAN)
    s.blit(surf, (w - 20 - surf.get_width(), 6))
    _draw_run_hud(game, s)

    # --- bottom-left: crimson HP in its bezel + cyan dash orb ---
    bx, by = config.HP_BAR_POS
    bw, bh = config.HP_BAR_SIZE
    max_hp = float(getattr(game.settings, "player_hp", config.PLAYER_HP))
    frac = max(0.0, p.hp / max_hp) if max_hp > 0.0 else 0.0
    if frac > 0.0:
        fill = (255, 255, 255) if p.mercy_t > 0.0 else config.HP_BAR_COLOR
        fw = int(bw * frac)
        pygame.draw.rect(s, fill, (bx, by, fw, bh))
        pygame.draw.rect(s, theme.lighten(fill, 0.35), (bx, by, fw, 2))
        pygame.draw.rect(s, theme.mix(fill, (0, 0, 0), 0.4),
                         (bx, by + bh - 2, fw, 2))
        for tx in range(int(bx) + 22, int(bx + fw), 22):  # segments
            pygame.draw.line(s, theme.mix(fill, (0, 0, 0), 0.55),
                             (tx, by + 1), (tx, by + bh - 2), 1)
        pygame.draw.rect(s, theme.dim(fill, 0.22), (bx, by + bh, fw, 2))
    pygame.draw.rect(s, theme.STEEL_EDGE, (bx - 4, by - 4, bw + 8, bh + 8), 1)

    oc = (int(bx + bw + 18), int(by + bh // 2))
    # Ready keys off available dash charges (base max 1 behaves exactly
    # like the old dodge_cd gate; fleetfoot's second charge shows here).
    ready = p.dodge_charges > 0 or p.dodging
    if ready:
        pygame.draw.circle(s, theme.dim(theme.CYAN_ORB, 0.22), oc, 13, 1)
        pygame.draw.circle(s, theme.dim(theme.CYAN_ORB, 0.40), oc, 10, 1)
        pygame.draw.circle(s, theme.OUTLINE, oc, 9)
        pygame.draw.circle(s, theme.CYAN_ORB, oc, 8)
        pygame.draw.circle(s, (214, 250, 255), oc, 3)
        pygame.draw.circle(s, (255, 255, 255), oc, 1)
    else:
        pygame.draw.circle(s, theme.OUTLINE, oc, 9)
        pygame.draw.circle(s, (96, 102, 112), oc, 8)
        total = max(1e-6, p.dodge_cooldown())
        frac_cd = min(1.0, max(0.0, 1.0 - p.dodge_cd / total))
        pygame.draw.arc(s, theme.dim(theme.CYAN_ORB, 0.7),
                        pygame.Rect(oc[0] - 11, oc[1] - 11, 22, 22),
                        -math.pi / 2, -math.pi / 2 + 2 * math.pi * frac_cd, 2)
    # Fleetfoot charge pips under the orb — drawn only while the flame
    # is owned, so the base HUD stays pixel-identical.
    if p.max_dodge_charges > 1:
        for i in range(p.max_dodge_charges):
            px = oc[0] - 7 + i * 14
            lit = i < p.dodge_charges
            pygame.draw.circle(s, theme.CYAN_ORB if lit else (60, 66, 76),
                               (px, oc[1] + 17), 2)
            pygame.draw.circle(s, theme.OUTLINE, (px, oc[1] + 17), 3, 1)

    # --- bottom-left: 9-slot rune stack tracker (3 per rune color) ----
    # Pure function of game.runes; empty sockets are baked chrome, the
    # fills draw here.
    for (key, filled), rect in zip(rune_slot_states(game.runes),
                                   rune_slot_rects()):
        if filled:
            col = RUNE_COLORS[key]
            pygame.draw.rect(s, col, rect)
            pygame.draw.rect(s, theme.lighten(col, 0.5),
                             (rect.x, rect.y, rect.w, 2))
            theme.glow(s, rect.center, 5, col, rings=1, step=2)

    # --- bottom-center: chamfered socket + amber relic diamond ---
    wi = p.weapon_index
    ab = config.WEAPONS[wi]
    ax, ay = w // 2, int(by + bh // 2)
    theme.glow(s, (ax, ay), 7, theme.GOLD_BRIGHT, rings=2, step=3)
    pygame.draw.polygon(s, theme.GOLD,
                        [(ax, ay - 8), (ax + 7, ay), (ax, ay + 8),
                         (ax - 7, ay)])
    pygame.draw.polygon(s, theme.lighten(theme.GOLD, 0.45),
                        [(ax, ay - 4), (ax + 3, ay), (ax, ay + 4),
                         (ax - 3, ay)])
    if ab.ability_cooldown > 0.0 and p.atk.ability_cd[wi] > 0.0:
        frac_cd = p.atk.ability_cd[wi] / ab.ability_cooldown
        pygame.draw.arc(s, theme.STEEL_EDGE,
                        pygame.Rect(ax - 17, ay - 17, 34, 34),
                        1.5708, 1.5708 + 6.2832 * (1.0 - frac_cd), 2)
    if ab.heavy_cooldown > 0.0 and p.atk.heavy_cd[wi] > 0.0:
        # Heavy feedback rings the socket now that the weapon-slot
        # tray is gone (operator lock, 2026-12-23).
        frac_hv = p.atk.heavy_cd[wi] / ab.heavy_cooldown
        pygame.draw.arc(s, theme.STEEL_EDGE,
                        pygame.Rect(ax - 22, ay - 22, 44, 44),
                        1.5708, 1.5708 + 6.2832 * (1.0 - frac_hv), 2)

    # --- wave banner + tranche sub-banner, top-center (§7.2) ---
    if waves.banner_t > 0.0 and waves.banner_text:
        _center_neon(s, waves.banner_text, "industrial", 44,
                     config.NUM_GOLD, theme.AMBER, 90)
    if waves.sub_banner_t > 0.0 and waves.sub_banner_text:
        _center_neon(s, waves.sub_banner_text, "industrial", 30,
                     config.NUM_RED, (190, 50, 44), 140)

    # --- rune prompt while the cache is out (§9): labels on hover ----
    if waves.cache_active and not waves.door_opened:
        _center_neon(s, "Choose your ember", "industrial", 30,
                     config.NUM_GOLD, theme.AMBER, 200)
        _draw_rune_chips(s, game.runes, _PROMPT_CHIPS_Y)
        mx, my = game.input.mouse
        for pk in game.pickups:
            if isinstance(pk, Rune) and not pk.picked and not pk.fading:
                dx, dy = mx - pk.pos[0], my - pk.pos[1]
                if dx * dx + dy * dy <= 40.0 * 40.0:
                    label = RUNE_LABELS[pk.key]
                    surf = theme.font("industrial", 16).render(
                        label, True, (235, 240, 248))
                    # Decision D7: the level progression rides under
                    # the hover label — current level blue, the level
                    # you will become highlighted, maxed red.
                    prog = _progression_surface(
                        int(game.runes.get(pk.key, 0) or 0))
                    pw = max(surf.get_width(), prog.get_width())
                    lx = int(pk.pos[0]) - pw // 2
                    ly = int(pk.pos[1]) - 34 - prog.get_height() - 3
                    if ly < _PROMPT_CHIPS_Y + 28:
                        # A top-ring rune's label would collide with the
                        # always-on chip row: flip it below the rune.
                        ly = int(pk.pos[1]) + 26
                    plate = pygame.Rect(lx - 5, ly - 3, pw + 10,
                                        surf.get_height()
                                        + prog.get_height() + 9)
                    pygame.draw.rect(s, (12, 15, 20), plate)
                    pygame.draw.rect(s, theme.dim(theme.GOLD_BRIGHT, 0.5),
                                     plate, 1)
                    s.blit(surf, (lx + (pw - surf.get_width()) // 2, ly))
                    s.blit(prog, (lx + (pw - prog.get_width()) // 2,
                                  ly + surf.get_height() + 3))


# Pause-menu slider rows: (key, label, track y, volume getter). One
# source of truth for paint AND mouse hit-testing; the rows sit far
# enough apart that the forgiving hit bands (inflate 14) never
# overlap. SFX applies per cue; music applies to the sounding track.
_PAUSE_SLIDERS = (
    ("sfx", "SFX", 336, audio.get_volume),
    ("music", "MUSIC", 380, music.get_music_volume),
)


def slider_rect(which):
    """The track rect of pause slider `which` ('sfx' | 'music')."""
    for key, _label, y, _getter in _PAUSE_SLIDERS:
        if key == which:
            return pygame.Rect(config.WINDOW_WIDTH // 2 - 130, y, 260, 8)
    raise KeyError(which)


def slider_from_x(which, x):
    """Map an x pixel onto slider `which`'s 0..1 track."""
    rect = slider_rect(which)
    return max(0.0, min(1.0, (x - rect.x) / float(rect.w)))


def slider_hit(which, pos):
    """True if pos is on (or near) slider `which`, for forgiving clicks."""
    return slider_rect(which).inflate(0, 14).collidepoint(pos)


def slider_at(pos):
    """Which pause slider (key or None) is under `pos` — one hit-test
    pass for the mouse handler."""
    for key, _label, _y, _getter in _PAUSE_SLIDERS:
        if slider_hit(key, pos):
            return key
    return None


def draw_pause(game, s):
    global _PAUSE_OVERLAY
    if _PAUSE_OVERLAY is None:
        _PAUSE_OVERLAY = pygame.Surface(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT), pygame.SRCALPHA)
        _PAUSE_OVERLAY.fill((4, 6, 10, 165))
    s.blit(_PAUSE_OVERLAY, (0, 0))
    plate = pygame.Rect(config.WINDOW_WIDTH // 2 - 180, 248, 360, 196)
    pygame.draw.rect(s, theme.STEEL, plate)
    pygame.draw.line(s, theme.lighten(theme.STEEL, 0.3), plate.topleft,
                     plate.topright, 1)
    pygame.draw.line(s, theme.mix(theme.STEEL, (0, 0, 0), 0.45),
                     plate.bottomleft, plate.bottomright, 1)
    pygame.draw.rect(s, theme.OUTLINE, plate, 1)
    theme.rivets(s, plate, inset=6, step=30)
    _center_neon(s, "PAUSED", "industrial", 48, theme.ICE_WHITE,
                 theme.NEON_CYAN, 262)
    # Volume sliders: click or drag to set. SFX applies per cue;
    # music applies to the sounding track at once.
    for _key, label, _y, get_vol in _PAUSE_SLIDERS:
        vol = get_vol()
        track = slider_rect(_key)
        _center_text(s, f"{label}  {int(round(vol * 100))}%", 18,
                     (170, 178, 190), track.y - 20)
        groove = track.inflate(8, 8)
        pygame.draw.rect(s, (14, 17, 22), groove, border_radius=5)
        pygame.draw.rect(s, theme.OUTLINE, groove, 1, border_radius=5)
        knob_x = track.x + int(vol * track.w)
        if knob_x > track.x:
            pygame.draw.rect(s, theme.NEON_CYAN,
                             (track.x, track.y + 2, knob_x - track.x,
                              track.h - 4), border_radius=2)
        pygame.draw.circle(s, theme.ICE_WHITE, (knob_x, track.centery), 9)
        pygame.draw.circle(s, theme.OUTLINE, (knob_x, track.centery), 9, 1)
    _center_text(s, "Esc resume · R restart · Q quit", 18,
                 (170, 178, 190), 414)


# --- Weapon-select menu (pre-launch) ---------------------------------------
# Geometry constants and the rect helpers below are the single source of
# truth for hit-testing (slider_rect pattern): core.py's mouse
# handler and draw_menu both read them, so pixels and clicks cannot drift.

_MENU_CARD_W, _MENU_CARD_H = 340, 244
_MENU_GAP, _MENU_CARD_Y = 40, 128
_MENU_START_Y = 650  # 320x44 plate
_MENU_START_H = 44

# Settings panel: a steel plate under the cards holding two columns of
# slider rows (group headers count as rows). Row order comes from
# settings.SLIDERS; the column split balances row counts.
_MENU_PANEL = pygame.Rect(0, 0, 0, 0)  # computed in _menu_layout()
_MENU_ROW_H = 21
_MENU_COL_W = 520
_MENU_MAX_COL_ROWS = 12


def menu_card_rects():
    """One rect per weapon card, in config.WEAPONS order, centered."""
    n = len(config.WEAPONS)
    total = n * _MENU_CARD_W + (n - 1) * _MENU_GAP
    x0 = (config.WINDOW_WIDTH - total) // 2
    return tuple(pygame.Rect(x0 + i * (_MENU_CARD_W + _MENU_GAP),
                             _MENU_CARD_Y, _MENU_CARD_W, _MENU_CARD_H)
                 for i in range(n))


def menu_start_rect():
    """The START plate rect (hit-test source of truth)."""
    return pygame.Rect(config.WINDOW_WIDTH // 2 - 160, _MENU_START_Y,
                       320, _MENU_START_H)


def _menu_layout():
    """Row layout for the settings panel (cached).

    Returns (panel_rect, entries, headers): entries is parallel to
    settings.SLIDERS with {"row": Rect, "track": Rect, "col": int};
    headers is [(group, x, y), ...] for the section titles. Rows stack
    per column; a group's header occupies the row above its first
    slider.
    """
    from .. import settings as settings_mod
    rows_per_group = {}
    for group in settings_mod.GROUPS:
        rows_per_group[group] = 1 + sum(
            1 for s in settings_mod.SLIDERS if s.group == group)
    # Greedy balance: a group joins the column with fewer rows while it
    # still fits the per-column cap.
    col_rows = [0, 0]
    col_of_group = {}
    for group in settings_mod.GROUPS:
        need = rows_per_group[group]
        c = 0 if col_rows[0] + need <= _MENU_MAX_COL_ROWS else \
            (1 if col_rows[1] + need <= _MENU_MAX_COL_ROWS else 0)
        col_of_group[group] = c
        col_rows[c] += need
    panel = pygame.Rect(config.WINDOW_WIDTH // 2 - 580, 380, 1160,
                        _MENU_MAX_COL_ROWS * _MENU_ROW_H + 16)
    col_x = (panel.x + 22, panel.x + 22 + _MENU_COL_W + 24)
    entries = []
    headers = []
    row_idx = [0, 0]
    emitted_headers = set()
    for spec in settings_mod.SLIDERS:
        group = spec.group
        col = col_of_group[group]
        if group not in emitted_headers:
            emitted_headers.add(group)
            headers.append((group, col_x[col],
                            panel.y + 8 + row_idx[col] * _MENU_ROW_H))
            row_idx[col] += 1
        r = row_idx[col]
        row_idx[col] += 1
        y = panel.y + 8 + r * _MENU_ROW_H
        row = pygame.Rect(col_x[col], y, _MENU_COL_W, _MENU_ROW_H)
        track = pygame.Rect(col_x[col] + 170, y + 6, 252, 8)
        entries.append({"row": row, "track": track, "col": col})
    return panel, entries, headers


_MENU_LAYOUT = None


def _slider_layout():
    global _MENU_LAYOUT
    if _MENU_LAYOUT is None:
        _MENU_LAYOUT = _menu_layout()
    return _MENU_LAYOUT


def menu_slider_track_rect(index: int):
    """Track rect of slider `index` (hit-test + drag source of truth)."""
    return _slider_layout()[1][index]["track"]


def menu_slider_hit(pos):
    """Slider index under `pos` (row inflated for forgiving clicks), or
    None. Group headers and empty space never hit."""
    for i, entry in enumerate(_slider_layout()[1]):
        if entry["row"].inflate(0, 3).collidepoint(pos):
            return i
    return None


def reset_menu_layout_cache():
    global _MENU_LAYOUT, _MENU_OVERLAY
    _MENU_LAYOUT = None
    _MENU_OVERLAY = None


def _weapon_menu_copy(name):
    """WEAPON_MENU entry for a weapon. A missing entry degrades to the
    weapon name alone so a config rename can never crash the menu."""
    entry = WEAPON_MENU.get(name)
    if entry is None:
        return {"role": "", "light": "", "heavy": "", "ability": "",
                "accent": theme.STEEL_EDGE}
    return entry


def _menu_body_lines(text, size, max_w):
    """Greedy word wrap at `size`, shrinking a point at a time until even
    the longest word fits max_w. Deterministic — no RNG, no per-frame
    surface churn beyond the font cache."""
    while size > 12:
        f = theme.font("industrial", size)
        if all(f.size(word)[0] <= max_w for word in text.split()):
            break
        size -= 1
    f = theme.font("industrial", size)
    lines, cur = [], ""
    for word in text.split():
        cand = word if not cur else cur + " " + word
        if f.size(cand)[0] <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines, size


def _draw_weapon_card(s, rect, index, weapon, selected):
    """One weapon card: steel panel in the draw_pause style, number
    badge, neon name, dimmed role, then LIGHT/HEAVY/ABILITY rows."""
    copy = _weapon_menu_copy(weapon.name)
    accent = copy["accent"]
    fill = (theme.lighten(theme.STEEL, 0.10) if selected
            else theme.mix(theme.STEEL, theme.SHADOW, 0.35))
    if selected:
        # Halo first: the opaque panel covers each ring's inner half,
        # leaving the glow arcing around the panel edge.
        theme.glow(s, rect.center, 170, accent, rings=2, step=4)
    pygame.draw.rect(s, fill, rect)
    pygame.draw.line(s, theme.lighten(fill, 0.30), rect.topleft,
                     rect.topright, 1)
    pygame.draw.line(s, theme.mix(fill, (0, 0, 0), 0.45), rect.bottomleft,
                     rect.bottomright, 1)
    border = (accent if selected
              else theme.mix(theme.STEEL_EDGE, theme.SHADOW, 0.45))
    pygame.draw.rect(s, border, rect, 2 if selected else 1)
    theme.rivets(s, rect, inset=7, step=34)
    # number badge, top-left corner
    badge = pygame.Rect(rect.left + 14, rect.top + 14, 30, 26)
    pygame.draw.rect(s, (12, 15, 20), badge)
    pygame.draw.rect(s, border, badge, 1)
    num = theme.font("digital", 16).render(
        str(index + 1), True,
        theme.ICE_WHITE if selected else (170, 178, 190))
    s.blit(num, (badge.centerx - num.get_width() // 2,
                 badge.centery - num.get_height() // 2))
    # weapon name (neon, card accent) + dimmed role line
    name = theme.neon_text("industrial", 24, weapon.name, accent,
                           glow=accent)
    s.blit(name, (rect.centerx - name.get_width() // 2, rect.top + 8))
    role = theme.font("industrial", 13).render(
        copy["role"], True, theme.dim(accent, 0.7))
    s.blit(role, (rect.centerx - role.get_width() // 2, rect.top + 48))
    pygame.draw.line(s, theme.mix(theme.STEEL_EDGE, theme.SHADOW, 0.35),
                     (rect.left + 16, rect.top + 68),
                     (rect.right - 16, rect.top + 68), 1)
    # LIGHT / HEAVY / ABILITY: fixed slots so all cards share a skeleton;
    # two wrapped body lines fit each 56 px slot.
    for slot_y, label, body in ((74, "LIGHT", copy["light"]),
                                (130, "HEAVY", copy["heavy"]),
                                (186, "ABILITY", copy["ability"])):
        y = rect.top + slot_y
        lab = theme.font("digital", 13).render(
            label, True, theme.dim(accent, 0.9))
        s.blit(lab, (rect.left + 18, y))
        lines, size = _menu_body_lines(body, 16, rect.w - 36)
        bf = theme.font("industrial", size)
        for j, ln in enumerate(lines):
            surf = bf.render(ln, True, (214, 222, 232))
            s.blit(surf, (rect.left + 18, y + 18 + j * 19))


def _draw_start_plate(s, weapon_name):
    """Steel tray with a gold-ish border; the label names the selected
    weapon, so it doubles as the selection feedback."""
    plate = menu_start_rect()
    _tray(s, plate)
    pygame.draw.rect(s, theme.GOLD, plate, 2)
    label = f"START — {weapon_name.upper()}"
    surf = theme.neon_text("industrial", 20, label, theme.ICE_WHITE,
                           glow=theme.GOLD_BRIGHT)
    s.blit(surf, (plate.centerx - surf.get_width() // 2,
                  plate.centery - surf.get_height() // 2))


def _draw_settings_panel(s, game):
    """The pre-run slider panel: grouped rows over a steel plate. Rows,
    tracks, and values all draw from settings.SLIDERS + the cached
    layout, so pixels and clicks share one geometry source."""
    from .. import settings as settings_mod
    panel, entries, headers = _slider_layout()
    settings_mode = game.menu_mode == "settings"
    fill = theme.mix(theme.STEEL, theme.SHADOW, 0.25)
    pygame.draw.rect(s, fill, panel)
    pygame.draw.line(s, theme.lighten(fill, 0.30), panel.topleft,
                     panel.topright, 1)
    pygame.draw.line(s, theme.mix(fill, (0, 0, 0), 0.45), panel.bottomleft,
                     panel.bottomright, 1)
    border = (theme.NEON_CYAN if settings_mode
              else theme.mix(theme.STEEL_EDGE, theme.SHADOW, 0.4))
    pygame.draw.rect(s, border, panel, 2 if settings_mode else 1)
    theme.rivets(s, panel, inset=6, step=44)
    # group headers with a rule trailing the name
    for group, hx, hy in headers:
        surf = theme.font("digital", 13).render(group, True,
                                                theme.dim(theme.NEON_CYAN,
                                                          0.8))
        s.blit(surf, (hx + 4, hy + 3))
        pygame.draw.line(s, theme.mix(theme.STEEL_EDGE, theme.SHADOW, 0.5),
                         (hx + 10 + surf.get_width(), hy + 10),
                         (hx + _MENU_COL_W - 10, hy + 10), 1)
    # slider rows
    accent = theme.NEON_CYAN
    for i, (spec, entry) in enumerate(
            zip(settings_mod.SLIDERS, entries)):
        value = getattr(game.pending_settings, spec.key)
        focused = settings_mode and i == game.menu_focus
        row, track = entry["row"], entry["track"]
        lab_col = theme.ICE_WHITE if focused else (186, 194, 204)
        surf = theme.font("industrial", 13).render(spec.label, True, lab_col)
        s.blit(surf, (row.x + 6, row.y + 3))
        groove = track.inflate(6, 6)
        pygame.draw.rect(s, (14, 17, 22), groove, border_radius=4)
        pygame.draw.rect(s, theme.OUTLINE, groove, 1, border_radius=4)
        frac = 0.0 if spec.hi <= spec.lo else \
            (value - spec.lo) / float(spec.hi - spec.lo)
        knob_x = track.x + int(frac * track.w)
        fill_col = theme.dim(accent, 0.9 if focused else 0.55)
        if knob_x > track.x:
            pygame.draw.rect(s, fill_col,
                             (track.x, track.y + 2, knob_x - track.x,
                              track.h - 4), border_radius=2)
        pygame.draw.circle(s, theme.ICE_WHITE if focused else (198, 206, 214),
                           (knob_x, track.centery), 7)
        pygame.draw.circle(s, accent if focused else theme.STEEL_EDGE,
                           (knob_x, track.centery), 7, 1)
        vsurf = theme.font("digital", 14).render(
            settings_mod.format_value(spec, value), True,
            accent if focused else (168, 176, 188))
        s.blit(vsurf, (row.right - 6 - vsurf.get_width(), row.y + 2))


def draw_menu(game, s):
    """Pre-launch screen over the baked room: dark overlay, title, three
    weapon cards, the settings slider panel, START plate, hints. Silent
    by design — the menu adds no audio cues (audio.py has no matching
    synth)."""
    global _MENU_OVERLAY
    if _MENU_OVERLAY is None:
        _MENU_OVERLAY = pygame.Surface(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT), pygame.SRCALPHA)
        _MENU_OVERLAY.fill((4, 6, 10, 200))
    s.blit(_MENU_OVERLAY, (0, 0))
    _center_neon(s, "EMBERGATE", "industrial", 56, theme.ICE_WHITE,
                 theme.AMBER, 14)
    _center_text(s, "CHOOSE YOUR WEAPON  ·  TUNE THE RUN", 17,
                 (170, 178, 190), 92)
    for i, (weapon, rect) in enumerate(
            zip(config.WEAPONS, menu_card_rects())):
        _draw_weapon_card(s, rect, i, weapon, i == game.menu_sel)
    _draw_settings_panel(s, game)
    sel = config.WEAPONS[game.menu_sel % len(config.WEAPONS)]
    _draw_start_plate(s, sel.name)
    if game.menu_mode == "settings":
        _center_text(s, "TAB weapons · UP/DOWN pick slider · LEFT/RIGHT "
                        "adjust · R reset · ENTER start", 15,
                     (186, 194, 204), 699)
    else:
        _center_text(s, "LEFT/RIGHT or 1-3 weapon · TAB run settings · "
                        "drag sliders · ENTER start · Esc quit", 15,
                     (186, 194, 204), 699)


def draw_end_fade(game, s):
    global _FADE_OVERLAY
    if _FADE_OVERLAY is None:
        _FADE_OVERLAY = pygame.Surface(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT), pygame.SRCALPHA)
    k = min(1.0, max(0.0,
                     1.0 - game.waves.end_fade_t / config.END_FADE_TIME))
    _FADE_OVERLAY.fill((8, 10, 14, int(255 * k)))
    s.blit(_FADE_OVERLAY, (0, 0))


def _weapons_used(game):
    used = game.stats["weapons_used"]
    names = [w.name for w in config.WEAPONS if w.name in used]
    return ", ".join(names) if names else "none"


def _weapon_breakdown(game):
    parts = [f"{name} {n}" for name, n in game.stats["kills_by_weapon"].items()
             if n]
    return " (" + ", ".join(parts) + ")" if parts else ""


def _end_background():
    """Bake the death-screen backdrop once (§10.6): a Night City dusk —
    dark steel sky fading into an ember horizon with drifting sparks.
    Deterministic art (fixed seed), opaque, cached like the overlays."""
    global _END_BG
    if _END_BG is not None:
        return _END_BG
    w, h = config.WINDOW_WIDTH, config.WINDOW_HEIGHT
    surf = pygame.Surface((w, h))
    top = (8, 10, 16)     # near-black steel sky
    bot = (48, 22, 12)    # ember-lit horizon
    for y in range(h):
        t = (y / float(h - 1)) ** 1.6   # the glow concentrates low
        col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
        pygame.draw.line(surf, col, (0, y), (w, y))
    glow = theme.mix(config.NUM_RED, theme.AMBER, 0.45)
    for r, a in ((360, 22), (260, 30), (170, 40), (95, 52)):
        ring = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        pygame.draw.circle(ring, (*glow, a), (r, r), r)
        surf.blit(ring, (w // 2 - r, h - 70 - r))
    rnd = random.Random(_ART_SEED + 17)
    for _ in range(70):
        x = rnd.randrange(16, w - 16)
        yf = rnd.random()
        y = int(h - 30 - yf * (h - 120))     # mostly low, some spread
        size = rnd.choice((1, 1, 2, 2, 3))
        col = rnd.choice((theme.AMBER, config.NUM_GOLD, (214, 96, 44)))
        spark = pygame.Surface((size * 2 + 2, size * 2 + 2), pygame.SRCALPHA)
        pygame.draw.circle(spark, (*col, int(80 + 150 * (1.0 - yf))),
                           (size + 1, size + 1), size)
        surf.blit(spark, (x, y))
    _END_BG = surf
    return surf


def draw_end_screen(game, s):
    # Themed backdrop instead of flat black: the baked ember dusk
    # paints over everything (the arena must not bleed through).
    s.blit(_end_background(), (0, 0))
    w = config.WINDOW_WIDTH
    # neon trim framing the run report
    pygame.draw.rect(s, theme.dim(theme.NEON_PINK, 0.5), (24, 72, w - 48, 2))
    pygame.draw.rect(s, theme.dim(theme.NEON_CYAN, 0.5),
                     (24, config.WINDOW_HEIGHT - 74, w - 48, 2))
    st = game.stats
    victory = game.waves.victory
    if game.dungeon is not None:
        rooms_total = len(game.dungeon.nodes)
        title = "RUN COMPLETE" if victory else "RUN FAILED"
        grade_letter = grade_run(st, rooms_total)
        rooms_line = f"Rooms cleared  {game.rooms_cleared}/{rooms_total}"
    else:
        title = "TRIAL COMPLETE" if victory else "TRIAL FAILED"
        grade_letter = grade(st)
        rooms_line = None
    _center_neon(s, title, "industrial", 56,
                 config.NUM_GOLD if victory else config.NUM_RED,
                 theme.AMBER if victory else (190, 50, 44), 104)
    surf = theme.neon_text("industrial", 72, f"Grade {grade_letter}",
                           GRADE_COLORS[grade_letter],
                           glow=GRADE_COLORS[grade_letter])
    s.blit(surf, (w // 2 - surf.get_width() // 2, 186))
    lines = []
    if rooms_line is not None:
        lines.append(rooms_line)
    lines.extend([
        f"Time  {_clock(st['time'])}",
        f"Kills  {st['kills']}" + _weapon_breakdown(game),
        f"Coins  {st['coins']}",
        f"Perfect dodges  {st['perfect_dodges']}",
        f"Hits taken  {st['hits_taken']}",
        f"Weapons used  {_weapons_used(game)}",
    ])
    y = 306
    for line in lines:
        _center_text(s, line, 26, (214, 222, 232), y)
        y += 38
    _center_text(s, "R restart, Esc quit", 22, (170, 178, 190), y + 24)