"""HUD, banners, weapon-select menu, pause overlay, end screen, and the
grade table.

GAME_DESIGN.md §9 (HUD), §7.4 (end screen and grades), retemed as
riveted Night City steel (operator spec §5): dark-steel bars frame the
top and bottom edges, widgets sit in recessed bezels. Every functional
element of the original HUD is preserved (HP bar + mercy flash, dodge
pip, ability radial, weapon slots + heavy arcs, coin counter, timer,
wave banners, rune prompt + hover labels); only the chrome changed.

Fonts and overlay surfaces are created lazily and cached once (§10.6:
no per-frame surface creation). Rust/rivet art draws from a fixed
seed, separate from the game RNG, so frames stay reproducible.
"""

import math
import random

import pygame

from .. import audio, config, theme
from ..entities.pickups import Rune

_HUD_OVERLAY = None
_PAUSE_OVERLAY = None
_FADE_OVERLAY = None
_MENU_OVERLAY = None
_ART_SEED = 9137  # fixed: HUD rust/rivet art is deterministic across runs

RUNE_LABELS = {
    "edge": "Edge: +20% damage",
    "haste": "Haste: +15% move, +10% dodge speed",
    "timing": "Timing: dodge cooldown 0.55 to 0.42",
}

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
    global _HUD_OVERLAY, _PAUSE_OVERLAY, _FADE_OVERLAY, _MENU_OVERLAY
    _HUD_OVERLAY = None
    _PAUSE_OVERLAY = None
    _FADE_OVERLAY = None
    _MENU_OVERLAY = None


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
    # bottom-right: weapon slot tray
    _tray(s, pygame.Rect(1146, 652, 118, 42))
    for i in range(3):
        pygame.draw.rect(s, (16, 19, 24, 255), (1150 + i * 34, 660, 36, 24))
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

    # --- bottom-left: crimson HP in its bezel + cyan dash orb ---
    bx, by = config.HP_BAR_POS
    bw, bh = config.HP_BAR_SIZE
    frac = max(0.0, p.hp / config.PLAYER_HP)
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
    ready = p.dodge_cd <= 0.0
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

    # --- bottom-right: numbered slots, active glows amber (spec §5) ---
    slot = 34
    sx = w - 24 - 3 * slot
    for i, weapon in enumerate(config.WEAPONS):
        x0 = sx + i * slot
        active = i == wi
        if active:
            pygame.draw.rect(s, theme.dim(theme.GOLD_BRIGHT, 0.30),
                             (x0 - 2, by - 2, slot, bh + 4), 1)
            pygame.draw.rect(s, (52, 57, 66), (x0, by, slot - 4, bh))
            pygame.draw.rect(s, theme.GOLD_BRIGHT, (x0, by, slot - 4, bh), 2)
        else:
            pygame.draw.rect(s, (36, 40, 47), (x0, by, slot - 4, bh))
            pygame.draw.rect(s, (88, 95, 103), (x0, by, slot - 4, bh), 1)
        s.blit(theme.font("digital", 13).render(
            str(i + 1), True,
            (226, 232, 240) if active else (150, 156, 165)),
            (x0 + 6, by + 2))
        hcd = p.atk.heavy_cd[i]
        if weapon.heavy_cooldown > 0.0 and hcd > 0.0:
            pygame.draw.arc(s, theme.STEEL_EDGE,
                            pygame.Rect(x0, by, slot - 4, bh),
                            1.5708,
                            1.5708 + 6.2832 * (1.0 - hcd / weapon.heavy_cooldown),
                            2)

    # --- wave banner + tranche sub-banner, top-center (§7.2) ---
    if waves.banner_t > 0.0 and waves.banner_text:
        _center_neon(s, waves.banner_text, "industrial", 44,
                     config.NUM_GOLD, theme.AMBER, 90)
    if waves.sub_banner_t > 0.0 and waves.sub_banner_text:
        _center_neon(s, waves.sub_banner_text, "industrial", 30,
                     config.NUM_RED, (190, 50, 44), 140)

    # --- rune prompt while the cache is out (§9): labels on hover ---
    if waves.cache_active and not waves.door_opened:
        _center_neon(s, "Choose your ember", "industrial", 30,
                     config.NUM_GOLD, theme.AMBER, 200)
        mx, my = game.input.mouse
        for pk in game.pickups:
            if isinstance(pk, Rune) and not pk.picked and not pk.fading:
                dx, dy = mx - pk.pos[0], my - pk.pos[1]
                if dx * dx + dy * dy <= 40.0 * 40.0:
                    label = RUNE_LABELS[pk.key]
                    surf = theme.font("industrial", 16).render(
                        label, True, (235, 240, 248))
                    lx = int(pk.pos[0]) - surf.get_width() // 2
                    ly = int(pk.pos[1]) - 34
                    plate = pygame.Rect(lx - 5, ly - 3,
                                        surf.get_width() + 10,
                                        surf.get_height() + 6)
                    pygame.draw.rect(s, (12, 15, 20), plate)
                    pygame.draw.rect(s, theme.dim(theme.GOLD_BRIGHT, 0.5),
                                     plate, 1)
                    s.blit(surf, (lx, ly))


def volume_slider_rect():
    """The pause-menu volume slider track (shared with mouse input)."""
    return pygame.Rect(config.WINDOW_WIDTH // 2 - 130, 352, 260, 8)


def volume_from_x(x):
    """Map an x pixel onto the 0..1 slider track."""
    rect = volume_slider_rect()
    return max(0.0, min(1.0, (x - rect.x) / float(rect.w)))


def volume_slider_hit(pos):
    """True if pos is on (or near) the slider, for forgiving clicks."""
    return volume_slider_rect().inflate(0, 22).collidepoint(pos)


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
    # Volume slider: click or drag to set; audio applies it per cue.
    vol = audio.get_volume()
    track = volume_slider_rect()
    _center_text(s, f"VOLUME  {int(round(vol * 100))}%", 18,
                 (170, 178, 190), track.y - 24)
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
                 (170, 178, 190), 408)


# --- Weapon-select menu (pre-launch) ---------------------------------------
# Geometry constants and the rect helpers below are the single source of
# truth for hit-testing (volume_slider_rect pattern): core.py's mouse
# handler and draw_menu both read them, so pixels and clicks cannot drift.

_MENU_CARD_W, _MENU_CARD_H = 340, 300
_MENU_GAP, _MENU_CARD_Y = 40, 200
_MENU_START_Y = 533  # 320x54 plate centered on y=560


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
                       320, 54)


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
    name = theme.neon_text("industrial", 27, weapon.name, accent,
                           glow=accent)
    s.blit(name, (rect.centerx - name.get_width() // 2, rect.top + 10))
    role = theme.font("industrial", 14).render(
        copy["role"], True, theme.dim(accent, 0.7))
    s.blit(role, (rect.centerx - role.get_width() // 2, rect.top + 58))
    pygame.draw.line(s, theme.mix(theme.STEEL_EDGE, theme.SHADOW, 0.35),
                     (rect.left + 16, rect.top + 80),
                     (rect.right - 16, rect.top + 80), 1)
    # LIGHT / HEAVY / ABILITY: fixed slots so all cards share a skeleton;
    # two wrapped body lines fit each 66 px slot.
    for slot_y, label, body in ((92, "LIGHT", copy["light"]),
                                (158, "HEAVY", copy["heavy"]),
                                (224, "ABILITY", copy["ability"])):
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
    surf = theme.neon_text("industrial", 22, label, theme.ICE_WHITE,
                           glow=theme.GOLD_BRIGHT)
    s.blit(surf, (plate.centerx - surf.get_width() // 2,
                  plate.centery - surf.get_height() // 2))


def draw_menu(game, s):
    """Pre-launch weapon select over the baked room: dark overlay, title,
    three weapon cards, START plate, hints. Silent by design — the menu
    adds no audio cues (audio.py has no matching synth)."""
    global _MENU_OVERLAY
    if _MENU_OVERLAY is None:
        _MENU_OVERLAY = pygame.Surface(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT), pygame.SRCALPHA)
        _MENU_OVERLAY.fill((4, 6, 10, 200))
    s.blit(_MENU_OVERLAY, (0, 0))
    _center_neon(s, "EMBERGATE", "industrial", 64, theme.ICE_WHITE,
                 theme.AMBER, 24)
    _center_text(s, "TRIAL ROOM — CHOOSE YOUR WEAPON", 19,
                 (170, 178, 190), 118)
    for i, (weapon, rect) in enumerate(
            zip(config.WEAPONS, menu_card_rects())):
        _draw_weapon_card(s, rect, i, weapon, i == game.menu_sel)
    sel = config.WEAPONS[game.menu_sel % len(config.WEAPONS)]
    _draw_start_plate(s, sel.name)
    _center_text(s, "Arrows / 1-3 select · Enter start · Esc quit", 17,
                 (170, 178, 190), 648)
    _center_text(s, "You can switch weapons mid-run with 1/2/3 or the "
                    "mouse wheel", 15, (140, 148, 158), 672)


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


def draw_end_screen(game, s):
    s.fill(config.BG_COLOR)  # opaque: the arena must not bleed through
    w = config.WINDOW_WIDTH
    # neon trim framing the run report
    pygame.draw.rect(s, theme.dim(theme.NEON_PINK, 0.5), (24, 72, w - 48, 2))
    pygame.draw.rect(s, theme.dim(theme.NEON_CYAN, 0.5),
                     (24, config.WINDOW_HEIGHT - 74, w - 48, 2))
    st = game.stats
    victory = game.waves.victory
    title = "TRIAL COMPLETE" if victory else "TRIAL FAILED"
    _center_neon(s, title, "industrial", 56,
                 config.NUM_GOLD if victory else config.NUM_RED,
                 theme.AMBER if victory else (190, 50, 44), 104)
    g = grade(st)
    surf = theme.neon_text("industrial", 72, f"Grade {g}", GRADE_COLORS[g],
                           glow=GRADE_COLORS[g])
    s.blit(surf, (w // 2 - surf.get_width() // 2, 186))
    lines = [
        f"Time  {_clock(st['time'])}",
        f"Kills  {st['kills']}" + _weapon_breakdown(game),
        f"Coins  {st['coins']}",
        f"Perfect dodges  {st['perfect_dodges']}",
        f"Hits taken  {st['hits_taken']}",
        f"Weapons used  {_weapons_used(game)}",
    ]
    y = 306
    for line in lines:
        _center_text(s, line, 26, (214, 222, 232), y)
        y += 38
    _center_text(s, "R restart, Esc quit", 22, (170, 178, 190), y + 24)