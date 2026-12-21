"""Night City theme: palette, font resolution, and shared draw helpers.

Pure presentation — no gameplay state and no RNG (scene decoration draws
from Scene's private Random in systems/scene.py, so frames stay
reproducible and simulation determinism is untouched).

Fonts are resolved through pygame.font.match_font with ordered
candidates per role, because SysFont(None) silently falls back to a
default face that renders tofu for kana. Caches go stale across a
pygame.quit()/init() cycle: Game.__init__ calls reset_cache().
"""

import pygame

# --- Palette (Night City Street retheme; spec §1-§5) ---------------------

ASPHALT_DEEP = (19, 24, 30)     # #13181E — figure-ground dark range
ASPHALT = (29, 36, 44)          # #1D242C
ASPHALT_MID = (24, 30, 37)
CRACK = (12, 16, 21)
CURB = (60, 66, 72)
CURB_EDGE = (84, 92, 99)
GUTTER = (15, 19, 24)

STEEL = (37, 42, 48)            # #252A30 — HUD bars
STEEL_DARK = (24, 28, 33)
STEEL_MID = (52, 58, 66)
STEEL_EDGE = (88, 96, 104)
RUST = (98, 60, 38)

NEON_PINK = (255, 63, 164)      # #FF3FA4
NEON_MAGENTA = (214, 36, 126)   # #D6247E
NEON_CYAN = (63, 224, 255)      # #3FE0FF
CYAN_ORB = (0, 229, 255)        # #00E5FF — dash/energy orb
GOLD = (232, 168, 56)           # #E8A838 — edgerunner jacket
GOLD_BRIGHT = (255, 174, 43)    # #FFAE2B — active slot border
AMBER = (255, 176, 32)
AMBER_DIM = (128, 88, 20)
LASER_RED = (255, 54, 54)       # #FF3636 — laser sight + gate grid
CRIMSON = (240, 58, 58)
TOXIC_GREEN = (108, 255, 59)    # #6CFF3B — spider-drone optic
VIOLET = (168, 85, 255)         # #A855FF — heavy-bot plating
ORANGE = (255, 138, 61)         # #FF8A3D — cones / beacons
TEAL = (95, 184, 176)           # #5FB8B0 — truck / crates
TEAL_DARK = (46, 96, 92)
ICE_WHITE = (234, 246, 255)

MARKING_WORN = (96, 103, 110)   # faded lane paint
MARKING_YELLOW = (198, 152, 54)  # worn crosswalk yellow
STENCIL = (60, 68, 77)          # faded sector stencil paint

SHADOW = (8, 10, 14)
OUTLINE = (10, 12, 16)          # bold dark outlines (figure-ground)

# Enemy chassis tones (bodies stay dark so optics/neon pop)
CHASSIS_DARK = (30, 34, 40)
CHASSIS_STEEL = (44, 50, 57)
CHASSIS_VIOLET_DARK = (34, 26, 48)
CHASSIS_AMBER_DARK = (44, 36, 26)


# --- Color math -----------------------------------------------------------

def mix(a, b, k):
    """Linear blend of two RGB tuples, k in 0..1."""
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def scale(color, k):
    return tuple(max(0, min(255, int(c * k))) for c in color)


def dim(color, k):
    """Dim toward the dark floor so 'glow' reads on dark asphalt."""
    return mix(SHADOW, color, k)


def lighten(color, k):
    return mix(color, (255, 255, 255), k)


# --- Fonts ----------------------------------------------------------------

_FONT_CACHE: dict = {}
_RESOLVED: dict = {}

# Ordered candidates per role; first match_font() hit wins. match_font
# normalizes away spaces, so both spellings resolve.
INDUSTRIAL = ("bahnschrift", "impact", "arial black", "arial")
DIGITAL = ("consolas", "bahnschrift", "courier new")
CJK = ("yu gothic", "meiryo", "ms gothic", "malgun gothic",
       "segoe ui", "arial")
_ROLES = {"industrial": INDUSTRIAL, "digital": DIGITAL, "cjk": CJK}


def _resolve(role):
    """Font path for a role, or None to fall back to the default face."""
    path = _RESOLVED.get(role)
    if role in _RESOLVED:
        return path
    path = None
    for cand in _ROLES[role]:
        p = pygame.font.match_font(cand)
        if p:
            path = p
            break
    _RESOLVED[role] = path
    return path


def font(role, size):
    """Cached font for a role ('industrial' | 'digital' | 'cjk')."""
    key = (role, size)
    f = _FONT_CACHE.get(key)
    if f is None:
        path = _resolve(role)
        f = pygame.font.Font(path, size) if path else pygame.font.Font(None, size)
        _FONT_CACHE[key] = f
    return f


def reset_cache():
    """Drop font caches; they go stale across a pygame.quit()/init() cycle."""
    _FONT_CACHE.clear()
    _RESOLVED.clear()


# --- Text -----------------------------------------------------------------

_TEXT_CACHE: dict = {}


def neon_text(role, size, text, color, glow=None, glow_steps=3,
              glow_step=2):
    """Text surface with a soft neon halo (cached by arguments).

    The halo is the dim glow color blitted at small offsets behind the
    crisp core — cheap, deterministic, and it reads on the dark floor.
    """
    key = (role, size, text, color, glow, glow_steps, glow_step)
    surf = _TEXT_CACHE.get(key)
    if surf is not None:
        return surf
    base = font(role, size).render(text, True, color)
    if glow is None or glow_steps <= 0:
        _TEXT_CACHE[key] = base
        return base
    pad = glow_step * glow_steps + 2
    out = pygame.Surface((base.get_width() + 2 * pad,
                          base.get_height() + 2 * pad), pygame.SRCALPHA)
    halo = pygame.font.Font(None, size).render(text, True, dim(glow, 0.5)) \
        if glow is None else font(role, size).render(text, True, dim(glow, 0.45))
    for r in range(glow_steps, 0, -1):
        a = int(90 * (1.0 - (r - 1) / glow_steps)) + 20
        halo.set_alpha(a)
        for dx, dy in ((r * glow_step, 0), (-r * glow_step, 0),
                       (0, r * glow_step), (0, -r * glow_step)):
            out.blit(halo, (pad + dx, pad + dy))
        halo.set_alpha(255)
    out.blit(base, (pad, pad))
    _TEXT_CACHE[key] = out
    return out


def reset_text_cache():
    _TEXT_CACHE.clear()


# --- Panels / steel ---------------------------------------------------------

def bevel(surf, rect, fill, edge=None, width=1):
    """Filled rect with a light top-left and dark bottom-right bevel."""
    x, y, w, h = rect
    pygame.draw.rect(surf, fill, rect)
    light = edge if edge is not None else lighten(fill, 0.28)
    dark = mix(fill, (0, 0, 0), 0.4)
    pygame.draw.line(surf, light, (x, y), (x + w - 1, y), width)
    pygame.draw.line(surf, light, (x, y), (x, y + h - 1), width)
    pygame.draw.line(surf, dark, (x, y + h - 1), (x + w - 1, y + h - 1), width)
    pygame.draw.line(surf, dark, (x + w - 1, y), (x + w - 1, y + h - 1), width)


def rivets(surf, rect, color=None, inset=4, step=26):
    """Rivet dots around a rect's border (HUD steel, door frames)."""
    x, y, w, h = rect
    c = color if color is not None else lighten(STEEL, 0.45)
    dark = mix(c, (0, 0, 0), 0.5)
    pts = []
    px = x + inset
    while px <= x + w - inset:
        pts.append((px, y + inset))
        pts.append((px, y + h - inset))
        px += step
    py = y + inset + step
    while py <= y + h - inset - step:
        pts.append((x + inset, py))
        pts.append((x + w - inset, py))
        py += step
    for p in pts:
        pygame.draw.circle(surf, c, p, 1)
        pygame.draw.circle(surf, dark, (p[0], p[1]), 1, 1)


def glow(surf, pos, radius, color, rings=3, step=3, width=1):
    """Pseudo-additive glow: concentric dimmed rings around a core point."""
    for r in range(rings, 0, -1):
        rr = radius + r * step
        pygame.draw.circle(surf, dim(color, 0.30 / r + 0.08), pos, rr, width)


# --- Floor-tile primitives (kit helpers shared with systems/scene.py) ------

def dashed_line(surf, p1, p2, dash, gap, color, width=2):
    """Worn dashed paint between two points."""
    import math
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 1:
        return
    ux, uy = dx / length, dy / length
    t = 0.0
    while t < length:
        a = (p1[0] + ux * t, p1[1] + uy * t)
        b_end = min(t + dash, length)
        b = (p1[0] + ux * b_end, p1[1] + uy * b_end)
        pygame.draw.line(surf, color, a, b, width)
        t += dash + gap


def arrow(surf, center, angle, size, color, width=3):
    """Painted directional arrow (shaft + head) on the asphalt."""
    import math
    cx, cy = center
    dx, dy = math.cos(angle), math.sin(angle)
    tail = (cx - dx * size, cy - dy * size)
    head = (cx + dx * size * 0.4, cy + dy * size * 0.4)
    pygame.draw.line(surf, color, tail, head, width)
    px, py = -dy, dx
    tip = (cx + dx * size, cy + dy * size)
    pygame.draw.polygon(surf, color, [
        tip,
        (head[0] + px * size * 0.45, head[1] + py * size * 0.45),
        (head[0] - px * size * 0.45, head[1] - py * size * 0.45),
    ])