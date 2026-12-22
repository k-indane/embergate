"""Procedural environmental props: seed-driven edge clutter for any room.

The kit is the arena's set dressing — crates, barrels, boxes, pallets,
drums and the like — placed by `generate_props()` from a `RoomSpec` and a
private RNG. Edge placement is biased to the perimeter ring and the
corners of the walkable rect (operator rule: edge detail, never clutter
in the fight space). `generate_road_scenes()` adds a second, sparser
layer of object vignettes ON the road — wrecked cars, tyre piles,
roadwork — because the operator wanted the road itself to read as
lived-in; those keep a clear radius at the dodge hub and space scenes
apart so the fight space stays readable.

Procedural readiness:
  * `generate_props(spec, rng)` reads ONLY the RoomSpec (play rect, wall,
    door, pillars, seed). Nothing here references the frozen arena, so a
    future room generator can emit a different spec and get a different
    edge layout from the same code.
  * Every prop is a `PropSpec` (kind, position, size class, variant,
    flip) — pure data. A generated room can re-place, re-size, or promote
    any prop to a real obstacle using the documented `footprint`.
  * Determinism: placement consumes only the rng it is handed; art detail
    consumes a caller-supplied rng. The game RNG is never touched, so
    simulation determinism and frame reproducibility are unaffected.

Collision: in the frozen demo room every prop is DECORATIVE (the arena's
only heavy cover is the four config pillars). Each kind documents a
footprint so a generated room can wire props into `Arena` as obstacles
without re-authoring the art.

Art contract: props are drawn top-down with a soft ground shadow and a
dark chassis + bright accent read (they sit on dark asphalt and must pop
without becoming flat colour blobs). Sizes are small on screen; silhouettes
stay clean and details are few and high-contrast.
"""

import math
import random
from dataclasses import dataclass

import pygame

from .. import theme

# --- Size classes -----------------------------------------------------------
# `rad` is the prop's half-dimension in px; art scales off it. Sized so even
# the small class reads as a deliberate object at game scale, not debris.
SIZE_PX = {"s": 8.5, "m": 12.0, "l": 16.5}
SIZE_WEIGHTS = {"s": 0.34, "m": 0.42, "l": 0.24}

# --- Palette (Night City street detritus) -----------------------------------
WOOD = [(122, 90, 56), (104, 76, 46), (140, 106, 66)]
CARDBOARD = [(150, 116, 74), (132, 100, 62), (118, 92, 60)]
STEEL_BODY = [(72, 80, 88), (58, 64, 72), (84, 90, 96)]
BARREL_COLS = [(150, 62, 48), (66, 116, 148), (95, 168, 160),
               (120, 132, 62), (118, 118, 126), (168, 110, 44)]
JERRY_COLS = [(150, 62, 48), (66, 116, 148), (110, 122, 60)]
HAZARD_COLS = [theme.GOLD_BRIGHT, theme.ORANGE, theme.NEON_CYAN]
TIRE_DARK = (28, 30, 34)
TIRE_RIB = (44, 47, 52)
WRECK_COLS = [(96, 74, 58), (78, 86, 92), (66, 80, 90),
              (88, 70, 52), (72, 78, 68)]
CONCRETE = (116, 114, 108)


@dataclass(frozen=True)
class PropSpec:
    """One placed environmental prop. Pure data — see module docstring."""

    kind: str
    x: float
    y: float
    size: str          # "s" | "m" | "l"
    variant: int       # selects palette / geometry variation
    flip: bool = False  # mirror asymmetric details


# --- Art helpers -------------------------------------------------------------

def _shadow(surf, cx, cy, w, h):
    """Soft ground shadow under a prop (offset down-right)."""
    rect = pygame.Rect(int(cx - w / 2) + 2, int(cy - h / 2) + 3,
                       int(w), int(h))
    pygame.draw.ellipse(surf, theme.SHADOW, rect)


def _plank_lines(surf, rect, n, color):
    for i in range(1, n):
        py = rect.y + i * rect.h // n
        pygame.draw.line(surf, color, (rect.x + 1, py), (rect.right - 2, py), 1)


def _corner_brackets(surf, rect, color, length):
    b = max(2, int(length))
    for (px, py, dx, dy) in (
            (rect.x, rect.y, 1, 1), (rect.right - 1, rect.y, -1, 1),
            (rect.x, rect.bottom - 1, 1, -1),
            (rect.right - 1, rect.bottom - 1, -1, -1)):
        pygame.draw.line(surf, color, (px, py), (px + dx * b, py), 2)
        pygame.draw.line(surf, color, (px, py), (px, py + dy * b), 2)


# --- Prop art (one function per kind) ---------------------------------------
# Signature: draw(surf, cx, cy, rad, variant, flip, rng). cx/cy is the prop
# centre, rad the half-dimension from SIZE_PX. Detail jitter draws from rng.

def _crate_wood(surf, cx, cy, rad, v, flip, rng):
    w = int(rad * 1.8)
    h = int(rad * 1.6)
    _shadow(surf, cx, cy, w, h)
    rect = pygame.Rect(int(cx - w / 2), int(cy - h / 2), w, h)
    wood = WOOD[v % len(WOOD)]
    dark = theme.mix(wood, (0, 0, 0), 0.42)
    pygame.draw.rect(surf, wood, rect)
    pygame.draw.rect(surf, theme.OUTLINE, rect, 1)
    _plank_lines(surf, rect, 3 if not flip else 3, dark)
    if flip:  # vertical planks instead of horizontal
        for i in range(1, 3):
            px = rect.x + i * w // 3
            pygame.draw.line(surf, dark, (px, rect.y + 1), (px, rect.bottom - 2), 1)
    _corner_brackets(surf, rect, dark, rad * 0.34)
    pygame.draw.line(surf, theme.lighten(wood, 0.2),
                     (rect.x + 1, rect.y), (rect.right - 2, rect.y), 1)
    if v % 2 == 0:  # diagonal brace
        pygame.draw.line(surf, dark, (rect.x + 2, rect.y + 2),
                         (rect.right - 3, rect.bottom - 3), 1)


def _crate_metal(surf, cx, cy, rad, v, flip, rng):
    w = int(rad * 1.7)
    h = int(rad * 1.5)
    _shadow(surf, cx, cy, w, h)
    rect = pygame.Rect(int(cx - w / 2), int(cy - h / 2), w, h)
    body = STEEL_BODY[v % len(STEEL_BODY)]
    theme.bevel(surf, rect, body)
    pygame.draw.rect(surf, theme.OUTLINE, rect, 1)
    # hazard stripe band across the middle
    hz = HAZARD_COLS[v % len(HAZARD_COLS)]
    band = pygame.Rect(rect.x + 1, rect.y + h // 2 - 2, w - 2, 4)
    pygame.draw.rect(surf, theme.dim(hz, 0.75), band)
    for i in range(0, w - 2, 5):
        pygame.draw.line(surf, theme.OUTLINE,
                         (band.x + i, band.y), (band.x + i + 2, band.bottom), 1)
    # rivets
    for rx, ry in ((rect.x + 2, rect.y + 2), (rect.right - 3, rect.y + 2),
                   (rect.x + 2, rect.bottom - 3), (rect.right - 3, rect.bottom - 3)):
        pygame.draw.circle(surf, theme.lighten(body, 0.4), (rx, ry), 1)
    pygame.draw.line(surf, theme.lighten(body, 0.25),
                     (rect.x + 1, rect.y), (rect.right - 2, rect.y), 1)


def _barrel(surf, cx, cy, rad, v, flip, rng):
    r = int(rad * 0.95)
    _shadow(surf, cx, cy, r * 2, r * 1.7)
    col = BARREL_COLS[v % len(BARREL_COLS)]
    dark = theme.mix(col, (0, 0, 0), 0.4)
    # body (slightly squashed circle reads as a drum from above)
    pygame.draw.ellipse(surf, theme.OUTLINE,
                        (int(cx - r) - 1, int(cy - r * 0.85) - 1,
                         r * 2 + 2, int(r * 1.7) + 2))
    pygame.draw.ellipse(surf, col,
                        (int(cx - r), int(cy - r * 0.85), r * 2, int(r * 1.7)))
    # rolling hoops
    pygame.draw.ellipse(surf, dark,
                        (int(cx - r), int(cy - r * 0.35), r * 2, int(r * 0.7)), 1)
    pygame.draw.ellipse(surf, dark,
                        (int(cx - r * 0.98), int(cy - r * 0.62),
                         int(r * 1.96), int(r * 1.24)), 1)
    # top cap + highlight
    pygame.draw.circle(surf, theme.mix(col, (0, 0, 0), 0.25),
                       (int(cx), int(cy)), max(2, int(r * 0.4)))
    pygame.draw.circle(surf, theme.lighten(col, 0.35),
                       (int(cx - r * 0.35), int(cy - r * 0.4)),
                       max(1, int(r * 0.22)))


def _box(surf, cx, cy, rad, v, flip, rng):
    w = int(rad * 1.5)
    h = int(rad * 1.3)
    _shadow(surf, cx, cy, w, h)
    rect = pygame.Rect(int(cx - w / 2), int(cy - h / 2), w, h)
    col = CARDBOARD[v % len(CARDBOARD)]
    dark = theme.mix(col, (0, 0, 0), 0.4)
    pygame.draw.rect(surf, col, rect)
    pygame.draw.rect(surf, theme.OUTLINE, rect, 1)
    # tape strip
    tape = theme.lighten(col, 0.3)
    if flip:
        pygame.draw.rect(surf, tape, (rect.x + w // 2 - 1, rect.y, 3, h))
    else:
        pygame.draw.rect(surf, tape, (rect.x, rect.y + h // 2 - 1, w, 3))
    pygame.draw.line(surf, dark, (rect.x + 1, rect.y + 1),
                     (rect.right - 2, rect.y + 1), 1)


def _pallet(surf, cx, cy, rad, v, flip, rng):
    w = int(rad * 2.0)
    h = int(rad * 1.4)
    rect = pygame.Rect(int(cx - w / 2), int(cy - h / 2), w, h)
    wood = WOOD[(v + 1) % len(WOOD)]
    dark = theme.mix(wood, (0, 0, 0), 0.45)
    pygame.draw.ellipse(surf, theme.SHADOW,
                        (rect.x + 2, rect.y + 2, w, h))
    pygame.draw.rect(surf, wood, rect)
    pygame.draw.rect(surf, theme.OUTLINE, rect, 1)
    # slats
    n = 4
    for i in range(n):
        sx = rect.x + 2 + i * (w - 4) // n
        pygame.draw.rect(surf, dark, (sx, rect.y + 2, (w - 4) // n - 2, h - 4))
    # stringer ends
    pygame.draw.line(surf, theme.lighten(wood, 0.15),
                     (rect.x, rect.y), (rect.right, rect.y), 1)


def _drum_tip(surf, cx, cy, rad, v, flip, rng):
    """A knocked-over drum lying on its side (low profile)."""
    r = int(rad * 0.85)
    w = int(r * 2.4)
    h = int(r * 1.5)
    _shadow(surf, cx, cy, w, h)
    col = BARREL_COLS[(v + 2) % len(BARREL_COLS)]
    dark = theme.mix(col, (0, 0, 0), 0.4)
    rect = pygame.Rect(int(cx - w / 2), int(cy - h / 2), w, h)
    pygame.draw.rect(surf, col, rect)
    pygame.draw.rect(surf, theme.OUTLINE, rect, 1)
    # hoops across the barrel
    for i in range(1, 3):
        px = rect.x + i * w // 3
        pygame.draw.line(surf, dark, (px, rect.y + 1), (px, rect.bottom - 2), 2)
    # visible end cap
    capx = rect.x + 1 if not flip else rect.right - 1
    pygame.draw.circle(surf, theme.mix(col, (0, 0, 0), 0.3),
                       (capx, int(cy)), max(2, int(r * 0.5)))
    pygame.draw.line(surf, theme.lighten(col, 0.3),
                     (rect.x + 1, rect.y), (rect.right - 2, rect.y), 1)


def _jerrycan(surf, cx, cy, rad, v, flip, rng):
    w = int(rad * 1.3)
    h = int(rad * 1.6)
    _shadow(surf, cx, cy, w, h)
    rect = pygame.Rect(int(cx - w / 2), int(cy - h / 2), w, h)
    col = JERRY_COLS[v % len(JERRY_COLS)]
    dark = theme.mix(col, (0, 0,0), 0.42)
    pygame.draw.rect(surf, col, rect)
    pygame.draw.rect(surf, theme.OUTLINE, rect, 1)
    # X emboss on the face
    pygame.draw.line(surf, dark, (rect.x + 2, rect.y + 3),
                     (rect.right - 3, rect.bottom - 3), 1)
    pygame.draw.line(surf, dark, (rect.right - 3, rect.y + 3),
                     (rect.x + 2, rect.bottom - 3), 1)
    # cap + handle on one side
    hx = rect.right - 2 if not flip else rect.x + 2
    pygame.draw.rect(surf, theme.mix(col, (0, 0, 0), 0.2),
                     (hx - 1, rect.y - 2, 3, 3))
    pygame.draw.line(surf, theme.lighten(col, 0.3),
                     (rect.x + 1, rect.y), (rect.right - 2, rect.y), 1)


def _tires(surf, cx, cy, rad, v, flip, rng):
    n = 2 + (v % 2)  # 2 or 3 stacked
    r = int(rad * 0.9)
    _shadow(surf, cx, cy, r * 2.2, r * 1.6)
    for i in range(n):
        oy = int(cy) - i * 2
        ox = int(cx) + (i % 2) * 2 - 1
        pygame.draw.circle(surf, theme.OUTLINE, (ox, oy), r + 2)
        pygame.draw.circle(surf, theme.mix(TIRE_RIB, (122, 128, 136), 0.45),
                           (ox, oy), r + 1, 1)   # rim highlight pops off asphalt
        pygame.draw.circle(surf, TIRE_DARK, (ox, oy), r)
        pygame.draw.circle(surf, theme.lighten(TIRE_RIB, 0.4), (ox, oy), r, 2)
        pygame.draw.circle(surf, (18, 19, 22), (ox, oy), max(1, int(r * 0.45)))
        pygame.draw.circle(surf, theme.lighten(TIRE_RIB, 0.6),
                           (ox, oy), max(1, int(r * 0.22)))
    pygame.draw.circle(surf, theme.lighten(TIRE_RIB, 0.2),
                       (int(cx) - r // 3, int(cy) - r // 3), 1)


def _coolant(surf, cx, cy, rad, v, flip, rng):
    """Glowing coolant drum (matches the scene's coolant_barrel flavour)."""
    r = int(rad * 0.9)
    _shadow(surf, cx, cy, r * 2, r * 1.7)
    pygame.draw.circle(surf, theme.OUTLINE, (int(cx), int(cy)), r + 1)
    pygame.draw.circle(surf, (150, 44, 38), (int(cx), int(cy)), r)
    pygame.draw.circle(surf, (214, 214, 220), (int(cx), int(cy)), r, 1)
    pygame.draw.line(surf, (214, 214, 220), (int(cx) - r + 2, int(cy)),
                     (int(cx) + r - 2, int(cy)), 2)
    pygame.draw.circle(surf, theme.TOXIC_GREEN,
                       (int(cx) + 2, int(cy) - 2), 1)
    theme.glow(surf, (int(cx), int(cy)), r, theme.TOXIC_GREEN, rings=1, step=2)


def _cone(surf, cx, cy, rad, v, flip, rng):
    r = int(rad * 0.8)
    _shadow(surf, cx, cy, r * 2, r * 1.4)
    pygame.draw.circle(surf, theme.OUTLINE, (int(cx), int(cy)), r)
    pygame.draw.circle(surf, theme.ORANGE, (int(cx), int(cy)), r - 1)
    pygame.draw.circle(surf, (232, 232, 238), (int(cx), int(cy)),
                       max(1, int(r * 0.5)), 1)


def _wreck_car(surf, cx, cy, rad, v, flip, rng):
    """Abandoned car wreck, top-down and horizontal. Always placed at the
    'l' size so it reads as a car, not debris. flip mirrors the details
    (popped hood, rust placement)."""
    L = int(rad * 4.0)   # length along x
    W = int(rad * 2.0)   # width along y
    _shadow(surf, cx, cy, L * 1.04, W * 1.2)
    x0, y0 = int(cx - L / 2), int(cy - W / 2)
    body = WRECK_COLS[v % len(WRECK_COLS)]
    dark = theme.mix(body, (0, 0, 0), 0.45)
    lighter = theme.lighten(body, 0.20)
    # body silhouette: rounded rect with cut corners
    cut = max(4, W // 4)
    pts = [(x0 + cut, y0), (x0 + L - cut, y0), (x0 + L, y0 + cut),
           (x0 + L, y0 + W - cut), (x0 + L - cut, y0 + W), (x0 + cut, y0 + W),
           (x0, y0 + W - cut), (x0, y0 + cut)]
    pygame.draw.polygon(surf, body, pts)
    pygame.draw.polygon(surf, theme.OUTLINE, pts, 1)
    # greenhouse: dark glass at front (windshield) and rear (back window)
    # with a body-coloured roof strip between — reads as a car from above
    gx0 = x0 + int(L * 0.30)
    gx1 = x0 + int(L * 0.74)
    gy0 = y0 + int(W * 0.16)
    gy1 = y0 + W - int(W * 0.16)
    glass = theme.mix(body, (0, 0, 0), 0.58)
    roof = theme.mix(body, (0, 0, 0), 0.12)
    ws_w = int(L * 0.11)   # windshield width
    rw_w = int(L * 0.09)   # rear-window width
    pygame.draw.rect(surf, glass, (gx0, gy0, ws_w, gy1 - gy0))
    pygame.draw.rect(surf, roof, (gx0 + ws_w, gy0,
                                  (gx1 - rw_w) - (gx0 + ws_w), gy1 - gy0))
    pygame.draw.rect(surf, glass, (gx1 - rw_w, gy0, rw_w, gy1 - gy0))
    pygame.draw.rect(surf, theme.OUTLINE, (gx0, gy0, gx1 - gx0, gy1 - gy0), 1)
    # shattered-glass cracks on the windshield
    for _ in range(rng.randint(2, 4)):
        wx = rng.uniform(gx0 + 2, gx0 + ws_w - 2)
        wy = rng.uniform(gy0 + 3, gy1 - 4)
        pygame.draw.line(surf, theme.mix(glass, (150, 160, 170), 0.4),
                         (wx, wy), (wx + rng.uniform(-3, 3),
                                    wy + rng.uniform(-3, 3)), 1)
    # wheels at the four corners; some flat or missing
    wr = wh = max(4, W // 4)
    for (wx, wy) in ((x0 + int(L * 0.14), y0 - 1),
                     (x0 + int(L * 0.14), y0 + W - wh + 1),
                     (x0 + int(L * 0.70), y0 - 1),
                     (x0 + int(L * 0.70), y0 + W - wh + 1)):
        if rng.random() < 0.22:
            pygame.draw.ellipse(surf, (12, 13, 16), (wx, wy, wr, wh))
        else:
            pygame.draw.rect(surf, (22, 23, 26), (wx, wy, wr, wh))
            pygame.draw.rect(surf, theme.OUTLINE, (wx, wy, wr, wh), 1)
            pygame.draw.line(surf, TIRE_RIB, (wx + 1, wy + wh // 2),
                             (wx + wr - 1, wy + wh // 2), 1)
    # rust patches + dents
    for _ in range(rng.randint(2, 4)):
        rx = rng.uniform(x0 + 4, x0 + L - 12)
        ry = rng.uniform(y0 + 3, y0 + W - 9)
        pygame.draw.ellipse(surf, theme.mix(body, theme.RUST, 0.6),
                            (rx, ry, rng.uniform(5, 12), rng.uniform(4, 8)))
    for _ in range(rng.randint(1, 2)):  # crumpled panels (not clean holes)
        dx = rng.uniform(x0 + 6, x0 + L - 14)
        dy = rng.uniform(y0 + 4, y0 + W - 8)
        pygame.draw.ellipse(surf, dark, (dx, dy, rng.uniform(5, 10),
                                         rng.uniform(2, 4)))
    # hood (front = left): seam + optional popped-open panel
    pygame.draw.line(surf, dark, (x0 + int(L * 0.30), y0 + 3),
                     (x0 + int(L * 0.30), y0 + W - 3), 1)
    if flip:
        pygame.draw.polygon(surf, lighter,
                            [(x0 + 1, y0 + 2),
                             (x0 - int(L * 0.16), y0 + W // 2),
                             (x0 + 1, y0 + W - 2)])


def _car_part(surf, cx, cy, rad, v, flip, rng):
    """A loose car part scattered from a wreck: door panel, bent panel,
    or hubcap. Small; reads as debris-with-meaning, not litter."""
    r = int(rad * 0.9)
    _shadow(surf, cx, cy, r * 2, r * 1.5)
    steel = STEEL_BODY[v % len(STEEL_BODY)]
    dark = theme.mix(steel, (0, 0, 0), 0.42)
    kind = v % 3
    if kind == 0:  # door panel with a dark window cutout
        w, h = int(r * 1.8), int(r * 1.3)
        rect = pygame.Rect(int(cx - w / 2), int(cy - h / 2), w, h)
        pygame.draw.rect(surf, steel, rect)
        pygame.draw.rect(surf, theme.OUTLINE, rect, 1)
        pygame.draw.rect(surf, (16, 20, 26),
                         (rect.x + 2, rect.y + 2, w - 4, h // 2 - 2))
        pygame.draw.line(surf, dark, (rect.x + 1, rect.bottom - 3),
                         (rect.right - 2, rect.bottom - 3), 1)
    elif kind == 1:  # bent panel / hood scrap
        pts = [(cx - r, cy + r // 2), (cx - r // 2, cy - int(r / 1.5)),
               (cx + r, cy - r // 3), (cx + int(r / 1.5), cy + r)]
        pygame.draw.polygon(surf, steel, pts)
        pygame.draw.polygon(surf, theme.OUTLINE, pts, 1)
        pygame.draw.line(surf, dark, pts[0], pts[2], 1)
    else:  # hubcap
        pygame.draw.circle(surf, theme.OUTLINE, (int(cx), int(cy)), r + 1)
        pygame.draw.circle(surf, theme.lighten(steel, 0.2),
                           (int(cx), int(cy)), r)
        pygame.draw.circle(surf, dark, (int(cx), int(cy)), r, 2)
        pygame.draw.circle(surf, theme.lighten(steel, 0.4),
                           (int(cx), int(cy)), max(1, r // 3))
    if rng.random() < 0.6:  # rust fleck
        pygame.draw.circle(surf, theme.mix(steel, theme.RUST, 0.5),
                           (int(cx + rng.uniform(-r, r)),
                            int(cy + rng.uniform(-r, r))), 1)


def _barrier(surf, cx, cy, rad, v, flip, rng):
    """Concrete road barrier (jersey profile) with a hazard stripe band."""
    w = int(rad * 2.4)
    h = int(rad * 1.2)
    _shadow(surf, cx, cy, w * 1.05, h * 1.5)
    rect = pygame.Rect(int(cx - w / 2), int(cy - h / 2), w, h)
    inset = max(2, w // 8)
    pts = [(rect.x, rect.bottom), (rect.x + inset, rect.y),
           (rect.right - inset, rect.y), (rect.right, rect.bottom)]
    pygame.draw.polygon(surf, CONCRETE, pts)
    pygame.draw.polygon(surf, theme.OUTLINE, pts, 1)
    band = pygame.Rect(rect.x + 2, rect.y + h // 2 - 2, w - 4, 5)
    hz = HAZARD_COLS[v % len(HAZARD_COLS)]
    pygame.draw.rect(surf, theme.dim(hz, 0.7), band)
    for i in range(0, w - 4, 6):
        pygame.draw.line(surf, theme.OUTLINE,
                         (band.x + i, band.y), (band.x + i + 3, band.bottom), 1)
    pygame.draw.line(surf, theme.lighten(CONCRETE, 0.2),
                     (rect.x + inset, rect.y + 1),
                     (rect.right - inset, rect.y + 1), 1)


# --- Registry ----------------------------------------------------------------
# kind -> (draw_fn, weight, footprint (w_mult, h_mult) relative to rad).
# Footprint is the collision box a generated room would use, scaled by the
# prop's size class. Decorative in the frozen demo room.
_PROP_KINDS = {
    "crate_wood": (_crate_wood, 3.0, (0.95, 0.85)),
    "crate_metal": (_crate_metal, 2.0, (0.9, 0.8)),
    "barrel": (_barrel, 3.0, (0.95, 0.85)),
    "box": (_box, 2.0, (0.8, 0.7)),
    "pallet": (_pallet, 1.4, (1.0, 0.7)),
    "drum_tip": (_drum_tip, 1.0, (1.0, 0.65)),
    "jerrycan": (_jerrycan, 1.0, (0.7, 0.85)),
    "tires": (_tires, 1.0, (0.9, 0.8)),
    "coolant": (_coolant, 0.7, (0.9, 0.8)),
    "cone": (_cone, 1.0, (0.8, 0.7)),
    # road-scene kinds: weight 0 keeps them out of the edge generator;
    # generate_road_scenes() places them explicitly on the road.
    "wreck_car": (_wreck_car, 0.0, (2.0, 1.0)),
    "car_part": (_car_part, 0.0, (0.9, 0.7)),
    "barrier": (_barrier, 0.0, (1.3, 0.65)),
}


def footprint_of(kind, size):
    """Collision box (w, h) in px for a kind at a size class. For generated
    rooms that promote props to real obstacles; the frozen room ignores it."""
    _, _, (wm, hm) = _PROP_KINDS[kind]
    rad = SIZE_PX[size]
    return (rad * 2 * wm, rad * 2 * hm)


# --- keep-outs (any-side doors, circle+rect obstacles) ----------------------

def _door_zones(spec, pad=44.0, depth=120.0):
    """Approach keep-out rects (x0, y0, x1, y1) in front of every door."""
    l, t, r, b = (float(v) for v in spec.play)
    zones = []
    for d in spec.doors:
        g0, g1 = float(d.gap0) - pad, float(d.gap1) + pad
        if d.side == "right":
            zones.append((r - depth, g0, r + 1.0, g1))
        elif d.side == "left":
            zones.append((l - 1.0, g0, l + depth, g1))
        elif d.side == "top":
            zones.append((g0, t - 1.0, g1, t + depth))
        else:
            zones.append((g0, b - depth, g1, b + 1.0))
    return zones


def _obstacle_keepout(spec, margin):
    """Bounding circles covering every obstacle footprint plus a margin."""
    out = [(cx, cy, cr + margin) for cx, cy, cr in spec.obstacle_circles]
    for x0, y0, x1, y1 in spec.obstacle_rects:
        cx = (float(x0) + float(x1)) / 2.0
        cy = (float(y0) + float(y1)) / 2.0
        rad = math.hypot(float(x1) - float(x0),
                         float(y1) - float(y0)) / 2.0 + margin
        out.append((cx, cy, rad))
    return out


def _in_keepout(x, y, zones, keep):
    for zx0, zy0, zx1, zy1 in zones:
        if zx0 <= x <= zx1 and zy0 <= y <= zy1:
            return True
    return any(math.hypot(x - cx, y - cy) < cr for cx, cy, cr in keep)


# --- Placement ----------------------------------------------------------------

def generate_props(spec, rng, spacing=110.0, skip_p=0.10, ring_depth=20.0):
    """Emit edge/corner prop placements from a RoomSpec.

    Reads only spec.play / spec.doors / spec.obstacle_* — arena-agnostic.
    Props line the inner perimeter ring in small deliberate piles and
    cluster at the corners; every door approach and obstacle footprint
    keeps a working margin. Returns a list of PropSpec in draw order.
    """
    l, t, r, b = (float(v) for v in spec.play)
    zones = _door_zones(spec)
    keep = _obstacle_keepout(spec, 30.0)
    kinds = [k for k in _PROP_KINDS if _PROP_KINDS[k][1] > 0]
    weights = [_PROP_KINDS[k][1] for k in kinds]
    sizes = list(SIZE_PX)
    size_w = [SIZE_WEIGHTS[s] for s in sizes]
    props = []

    def make(x, y):
        kind = rng.choices(kinds, weights=weights, k=1)[0]
        size = rng.choices(sizes, weights=size_w, k=1)[0]
        return PropSpec(kind, x, y, size, rng.randrange(1 << 30),
                        rng.random() < 0.5)

    def blocked(x, y):
        return _in_keepout(x, y, zones, keep)

    def place(x, y):
        if blocked(x, y):
            return False
        props.append(make(x, y))
        return True

    def walk(p0, p1, inward):
        # Stratified placement: fixed-interval slots with jitter give even
        # edge coverage (no random clumps or bald gaps); a low skip rate and
        # occasional tight pair keep it from reading mechanical.
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        length = math.hypot(dx, dy)
        n = max(1, int(length // spacing))
        seg = length / n
        ux, uy = dx / length, dy / length
        for i in range(n):
            if rng.random() < skip_p:
                continue
            d = (i + 0.5) * seg + rng.uniform(-seg * 0.28, seg * 0.28)
            depth = ring_depth + rng.uniform(-4, 8)
            ax = p0[0] + ux * d + inward[0] * depth
            ay = p0[1] + uy * d + inward[1] * depth
            if place(ax, ay) and rng.random() < 0.30:
                for _ in range(rng.randint(1, 2)):
                    oa = rng.uniform(-10, 10)
                    od = rng.uniform(-5, 7)
                    place(ax + ux * oa + inward[0] * od,
                          ay + uy * oa + inward[1] * od)

    # inner perimeter ring (inward normals point into the walkable rect)
    walk((l, t), (r, t), (0, 1))    # top edge, inward +y
    walk((l, b), (r, b), (0, -1))   # bottom edge, inward -y
    walk((l, t), (l, b), (1, 0))    # left edge, inward +x
    walk((r, t), (r, b), (-1, 0))   # right edge, inward -x

    # corner clusters: a tight L-shaped pile hugging each corner so the
    # corners read as deliberate stacks framing the arena
    for cx0, cy0, sx, sy in ((l, t, 1, 1), (r, t, -1, 1),
                             (l, b, 1, -1), (r, b, -1, -1)):
        for along, depth in ((18, 18), (38, 15), (15, 38)):
            if rng.random() < 0.8:
                a = along + rng.uniform(-4, 5)
                d = depth + rng.uniform(-4, 5)
                if rng.random() < 0.5:
                    place(cx0 + sx * a, cy0 + sy * d)
                else:
                    place(cx0 + sx * d, cy0 + sy * a)
    return props


def generate_road_scenes(spec, rng, scene_count=None):
    """Compose sparse object vignettes ON the road, centre included:
    crash sites, lone wrecks, tyre piles, and roadwork.

    Reads only the RoomSpec (play rect, door, pillars). Avoids pillar
    footprints and the door approach, keeps a small clear radius at the
    dodge hub, and spaces scenes apart so the fight space stays
    readable. Every prop is a PropSpec with a documented footprint, so a
    generated room can promote them to real obstacles. Returns PropSpecs
    in draw order.
    """
    if scene_count is None:
        scene_count = rng.randint(2, 4)
    l, t, r, b = (float(v) for v in spec.play)
    zones = _door_zones(spec)
    keep = _obstacle_keepout(spec, 46.0)
    cx, cy = (l + r) / 2.0, (t + b) / 2.0
    props = []
    anchors = []

    def blocked(x, y):
        return _in_keepout(x, y, zones, keep)

    def pick_anchor():
        for _ in range(70):
            ax = rng.uniform(l + 78, r - 78)
            ay = rng.uniform(t + 66, b - 66)
            if blocked(ax, ay):
                continue
            if math.hypot(ax - cx, ay - cy) < 55:  # keep the dodge hub clear
                continue
            if any(math.hypot(ax - bx, ay - by) < 175 for bx, by in anchors):
                continue
            return ax, ay
        return None

    def add(kind, size, x, y, force=False):
        if not force and blocked(x, y):
            return
        props.append(PropSpec(kind, x, y, size, rng.randrange(1 << 30),
                              rng.random() < 0.5))

    for _ in range(scene_count):
        spot = pick_anchor()
        if spot is None:
            continue
        ax, ay = spot
        anchors.append(spot)
        scene = rng.choices(["crash", "wreck", "tires", "roadwork"],
                            weights=[0.30, 0.20, 0.25, 0.25], k=1)[0]
        if scene == "crash":
            add("wreck_car", "l", ax, ay, force=True)
            for _ in range(rng.randint(2, 4)):  # scattered parts, clear of hull
                pa = rng.uniform(0, 2 * math.pi)
                pd = rng.uniform(38, 62)
                add("car_part", rng.choice(["s", "m"]),
                    ax + math.cos(pa) * pd, ay + math.sin(pa) * pd)
            if rng.random() < 0.6:  # a tyre, parked clear of the wreck
                ta = rng.uniform(0, 2 * math.pi)
                td = rng.uniform(48, 68)
                add("tires", "m", ax + math.cos(ta) * td,
                    ay + math.sin(ta) * td)
        elif scene == "wreck":
            add("wreck_car", "l", ax, ay, force=True)
            for _ in range(rng.randint(1, 2)):
                pa = rng.uniform(0, 2 * math.pi)
                pd = rng.uniform(36, 56)
                add("car_part", "s", ax + math.cos(pa) * pd,
                    ay + math.sin(pa) * pd)
        elif scene == "tires":
            for _ in range(rng.randint(2, 3)):  # a dumped pile
                add("tires", rng.choice(["m", "l"]),
                    ax + rng.uniform(-24, 24), ay + rng.uniform(-18, 18))
            if rng.random() < 0.5:
                add("cone", "m", ax + rng.uniform(-42, 42),
                    ay + rng.uniform(-32, 32))
        else:  # roadwork: a line of cones behind a barrier
            n = rng.randint(2, 3)
            ang = rng.uniform(-0.4, 0.4)
            for i in range(n):
                d = (i - (n - 1) / 2.0) * 30
                add("cone", "m", ax + math.cos(ang) * d,
                    ay + math.sin(ang) * d)
            add("barrier", rng.choice(["m", "l"]),
                ax + rng.uniform(-12, 12), ay + rng.uniform(26, 46))
    return props


def draw_props(surf, props, rng):
    """Draw every prop onto a baked surface. Detail jitter draws from rng."""
    for p in props:
        draw_fn = _PROP_KINDS[p.kind][0]
        draw_fn(surf, p.x, p.y, SIZE_PX[p.size], p.variant, p.flip, rng)