"""Modular Night City street kit (spec §2-§3, §6).

Composable floor tiles, perimeter wall segments, cover props, and the
exit-gate module. Everything static is baked ONCE onto an offscreen
surface at room load; the per-frame budget is one blit plus a few dozen
primitives (pulsing lights, the gate grid, swaying cables).

Decoration draws from a private random.Random(spec.seed) — never the
game RNG — so simulation determinism and frame reproducibility are
untouched by render detail.

Procedural readiness: bake() consumes a RoomSpec (play rect, wall
thickness, door, pillars, seed). A future room generator emits specs and
prop placements; nothing here is arena-specific except
spec_from_config(). The prop kit (vehicle, jersey barrier, kiosk, ...)
carries clean collision footprints documented per function so generated
rooms can place them with real obstacles; this frozen room keeps its
existing hitboxes and therefore only uses band-anchored furniture plus
the four config pillars as heavy cover.
"""

import math
import random

import pygame

from .. import config, theme
from .props import draw_props, generate_props, generate_road_scenes

# Band placement constants (window 1280x720, wall 40)
_DOOR_CLEAR = (296, 424)  # right-band keep-out around the exit gate


class RoomSpec:
    """One room's static geometry, ready for a procedural generator."""

    def __init__(self, width, height, play, wall, door, pillars, seed,
                 sector="SEC-04"):
        self.width = width
        self.height = height
        self.play = play          # (left, top, right, bottom) walkable
        self.wall = wall          # perimeter band thickness
        self.door = door          # ("right", y0, y1)
        self.pillars = pillars    # ((x, y, radius), ...)
        self.seed = seed
        self.sector = sector

    @property
    def play_rect(self):
        l, t, r, b = self.play
        return (int(l), int(t), int(r - l), int(b - t))


def spec_from_config(seed):
    return RoomSpec(
        width=config.WINDOW_WIDTH,
        height=config.WINDOW_HEIGHT,
        play=(config.PLAY_LEFT, config.PLAY_TOP,
              config.PLAY_RIGHT, config.PLAY_BOTTOM),
        wall=config.WALL_THICKNESS,
        door=("right", config.DOOR_Y0, config.DOOR_Y1),
        pillars=tuple((x, y, config.PILLAR_RADIUS) for x, y in config.PILLARS),
        seed=seed,
        sector="SEC-04",
    )


# --- Floor tile kit (spec §2) ----------------------------------------------

def asphalt_base(s, rect, rng):
    """Cracked wet asphalt: base tone, hand-painted patches, speckle."""
    x, y, w, h = rect
    pygame.draw.rect(s, theme.ASPHALT_MID, rect)
    tones = (theme.ASPHALT_DEEP, theme.ASPHALT, theme.ASPHALT_MID)
    for _ in range(34):
        px = rng.uniform(x, x + w)
        py = rng.uniform(y, y + h)
        rx = rng.uniform(30, 120)
        ry = rng.uniform(18, 70)
        col = theme.mix(rng.choice(tones), theme.ASPHALT_MID, 0.5)
        pygame.draw.ellipse(s, col, (px - rx, py - ry, rx * 2, ry * 2))
    for _ in range(520):  # grain speckle
        px = rng.uniform(x, x + w)
        py = rng.uniform(y, y + h)
        c = theme.mix(theme.ASPHALT_MID, (200, 210, 220),
                      rng.uniform(0.03, 0.09)) if rng.random() < 0.5 else \
            theme.mix(theme.ASPHALT_MID, (0, 0, 0), rng.uniform(0.1, 0.25))
        s.set_at((int(px), int(py)), c)
    for _ in range(9):  # hairline cracks
        cx, cy = rng.uniform(x + 30, x + w - 30), rng.uniform(y + 30, y + h - 30)
        ang = rng.uniform(0, 2 * math.pi)
        pts = [(cx, cy)]
        for _ in range(rng.randint(3, 6)):
            ang += rng.uniform(-0.9, 0.9)
            step = rng.uniform(22, 64)
            cx += math.cos(ang) * step
            cy += math.sin(ang) * step
            pts.append((cx, cy))
        pygame.draw.lines(s, theme.CRACK, False,
                          [(int(a), int(b)) for a, b in pts], 1)


def curb_ring(s, play, rng, door_y=None):
    """Rounded perimeter sidewalk curbs + recessed gutter line."""
    l, t, r, b = play
    cw = 8
    strips = [
        (l, t, r - l, cw),                      # top
        (l, b - cw, r - l, cw),                 # bottom
        (l, t, cw, b - t),                      # left
    ]
    # right curb skips the door approach
    if door_y is not None:
        y0, y1 = door_y
        strips.append((r - cw, t, cw, int(y0) - 9 - t))
        strips.append((r - cw, int(y1) + 9, cw, b - int(y1) - 9))
    else:
        strips.append((r - cw, t, cw, b - t))
    for rect in strips:
        pygame.draw.rect(s, theme.CURB, rect)
        pygame.draw.rect(s, theme.GUTTER,
                         (rect[0], rect[1], rect[2], rect[3]), 1)
    # slab joint ticks
    for jx in range(int(l) + 42, int(r) - 20, 42):
        pygame.draw.line(s, theme.GUTTER, (jx, t + 1), (jx, t + cw - 1), 1)
        pygame.draw.line(s, theme.GUTTER, (jx, b - cw + 1), (jx, b - 1), 1)
    for jy in range(int(t) + 42, int(b) - 20, 42):
        pygame.draw.line(s, theme.GUTTER, (l + 1, jy), (l + cw - 1, jy), 1)
        if door_y is None or not (door_y[0] - 9 <= jy <= door_y[1] + 9):
            pygame.draw.line(s, theme.GUTTER, (r - cw + 1, jy), (r - 1, jy), 1)
    # inner highlight + static shadow onto the asphalt (the right shadow
    # skips the door approach, matching the curb strips)
    pygame.draw.rect(s, theme.CURB_EDGE, (l + cw - 1, t + cw - 1,
                                          r - l - 2 * cw + 2, 1))
    pygame.draw.rect(s, (10, 12, 16), (l + cw, t + cw, r - l - 2 * cw, 2))
    pygame.draw.rect(s, (10, 12, 16), (l + cw, t + cw, 2, b - t - 2 * cw))
    if door_y is not None:
        dy0, dy1 = int(door_y[0]), int(door_y[1])
        pygame.draw.rect(s, (10, 12, 16), (r - cw - 2, t + cw, 2,
                                           dy0 - 9 - (t + cw)))
        pygame.draw.rect(s, (10, 12, 16), (r - cw - 2, dy1 + 9, 2,
                                           b - cw - (dy1 + 9)))
    else:
        pygame.draw.rect(s, (10, 12, 16), (r - cw - 2, t + cw, 2,
                                           b - t - 2 * cw))


def gutter_grates(s, play, rng):
    """Recessed drainage grates set into the gutter line."""
    l, t, r, b = play
    cw = 8

    def grate_h(px, py):
        rect = pygame.Rect(int(px), int(py), 20, 6)
        pygame.draw.rect(s, theme.GUTTER, rect)
        pygame.draw.rect(s, (34, 39, 45), rect, 1)
        for k in range(3):
            pygame.draw.line(s, (40, 46, 52),
                             (rect.x + 4 + k * 5, rect.y + 1),
                             (rect.x + 4 + k * 5, rect.bottom - 2), 1)

    def grate_v(px, py):
        rect = pygame.Rect(int(px), int(py), 6, 20)
        pygame.draw.rect(s, theme.GUTTER, rect)
        pygame.draw.rect(s, (34, 39, 45), rect, 1)
        for k in range(3):
            pygame.draw.line(s, (40, 46, 52),
                             (rect.x + 1, rect.y + 4 + k * 5),
                             (rect.right - 2, rect.y + 4 + k * 5), 1)

    pos = l + 60.0
    while pos < r - 80:
        pos += rng.uniform(170, 260)
        grate_h(pos, t + cw - 4)
        grate_h(pos, b - cw - 2)
    pos = t + 60.0
    while pos < b - 80:
        pos += rng.uniform(170, 260)
        grate_v(l + cw - 4, pos)
        if not (_DOOR_CLEAR[0] - 16 <= pos <= _DOOR_CLEAR[1] + 16):
            grate_v(r - cw - 2, pos)


def lane_markings(s, play, rng):
    """Faded dashed lane line, painted turn arrows, sector stencils."""
    l, t, r, b = play
    mid_y = (t + b) // 2
    x = l + 30
    while x < r - 60:
        if rng.random() > 0.14:  # worn: some dashes missing
            col = theme.MARKING_WORN if rng.random() > 0.3 else \
                theme.mix(theme.MARKING_WORN, theme.ASPHALT_MID, 0.55)
            pygame.draw.line(s, col, (x, mid_y), (x + 26, mid_y), 3)
        x += 48
    # directional arrows on the right half
    theme.arrow(s, (1040, mid_y - 64), math.pi, 26, theme.MARKING_WORN, 3)
    theme.arrow(s, (1040, mid_y + 76), math.pi, 26, theme.MARKING_WORN, 3)
    theme.arrow(s, (1066, mid_y + 50), -math.pi / 2, 22, theme.MARKING_WORN, 3)
    # sector stencils
    big = theme.font("industrial", 54).render("SEC-04", True, theme.STENCIL)
    s.blit(big, (int(r) - 300, int(t) + 92))
    small = theme.font("industrial", 24).render("SEC-04", True,
                                                theme.mix(theme.STENCIL,
                                                          theme.ASPHALT_DEEP,
                                                          0.4))
    s.blit(small, (int(l) + 90, int(b) - 110))


def crosswalk(s, play, rng):
    """Worn yellow zebra stripes before the exit gate."""
    l, t, r, b = play
    y0, y1 = _DOOR_CLEAR
    for i in range(6):
        by = y0 + 4 + i * 19
        rect = pygame.Rect(int(r) - 108, int(by), 96, 11)
        pygame.draw.rect(s, theme.MARKING_YELLOW, rect)
        pygame.draw.rect(s, theme.mix(theme.MARKING_YELLOW, (0, 0, 0), 0.4),
                         rect, 1)
        for _ in range(4):  # chipped paint
            px = rng.uniform(rect.x, rect.right - 4)
            py = rng.uniform(rect.y, rect.bottom - 3)
            pygame.draw.rect(s, theme.ASPHALT_MID, (int(px), int(py),
                                                    rng.uniform(3, 8), 3))


def manhole(s, pos, radius, rng):
    """Cast-iron manhole cover with rim and cross-hatch."""
    x, y = int(pos[0]), int(pos[1])
    pygame.draw.circle(s, theme.SHADOW, (x + 2, y + 2), radius)
    pygame.draw.circle(s, (34, 38, 43), (x, y), radius)
    pygame.draw.circle(s, (56, 61, 66), (x, y), radius, 2)
    pygame.draw.circle(s, (26, 29, 33), (x, y), radius - 4, 1)
    for a in (0.4, 1.9, 3.5, 5.0):
        dx, dy = math.cos(a) * (radius - 5), math.sin(a) * (radius - 5)
        pygame.draw.line(s, (26, 29, 33), (x - dx, y - dy), (x + dx, y + dy), 1)
    pygame.draw.circle(s, (48, 53, 58), (x, y), 2)


def puddle(s, pos, rng, neon):
    """Glossy dark rain puddle catching blurred neon reflections."""
    x, y = int(pos[0]), int(pos[1])
    blobs = []
    for _ in range(rng.randint(3, 5)):
        bx = x + rng.uniform(-26, 26)
        by = y + rng.uniform(-12, 12)
        rx = rng.uniform(12, 30)
        ry = rng.uniform(7, 14)
        blobs.append((bx, by, rx, ry))
    for bx, by, rx, ry in blobs:
        pygame.draw.ellipse(s, (13, 18, 23), (bx - rx, by - ry, rx * 2, ry * 2))
        pygame.draw.ellipse(s, (22, 28, 34), (bx - rx, by - ry, rx * 2, ry * 2),
                            1)
    # blurred neon reflection streaks inside the wet shape
    for bx, by, rx, ry in blobs[:3]:
        for k in range(rng.randint(1, 3)):
            sx = bx + rng.uniform(-rx * 0.5, rx * 0.5)
            sh = rng.uniform(ry, ry * 1.6)
            pygame.draw.ellipse(s, theme.mix((13, 18, 23), neon, 0.34),
                                (sx - 3, by - sh / 2, 7, sh))
            pygame.draw.ellipse(s, theme.mix((13, 18, 23), neon, 0.58),
                                (sx - 2, by - sh / 3, 4, sh * 0.6))
    pygame.draw.circle(s, (70, 84, 96), (x + rng.uniform(-10, 10),
                                         y - 4), 1)


def floor_decals(s, play, rng):
    """Flat flavor: cardboard debris, oil stains, steam vent grates."""
    l, t, r, b = play
    for _ in range(9):  # cardboard, near the edges only (flat, no cover read)
        side = rng.randint(0, 3)
        if side == 0:
            px, py = rng.uniform(l + 30, r - 30), t + rng.uniform(16, 46)
        elif side == 1:
            px, py = rng.uniform(l + 30, r - 30), b - rng.uniform(16, 46)
        elif side == 2:
            px, py = l + rng.uniform(16, 46), rng.uniform(t + 30, b - 30)
        else:
            px, py = r - rng.uniform(16, 46), rng.uniform(t + 30, b - 30)
        w, h = rng.uniform(7, 13), rng.uniform(5, 9)
        col = rng.choice([(80, 68, 54), (64, 56, 46), (74, 64, 50)])
        pygame.draw.polygon(s, col, [(px, py), (px + w, py + 2),
                                     (px + w - 2, py + h), (px + 1, py + h - 1)])
        pygame.draw.line(s, theme.mix(col, (0, 0, 0), 0.4),
                         (px + 1, py + h / 2), (px + w - 2, py + h / 2), 1)
    for _ in range(4):  # oil stains
        px = rng.uniform(l + 60, r - 60)
        py = rng.uniform(t + 60, b - 60)
        pygame.draw.ellipse(s, (11, 14, 18),
                            (px, py, rng.uniform(18, 34), rng.uniform(8, 14)))
    return None  # vents are placed explicitly by Scene.bake


def floor_detail(s, play, rng):
    """Subtle street wear baked into the asphalt: tyre scuffs, oil sheen,
    scattered debris, and gutter-water sheen. All flat and walkable, and
    placement is biased to the outer ring so the combat centre stays
    clean. Draws only from the rng it is handed (a dedicated stream from
    the caller), so the shared decoration stream is untouched.
    """
    l, t, r, b = play
    pw, ph = r - l, b - t
    cx, cy = (l + r) / 2.0, (t + b) / 2.0

    def edge_point():
        """A point in the outer ring, keeping the centre clear."""
        px, py = cx, cy
        for _ in range(20):
            px = rng.uniform(l + 18, r - 18)
            py = rng.uniform(t + 18, b - 18)
            if max(abs(px - cx) / (pw / 2), abs(py - cy) / (ph / 2)) > 0.58:
                break
        return px, py

    for _ in range(3):  # tyre scuff arcs
        px, py = edge_point()
        a0 = rng.uniform(0, 2 * math.pi)
        rad = rng.uniform(46, 96)
        pts = [(px + math.cos(a0 + i * 0.15) * rad,
                py + math.sin(a0 + i * 0.15) * rad * 0.45) for i in range(8)]
        col = theme.mix(theme.ASPHALT_DEEP, (0, 0, 0), 0.4)
        pygame.draw.lines(s, col, False,
                          [(int(a), int(q)) for a, q in pts], 3)

    for _ in range(3):  # oil sheen pools (dark + faint cool rim)
        px, py = edge_point()
        rw, rh = rng.uniform(16, 30), rng.uniform(8, 15)
        pygame.draw.ellipse(s, (12, 15, 20), (px - rw, py - rh, rw * 2, rh * 2))
        pygame.draw.ellipse(
            s, theme.mix((12, 15, 20), (72, 92, 122), 0.22),
            (px - rw, py - rh, rw * 2, rh * 2), 1)

    for _ in range(10):  # debris: caps, wrapper scrap, pebbles
        px, py = edge_point()
        k = rng.random()
        if k < 0.4:
            col = rng.choice([(150, 62, 52), (62, 110, 150), (150, 132, 62)])
            pygame.draw.circle(s, col, (int(px), int(py)), 2)
            pygame.draw.circle(s, theme.mix(col, (0, 0, 0), 0.45),
                               (int(px), int(py)), 2, 1)
        elif k < 0.72:
            col = rng.choice([(118, 122, 128), (88, 94, 102)])
            pygame.draw.polygon(s, col, [(px, py), (px + 4, py + 1),
                                         (px + 3, py + 3), (px + 1, py + 2)])
        else:
            pygame.draw.circle(s, (54, 60, 66), (int(px), int(py)), 1)

    cw = 8  # gutter-water sheen streaks along the top/bottom gutters
    sheen = theme.mix(theme.GUTTER, (66, 86, 108), 0.35)
    for _ in range(5):
        gx = rng.uniform(l + 40, r - 60)
        pygame.draw.line(s, sheen, (gx, t + cw - 2),
                         (gx + rng.uniform(6, 14), t + cw - 2), 1)
    for _ in range(5):
        gx = rng.uniform(l + 40, r - 60)
        pygame.draw.line(s, sheen, (gx, b - cw + 2),
                         (gx + rng.uniform(6, 14), b - cw + 2), 1)


def road_story(s, play, rng):
    """Street-level storytelling across the WHOLE road, centre included:
    repaired asphalt patches, potholes (some flooded), tyre-scuff pairs,
    oil pools with an iridescent sheen, faded paint (arrows, hazard
    chevrons, lane text, a stop line), drain grates, hairline cracks, and
    scattered debris. Everything here is flat and walkable, so it adds
    interest to the fight space without becoming cover or clutter. Draws
    only from the rng it is handed (a dedicated stream from the caller).
    """
    l, t, r, b = play

    def pt(margin=24):
        return (rng.uniform(l + margin, r - margin),
                rng.uniform(t + margin, b - margin))

    for _ in range(4):  # repaired asphalt patches (fresh seal + old cuts)
        px, py = pt(44)
        w, h = rng.uniform(34, 78), rng.uniform(24, 52)
        fresh = rng.random() < 0.5
        if fresh:  # fresh sealcoat: darker, but kept readable so it
            col = theme.mix(theme.ASPHALT_MID, (0, 0, 0),    # reads as a
                            rng.uniform(0.08, 0.16))          # repair, not a hole
        else:      # old patch reads lighter / weathered
            col = theme.mix(theme.ASPHALT, (128, 132, 136),
                            rng.uniform(0.10, 0.20))
        rect = pygame.Rect(int(px - w / 2), int(py - h / 2), int(w), int(h))
        pygame.draw.rect(s, col, rect)
        # lighter worn seam so the patch edge reads as a repair line
        pygame.draw.rect(s, theme.mix(col, (150, 156, 162), 0.32), rect, 1)
        for _ in range(rng.randint(4, 8)):  # patch grain
            s.set_at((rng.randint(rect.x + 2, rect.right - 2),
                      rng.randint(rect.y + 2, rect.bottom - 2)),
                     theme.mix(col, (0, 0, 0), 0.25))

    for _ in range(3):  # potholes, some flooded with a neon glint
        px, py = pt(36)
        rw = rng.uniform(9, 20)
        rh = rw * rng.uniform(0.5, 0.8)
        pts = []
        for i in range(9):
            a = i / 9.0 * 2 * math.pi
            rr = rng.uniform(0.8, 1.15)
            pts.append((px + math.cos(a) * rw * rr,
                        py + math.sin(a) * rh * rr))
        pygame.draw.polygon(s, (10, 12, 15), pts)
        pygame.draw.polygon(s, theme.mix(theme.ASPHALT_DEEP, (0, 0, 0), 0.3),
                            pts, 1)
        if rng.random() < 0.5:
            neon = rng.choice([theme.NEON_PINK, theme.NEON_CYAN, theme.VIOLET])
            pygame.draw.ellipse(
                s, theme.mix((14, 18, 24), neon, 0.3),
                (px - rw * 0.5, py - rh * 0.4, rw, rh * 0.8))

    for _ in range(3):  # tyre-scuff pairs: braking / swerving rubber
        px, py = pt(56)
        ang = rng.uniform(0, 2 * math.pi)
        length = rng.uniform(80, 170)
        curve = rng.uniform(-0.6, 0.6)
        gap = rng.uniform(7, 12)
        perp = ang + math.pi / 2
        col = theme.mix(theme.ASPHALT_DEEP, (0, 0, 0), 0.62)
        for sgn in (1, -1):
            pts = []
            for i in range(9):
                u = i / 8.0
                a = ang + curve * u
                bend = math.sin(u * math.pi) * curve * 18
                ox = px + math.cos(a) * u * length \
                    + math.cos(perp) * (sgn * gap / 2 + bend)
                oy = py + math.sin(a) * u * length \
                    + math.sin(perp) * (sgn * gap / 2 + bend)
                pts.append((int(ox), int(oy)))
            pygame.draw.lines(s, col, False, pts, 3)

    for _ in range(3):  # oil pools with a rainbow sheen rim
        px, py = pt(44)
        rw = rng.uniform(16, 34)
        rh = rw * rng.uniform(0.5, 0.8)
        pygame.draw.ellipse(s, (11, 13, 17), (px - rw, py - rh, rw * 2, rh * 2))
        for k, neon in ((0, (92, 62, 132)), (3, (52, 112, 122)),
                        (6, (122, 92, 52))):
            pygame.draw.ellipse(
                s, theme.mix((11, 13, 17), neon, 0.3),
                (px - rw + k, py - rh + int(k * 0.6),
                 (rw - k) * 2, (rh - int(k * 0.6)) * 2), 1)

    worn = theme.mix(theme.MARKING_WORN, theme.ASPHALT_MID, 0.28)
    for _ in range(2):  # faded directional arrows, aligned to the lane
        px, py = pt(64)
        ang = rng.choice([0.0, math.pi]) + rng.uniform(-0.12, 0.12)
        theme.arrow(s, (px, py), ang, rng.uniform(16, 26), worn, 3)
    for _ in range(1):  # hazard chevron block
        px, py = pt(54)
        cw2, ch2 = rng.uniform(30, 54), rng.uniform(12, 20)
        x0, y0 = int(px - cw2 / 2), int(py - ch2 / 2)
        pygame.draw.rect(s, theme.mix(theme.MARKING_YELLOW,
                                      theme.ASPHALT_MID, 0.32),
                         (x0, y0, cw2, ch2))
        for i in range(0, int(cw2), 8):
            pygame.draw.line(s, theme.ASPHALT_MID,
                             (x0 + i, y0 + ch2), (x0 + i + 6, y0), 3)
    for _ in range(2):  # faded lane text / numbers
        px, py = pt(74)
        txt = rng.choice(["04", "07", "12", "SLOW", "SEC-4"])
        col = theme.mix((150, 156, 162), theme.ASPHALT_MID,
                        rng.uniform(0.35, 0.55))
        surf = theme.font("industrial", rng.choice([20, 26, 32])).render(
            txt, True, col)
        s.blit(surf, (int(px), int(py)))

    for _ in range(2):  # drain grates set into the road
        px, py = pt(44)
        gw, gh = rng.uniform(18, 28), rng.uniform(12, 18)
        rect = pygame.Rect(int(px - gw / 2), int(py - gh / 2), int(gw), int(gh))
        pygame.draw.rect(s, (26, 30, 36), rect)       # recessed frame
        pygame.draw.rect(s, (66, 72, 80), rect, 1)   # metal rim
        for k in range(4):  # grate bars
            pygame.draw.line(s, (58, 64, 72),
                             (rect.x + 3 + k * 4, rect.y + 2),
                             (rect.x + 3 + k * 4, rect.bottom - 3), 2)

    crack_col = theme.mix(theme.CRACK, (0, 0, 0), 0.35)
    for _ in range(5):  # hairline cracks spreading across the road
        px, py = pt(30)
        pts = [(px, py)]
        ang = rng.uniform(0, 2 * math.pi)
        for _ in range(rng.randint(2, 5)):
            ang += rng.uniform(-0.9, 0.9)
            step = rng.uniform(14, 40)
            pts.append((pts[-1][0] + math.cos(ang) * step,
                        pts[-1][1] + math.sin(ang) * step))
        pygame.draw.lines(s, crack_col, False,
                          [(int(a), int(q)) for a, q in pts], 1)

    for _ in range(10):  # scattered debris across the whole road
        px, py = pt(20)
        k = rng.random()
        if k < 0.35:
            col = rng.choice([(140, 60, 50), (60, 100, 140), (140, 124, 60),
                              (90, 96, 104)])
            pygame.draw.circle(s, col, (int(px), int(py)), rng.choice([1, 2]))
        elif k < 0.6:
            col = rng.choice([(110, 114, 120), (84, 90, 98)])
            pygame.draw.polygon(s, col, [(px, py),
                                         (px + rng.uniform(3, 6), py + 1),
                                         (px + rng.uniform(2, 5),
                                          py + rng.uniform(2, 4)),
                                         (px + 1, py + rng.uniform(1, 3))])
        elif k < 0.8:
            pygame.draw.line(s, (96, 102, 110), (px, py),
                             (px + rng.uniform(3, 7), py + rng.uniform(-3, 3)), 1)
        else:
            pygame.draw.circle(s, (50, 56, 62), (int(px), int(py)), 1)

    for _ in range(80):  # gravel + grain speckle to break up flat asphalt
        px, py = pt(16)
        if rng.random() < 0.5:  # lighter worn grain
            col = theme.mix(theme.ASPHALT, (128, 134, 140),
                            rng.uniform(0.15, 0.35))
        else:                   # darker grit
            col = theme.mix(theme.ASPHALT_DEEP, (0, 0, 0),
                            rng.uniform(0.2, 0.4))
        if rng.random() < 0.4:
            pygame.draw.circle(s, col, (int(px), int(py)), 1)  # gravel
        else:
            s.set_at((int(px), int(py)), col)                  # fine grain


# --- Perimeter wall kit (spec §2) -------------------------------------------

def wall_band(s, rect, horizontal, rng):
    """Corrugated, rust-streaked building wall behind a street band.

    Deliberately darker than the walkable asphalt so the street/building
    boundary reads instantly (figure-ground rule, spec §1). Structural
    panel seams, rivets, weathering stains, and hairline cracks add
    background depth in the stretches between storefronts. The seams and
    rivets are at fixed positions and the stains/cracks draw from a local
    RNG keyed to the band geometry, so the shared decoration stream (and
    every downstream kit function) is left untouched.
    """
    x, y, w, h = rect
    base = (18, 21, 27) if horizontal else (16, 19, 24)
    pygame.draw.rect(s, base, rect)
    rib_a = theme.mix(base, (255, 255, 255), 0.10)
    rib_b = theme.mix(base, (0, 0, 0), 0.25)
    seam = theme.mix(base, (0, 0, 0), 0.5)
    seam_hi = theme.mix(base, (255, 255, 255), 0.08)
    riv = theme.mix(base, (255, 255, 255), 0.24)
    if horizontal:
        for rx in range(x + 3, x + w, 7):
            pygame.draw.line(s, rib_a, (rx, y), (rx, y + h - 1), 1)
            pygame.draw.line(s, rib_b, (rx + 1, y), (rx + 1, y + h - 1), 1)
        for sx in range(x + 52, x + w - 8, 96):  # panel seams + rivets
            pygame.draw.line(s, seam, (sx, y + 1), (sx, y + h - 2), 2)
            pygame.draw.line(s, seam_hi, (sx + 2, y + 1),
                             (sx + 2, y + h - 2), 1)
            for ry in range(y + 7, y + h - 5, 13):
                pygame.draw.circle(s, riv, (sx + 1, ry), 1)
    else:
        for ry in range(y + 3, y + h, 7):
            pygame.draw.line(s, rib_a, (x, ry), (x + w - 1, ry), 1)
            pygame.draw.line(s, rib_b, (x, ry + 1), (x + w - 1, ry + 1), 1)
        for sy in range(y + 52, y + h - 8, 96):  # panel seams + rivets
            pygame.draw.line(s, seam, (x + 1, sy), (x + w - 2, sy), 2)
            pygame.draw.line(s, seam_hi, (x + 1, sy + 2),
                             (x + w - 2, sy + 2), 1)
            for rx in range(x + 7, x + w - 5, 13):
                pygame.draw.circle(s, riv, (rx, sy + 1), 1)
    for _ in range(11):  # rust streaks
        if horizontal:
            rx = rng.uniform(x, x + w - 5)
            ry = y + rng.uniform(0, h * 0.4)
            rect2 = pygame.Rect(int(rx), int(ry), rng.uniform(2, 5),
                                rng.uniform(6, h * 0.7))
        else:
            ry = rng.uniform(y, y + h - 5)
            rx = x + rng.uniform(0, w * 0.4)
            rect2 = pygame.Rect(int(rx), int(ry), rng.uniform(6, w * 0.7),
                                rng.uniform(2, 5))
        pygame.draw.rect(s, theme.mix(base, theme.RUST, rng.uniform(0.4, 0.8)),
                         rect2)
    # weathering + cracks: local RNG so the shared stream is undisturbed
    wrng = random.Random((int(x) * 7349 + int(y) * 911
                          + int(w) * 31 + int(h) * 23) & 0x7FFFFFFF)
    for _ in range(4):  # damp / rust stains
        sx = wrng.uniform(x, x + w - 20)
        sy = wrng.uniform(y, y + h - 14)
        col = theme.mix(base, (0, 0, 0), wrng.uniform(0.28, 0.48))
        pygame.draw.ellipse(s, col, (sx, sy, wrng.uniform(10, 22),
                                     wrng.uniform(6, 12)))
    for _ in range(3):  # hairline cracks
        px = wrng.uniform(x + 12, x + w - 12)
        py = wrng.uniform(y + 5, y + h - 5)
        pts = [(px, py)]
        ang = wrng.uniform(0, 2 * math.pi)
        for _ in range(wrng.randint(2, 4)):
            ang += wrng.uniform(-0.8, 0.8)
            pts.append((pts[-1][0] + math.cos(ang) * wrng.uniform(6, 15),
                        pts[-1][1] + math.sin(ang) * wrng.uniform(6, 15)))
        pygame.draw.lines(s, theme.mix(base, (0, 0, 0), 0.55), False,
                          [(int(a), int(q)) for a, q in pts], 1)
    # baseboard where the band meets the street
    pygame.draw.rect(s, (13, 16, 21), rect, 2)


def pipes(s, rect, horizontal=True):
    x, y, w, h = rect
    if horizontal:
        pygame.draw.line(s, (20, 23, 28), (x, y + h // 2),
                         (x + w, y + h // 2), 3)
        for px in range(x + 10, x + w, 46):
            pygame.draw.line(s, (38, 43, 50), (px, y + h // 2 - 3),
                             (px, y + h // 2 + 3), 2)
    else:
        pygame.draw.line(s, (20, 23, 28), (x + w // 2, y),
                         (x + w // 2, y + h), 3)
        for py in range(y + 10, y + h, 46):
            pygame.draw.line(s, (38, 43, 50), (x + w // 2 - 3, py),
                             (x + w // 2 + 3, py), 2)


def awning(s, rect, ca, cb, rng):
    """Corrugated rusted awning over a storefront stretch."""
    x, y, w, h = rect
    stripe = 8
    i = 0
    px = x
    while px < x + w:
        pygame.draw.rect(s, ca if i % 2 == 0 else cb,
                         (px, y, min(stripe, x + w - px), h))
        px += stripe
        i += 1
    pygame.draw.rect(s, theme.OUTLINE, rect, 1)
    pygame.draw.line(s, theme.mix(ca, (0, 0, 0), 0.5), (x, y + h),
                     (x + w, y + h), 2)
    for _ in range(4):  # rust spots
        rx = rng.uniform(x, x + w - 3)
        ry = rng.uniform(y, y + h - 3)
        pygame.draw.rect(s, theme.RUST, (int(rx), int(ry), 3, 2))


def ac_unit(s, rect):
    x, y, w, h = rect
    theme.bevel(s, rect, (140, 146, 150))
    fx, fy = x + w * 0.32, y + h // 2
    pygame.draw.circle(s, (58, 63, 68), (int(fx), int(fy)), min(w, h) // 3)
    pygame.draw.circle(s, (96, 102, 108), (int(fx), int(fy)),
                       min(w, h) // 3, 1)
    for gx in range(int(x + w * 0.58), x + w - 2, 4):
        pygame.draw.line(s, (86, 92, 96), (gx, y + 3), (gx, y + h - 3), 1)
    pygame.draw.rect(s, theme.RUST, (x + 2, y + h - 3, 4, 2))


def dumpster(s, rect):
    x, y, w, h = rect
    pygame.draw.rect(s, theme.TEAL_DARK, rect)
    pygame.draw.rect(s, theme.OUTLINE, rect, 2)
    pygame.draw.line(s, theme.mix(theme.TEAL_DARK, (0, 0, 0), 0.4),
                     (x + 2, y + h * 0.45), (x + w - 2, y + h * 0.45), 2)
    pygame.draw.line(s, theme.TEAL, (x + 3, y + 2), (x + w - 3, y + 2), 1)
    pygame.draw.rect(s, (18, 21, 25), (x + 4, y + h - 3, 6, 3))
    pygame.draw.rect(s, (18, 21, 25), (x + w - 10, y + h - 3, 6, 3))


def noodle_stall(s, rect, rng, scene):
    """Warm-lit noodle counter with stools, lanterns, and a steam vent."""
    x, y, w, h = rect
    pygame.draw.rect(s, (30, 24, 20), rect)  # back structure
    # warm-lit interior
    pygame.draw.rect(s, (152, 104, 52), (x + 3, y + 3, w - 6, h - 10))
    for wx in range(x + 8, x + w - 8, 12):
        pygame.draw.line(s, (114, 78, 42), (wx, y + 4), (wx, y + h - 8), 1)
    # counter top
    pygame.draw.rect(s, (44, 34, 28), (x, y + h - 8, w, 8))
    pygame.draw.line(s, (168, 122, 66), (x, y + h - 8), (x + w, y + h - 8), 1)
    # noren flaps
    for nx in range(x + 6, x + w - 6, 18):
        pygame.draw.rect(s, (128, 40, 36), (nx, y + 1, 12, 6))
    # lanterns with glow
    for lx in (x + 12, x + w - 12):
        pygame.draw.circle(s, (255, 130, 66), (lx, y + 9), 4)
        pygame.draw.circle(s, (255, 190, 120), (lx, y + 9), 2)
        theme.glow(s, (lx, y + 9), 4, (255, 140, 70), rings=2, step=3)
    # stools along the street edge
    for sx in range(x + 24, x + w - 12, 34):
        pygame.draw.circle(s, theme.OUTLINE, (sx, y + h + 2), 4)
        pygame.draw.circle(s, (168, 58, 48), (sx, y + h + 2), 3)
    scene.vents.append((x + w * 0.5, y + h + 6))


def neon_sign(s, rect, text, color, size=17, role="cjk", vertical=False):
    """Glowing sign panel mounted on the wall face."""
    x, y, w, h = rect
    pygame.draw.rect(s, (16, 18, 24), rect)
    pygame.draw.rect(s, theme.mix(color, (0, 0, 0), 0.55), rect, 1)
    if vertical:
        yy = y + (h - len(text) * (size + 4)) // 2
        for c in text:
            surf = theme.neon_text(role, size, c, color, glow=color)
            s.blit(surf, (x + (w - surf.get_width()) // 2, yy))
            yy += size + 4
    else:
        surf = theme.neon_text(role, size, text, color, glow=color)
        s.blit(surf, (x + (w - surf.get_width()) // 2,
                      y + (h - surf.get_height()) // 2))


def tube_canopy(s, rect, colors, horizontal=True):
    """Ribbed neon tube roof canopy (magenta/cyan strips).

    horizontal=True stacks parallel tubes along the band depth;
    False runs one tube along the band with color segments cycling
    (the tall rainbow light tube beside the exit).
    """
    x, y, w, h = rect
    if horizontal:
        n = max(1, h // 8)
        for i in range(n):
            col = colors[i % len(colors)]
            ty = y + i * 8 + 2
            pygame.draw.rect(s, theme.dim(col, 0.22), (x - 1, ty - 1, w + 2, 5))
            pygame.draw.rect(s, col, (x, ty, w, 3))
            for rx in range(x + 4, x + w, 9):
                pygame.draw.line(s, theme.mix(col, (0, 0, 0), 0.5),
                                 (rx, ty), (rx, ty + 2), 1)
    else:
        tx = x + w // 2 - 1
        for i in range(max(1, h // 8)):
            col = colors[i % len(colors)]
            sy = y + i * 8
            pygame.draw.rect(s, theme.dim(col, 0.22), (tx - 1, sy - 1, 5, 9))
            pygame.draw.rect(s, col, (tx, sy, 3, 6))
            pygame.draw.line(s, theme.mix(col, (0, 0, 0), 0.5),
                             (tx, sy + 6), (tx + 2, sy + 6), 1)


def kiosk(s, rect, scene):
    """Glowing purple freestanding sidewalk kiosk."""
    x, y, w, h = rect
    pygame.draw.rect(s, theme.SHADOW, (x + 2, y + 2, w, h))
    pygame.draw.rect(s, (30, 26, 40), rect)
    pygame.draw.rect(s, theme.OUTLINE, rect, 1)
    pygame.draw.rect(s, theme.VIOLET, (x + 4, y + 4, w - 8, h - 10))
    pygame.draw.rect(s, theme.lighten(theme.VIOLET, 0.5),
                     (x + 4, y + 4, w - 8, 3))
    pygame.draw.line(s, (60, 56, 72), (x + w // 2, y - 4), (x + w // 2, y), 2)
    theme.glow(s, (x + w // 2, y + h // 2), max(4, w // 3), theme.VIOLET,
               rings=2, step=3)


def cafe_set(s, rect, rng):
    """Outdoor plastic café table and chairs."""
    x, y, w, h = rect
    cx, cy = x + w // 2, y + h // 2
    pygame.draw.circle(s, theme.SHADOW, (cx + 1, cy + 1), 9)
    pygame.draw.circle(s, (128, 132, 138), (cx, cy), 8)
    pygame.draw.circle(s, (168, 172, 178), (cx, cy), 8, 1)
    pygame.draw.circle(s, (222, 224, 228), (cx - 2, cy - 2), 2)
    for i, a in enumerate((0.6, 2.5, 4.4)):
        chx = cx + math.cos(a) * 14
        chy = cy + math.sin(a) * 10
        col = (168, 58, 48) if i % 2 == 0 else (196, 198, 204)
        pygame.draw.circle(s, col, (int(chx), int(chy)), 3)
        pygame.draw.circle(s, theme.OUTLINE, (int(chx), int(chy)), 3, 1)


def vehicle(s, rect, rng):
    """Large rectangular cover: boxy retro cyber-pickup (footprint ~130x30
    parked along a band; a generated room would place it as a real
    obstacle with this footprint)."""
    x, y, w, h = rect
    pygame.draw.rect(s, theme.SHADOW, (x + 3, y + 3, w, h))
    # bed + cargo
    pygame.draw.rect(s, theme.TEAL_DARK, (x, y, int(w * 0.52), h))
    pygame.draw.rect(s, theme.OUTLINE, (x, y, int(w * 0.52), h), 2)
    for i, cw in enumerate((16, 13)):
        cx = x + 6 + i * 22
        col = (110, 88, 60) if i == 0 else theme.TEAL
        pygame.draw.rect(s, col, (cx, y + 5, cw, h - 10))
        pygame.draw.rect(s, theme.mix(col, (0, 0, 0), 0.4),
                         (cx, y + 5, cw, h - 10), 1)
        pygame.draw.line(s, theme.mix(col, (0, 0, 0), 0.5),
                         (cx + cw // 2, y + 5), (cx + cw // 2, y + h - 5), 1)
    # cab: teal body, white roof panel, dark windshield near the nose
    body = (70, 140, 134)
    pygame.draw.rect(s, body, (int(w * 0.5) + x, y, int(w * 0.5), h))
    pygame.draw.rect(s, theme.OUTLINE, (int(w * 0.5) + x, y, int(w * 0.5), h), 2)
    pygame.draw.rect(s, (208, 214, 218),
                     (int(x + w * 0.56), y + 4, int(w * 0.24), h - 8))
    pygame.draw.rect(s, (30, 38, 44),
                     (int(x + w * 0.80), y + 5, int(w * 0.10), h - 10))
    pygame.draw.line(s, theme.lighten(body, 0.3), (int(x + w * 0.52), y + 2),
                     (int(x + w - 3), y + 2), 1)
    # headlights (warm) + taillights (dim red)
    for hy in (y + 6, y + h - 6):
        pygame.draw.circle(s, (255, 224, 160), (int(x + w - 2), hy), 2)
        pygame.draw.circle(s, theme.dim((255, 210, 130), 0.5),
                           (int(x + w - 2), hy), 4, 1)
        pygame.draw.circle(s, (170, 44, 40), (int(x + 1), hy), 2)


def jersey_barrier(s, rect, scene, vertical=False):
    """Medium cover: hazard-striped concrete barrier + amber beacon."""
    x, y, w, h = rect
    pygame.draw.rect(s, (88, 90, 86), rect)
    pygame.draw.rect(s, theme.OUTLINE, rect, 1)
    stripe_w = 7
    if vertical:
        for i in range(0, h, stripe_w * 2):
            pygame.draw.rect(s, theme.GOLD_BRIGHT, (x, y + i, w, stripe_w))
    else:
        for i in range(0, w, stripe_w * 2):
            pygame.draw.rect(s, theme.GOLD_BRIGHT, (x + i, y, stripe_w, h))
    pygame.draw.rect(s, theme.mix((88, 90, 86), (0, 0, 0), 0.35), rect, 1)
    bx, by = (x + w // 2, y - 2) if not vertical else (x - 2, y + h // 2)
    scene.beacons.append(((bx, by), rng_phase(scene)))


def cone(s, pos, scene, beacon=False):
    x, y = int(pos[0]), int(pos[1])
    pygame.draw.ellipse(s, theme.SHADOW, (x - 5, y - 3, 10, 7))
    pygame.draw.circle(s, theme.OUTLINE, (x, y), 5)
    pygame.draw.circle(s, theme.ORANGE, (x, y), 4)
    pygame.draw.circle(s, (232, 232, 238), (x, y), 2, 1)
    if beacon:
        scene.beacons.append(((x, y - 5), rng_phase(scene)))


def crate_stack(s, rect, rng):
    x, y, w, h = rect
    cols = (theme.TEAL, (120, 126, 132), theme.TEAL_DARK)
    for i in range(3):
        cw = w - i * 5
        cx = x + i * 3
        cy = y + (2 - i) * 3
        col = cols[i % len(cols)]
        pygame.draw.rect(s, col, (cx, cy, cw - 8, h - 6))
        pygame.draw.rect(s, theme.mix(col, (0, 0, 0), 0.45),
                         (cx, cy, cw - 8, h - 6), 1)
        pygame.draw.line(s, theme.mix(col, (0, 0, 0), 0.5),
                         (cx + (cw - 8) // 2, cy),
                         (cx + (cw - 8) // 2, cy + h - 6), 1)


def coolant_barrel(s, pos, scene):
    """Destructible-flavor prop: red-striped glowing coolant barrel."""
    x, y = int(pos[0]), int(pos[1])
    pygame.draw.ellipse(s, theme.SHADOW, (x - 7, y - 5, 14, 11))
    pygame.draw.circle(s, theme.OUTLINE, (x, y), 7)
    pygame.draw.circle(s, (168, 48, 40), (x, y), 6)
    pygame.draw.circle(s, (220, 220, 226), (x, y), 6, 1)
    pygame.draw.line(s, (220, 220, 226), (x - 5, y), (x + 5, y), 2)
    pygame.draw.circle(s, theme.TOXIC_GREEN, (x + 2, y - 2), 1)
    theme.glow(s, (x, y), 6, theme.TOXIC_GREEN, rings=1, step=2)


def junction_box(s, pos, scene):
    x, y = int(pos[0]), int(pos[1])
    pygame.draw.rect(s, (30, 34, 39), (x - 5, y - 4, 10, 8))
    pygame.draw.rect(s, theme.OUTLINE, (x - 5, y - 4, 10, 8), 1)
    pygame.draw.line(s, (52, 58, 64), (x - 5, y - 1), (x + 5, y - 1), 1)
    scene.box_blinkers.append(((x + 3, y + 1), rng_phase(scene)))


def corner_module(s, rect, rng):
    x, y, w, h = rect
    pygame.draw.rect(s, (20, 24, 30), rect)
    pygame.draw.rect(s, (13, 16, 21), rect, 2)
    for i in range(3):  # graffiti tag strokes
        gx = x + rng.uniform(6, w - 16)
        gy = y + rng.uniform(6, h - 10)
        col = rng.choice([theme.NEON_PINK, theme.NEON_CYAN, theme.VIOLET])
        pygame.draw.line(s, theme.dim(col, 0.6), (gx, gy),
                         (gx + rng.uniform(6, 14), gy + rng.uniform(-4, 4)), 2)
    pygame.draw.circle(s, (44, 49, 55), (x + w // 2, y + h // 2), 2)


def cable_anchor(s, pos):
    pygame.draw.circle(s, (30, 34, 40), (int(pos[0]), int(pos[1])), 2)


def rng_phase(scene):
    """Stable phase offset for a newly registered animated light."""
    return scene.rng.uniform(0.0, 6.28)


# --- Heavy circular cover (spec §3) ------------------------------------------

def pillar_cover(s, pos, radius, rng, scene):
    """Weathered concrete overpass pillar: hazard base ring, amber curb
    lights (animated), cable conduit to a junction box on the nearest
    wall. Collision radius is unchanged (config.PILLAR_RADIUS)."""
    x, y = int(pos[0]), int(pos[1])
    r = int(radius)
    # static shadow
    pygame.draw.ellipse(s, (10, 13, 17), (x - r - 2, y - r + 6,
                                          2 * r + 4, 2 * r))
    # yellow/black hazard base ring
    segs = 16
    for i in range(segs):
        a0 = 2 * math.pi * i / segs
        a1 = 2 * math.pi * (i + 1) / segs
        col = theme.GOLD_BRIGHT if i % 2 == 0 else (22, 22, 25)
        if rng.random() < 0.2:
            col = theme.mix(col, (30, 30, 32), 0.5)  # worn
        pts = [(x + math.cos(a0) * r, y + math.sin(a0) * r),
               (x + math.cos(a0) * (r + 7), y + math.sin(a0) * (r + 7)),
               (x + math.cos(a1) * (r + 7), y + math.sin(a1) * (r + 7)),
               (x + math.cos(a1) * r, y + math.sin(a1) * r)]
        pygame.draw.polygon(s, col, [(int(a), int(b)) for a, b in pts])
    pygame.draw.circle(s, theme.OUTLINE, (x, y), r + 7, 1)
    # concrete cylinder top
    pc = config.PILLAR_COLOR
    pygame.draw.circle(s, pc, (x, y), r)
    pygame.draw.circle(s, theme.mix(pc, (0, 0, 0), 0.35), (x, y), r, 2)
    pygame.draw.circle(s, theme.lighten(pc, 0.18),
                       (x - 3, y - 3), max(2, r // 3), 1)
    for _ in range(14):  # weathering speckle
        a = rng.uniform(0, 2 * math.pi)
        d = rng.uniform(0, r - 3)
        c = theme.mix(pc, (0, 0, 0), rng.uniform(0.15, 0.4))
        s.set_at((x + int(math.cos(a) * d), y + int(math.sin(a) * d)), c)
    pygame.draw.line(s, theme.CRACK, (x - r // 2, y + r // 3),
                     (x + r // 3, y - r // 4), 1)
    # bolted steel cap plate
    pygame.draw.rect(s, (52, 57, 62), (x - 5, y - 5, 10, 10))
    pygame.draw.rect(s, theme.OUTLINE, (x - 5, y - 5, 10, 10), 1)
    for bx, by in ((x - 3, y - 3), (x + 3, y - 3), (x - 3, y + 3), (x + 3, y + 3)):
        pygame.draw.circle(s, (86, 92, 98), (bx, by), 1)
    # amber curb lights on the ring (positions registered for pulsing)
    for a in (-math.pi / 2, math.pi / 6, 5 * math.pi / 6):
        scene.pillar_lights.append(
            ((x + int(math.cos(a) * (r + 4)), y + int(math.sin(a) * (r + 4))),
             rng_phase(scene)))
    # cable conduit snaking to the nearest wall + junction box
    l, t, rr, b = scene.spec.play
    dists = {"top": y - t, "bottom": b - y, "left": x - l, "right": rr - x}
    side = "top"
    best = dists["top"]
    for name in ("bottom", "left", "right"):
        if dists[name] < best:
            best = dists[name]
            side = name
    jx = x + rng.uniform(-30, 30)
    if side == "top":
        end = (jx, t - 14)
    elif side == "bottom":
        end = (jx, b + 14)
    elif side == "left":
        end = (l - 14, y + rng.uniform(-30, 30))
    else:
        end = (rr + 14, y + rng.uniform(-30, 30))
    dx, dy = end[0] - x, end[1] - y
    d = math.hypot(dx, dy) or 1.0
    edge = (x + dx / d * r, y + dy / d * r)
    start = (x + dx * 0.25, y + dy * 0.25)
    mid = ((start[0] + end[0]) / 2 + rng.uniform(-12, 12),
           (start[1] + end[1]) / 2 + rng.uniform(-8, 8))
    pts = [(int(a), int(bb)) for a, bb in (edge, start, mid, end)]
    pygame.draw.lines(s, (15, 17, 21), False, pts, 2)
    pygame.draw.lines(s, (34, 38, 44), False, pts, 1)
    junction_box(s, end, scene)


# --- The Scene ----------------------------------------------------------------

class Scene:
    """Bakes the static room once; draws dynamics per frame."""

    def __init__(self, spec):
        self.spec = spec
        self.rng = random.Random(spec.seed ^ 0x9E3779B1)
        self._static = None
        self._glows = {}         # pre-rendered radial glow surfaces
        self.pillar_lights = []   # ((x, y), phase)
        self.beacons = []         # ((x, y), phase)
        self.box_blinkers = []    # ((x, y), phase)
        self.vents = []           # steam vent positions
        self.cables = []          # (p1, p2, sag, phase)
        self.props = []           # generated edge clutter (PropSpec list)
        self.road_scenes = []     # road vignettes (PropSpec list)

    def bake(self):
        spec = self.spec
        s = pygame.Surface((spec.width, spec.height))
        s.fill((12, 15, 20))
        l, t, r, b = spec.play
        wall = int(spec.wall)
        rng = self.rng

        # (1) perimeter bands + corner modules
        wall_band(s, (0, 0, spec.width, wall), True, rng)
        wall_band(s, (0, spec.height - wall, spec.width, wall), True, rng)
        wall_band(s, (0, 0, wall, spec.height), False, rng)
        wall_band(s, (spec.width - wall, 0, wall, spec.height), False, rng)
        for cx, cy in ((0, 0), (spec.width - 44, 0), (0, spec.height - 44),
                       (spec.width - 44, spec.height - 44)):
            corner_module(s, (cx, cy, 44, 44), rng)

        # (2) street: asphalt, curbs, gutters, markings
        play = (l, t, r, b)
        asphalt_base(s, (int(l), int(t), int(r - l), int(b - t)), rng)
        dy0, dy1 = spec.door[1], spec.door[2]
        curb_ring(s, play, rng, door_y=(dy0, dy1))
        gutter_grates(s, play, rng)
        lane_markings(s, play, rng)
        crosswalk(s, play, rng)
        for pos, rad in (((250, 170), 15), ((640, 560), 16), ((1030, 210), 13),
                         ((480, 610), 14)):
            manhole(s, pos, rad, rng)
        for pos, neon in (((210, 300), theme.NEON_PINK),
                          ((520, 150), theme.NEON_PINK),
                          ((880, 300), theme.NEON_CYAN),
                          ((300, 600), theme.VIOLET),
                          ((770, 610), theme.NEON_PINK),
                          ((1100, 470), theme.NEON_CYAN),
                          ((660, 120), theme.NEON_PINK)):
            puddle(s, pos, rng, neon)
        floor_decals(s, play, rng)
        # street wear on its own stream: the shared decoration rng is left
        # untouched so the reviewed baseline decoration stays identical
        floor_detail(s, play, random.Random(spec.seed ^ 0x1D3B3B3B))
        # road-level storytelling on its own stream (centre included, all
        # flat/walkable so the fight space stays readable)
        road_story(s, play, random.Random(spec.seed ^ 0x5EEDC0DE))
        for vx, vy in ((250, 630), (1010, 590), (170, 330)):
            self._vent_grate(s, (vx, vy))
            self.vents.append((vx, vy))

        # (3) top band storefronts
        awning(s, (98, 0, 164, 7), (140, 52, 44), (92, 36, 32), rng)
        noodle_stall(s, (100, 6, 160, 28), rng, self)
        cafe_set(s, (285, 8, 90, 26), rng)
        neon_sign(s, (410, 2, 110, 24), "ホテル", theme.NEON_PINK, size=17)
        neon_sign(s, (430, 26, 90, 12), "空きPOD", theme.NEON_CYAN, size=9)
        tube_canopy(s, (560, 4, 170, 32),
                    (theme.NEON_MAGENTA, theme.NEON_CYAN))
        ac_unit(s, (760, 8, 28, 20))
        dumpster(s, (810, 8, 52, 24))
        vehicle(s, (900, 4, 130, 30), rng)
        crate_stack(s, (1060, 10, 44, 22), rng)
        cone(s, (1130, 16), self)
        cone(s, (1148, 26), self, beacon=True)
        coolant_barrel(s, (1190, 18), self)
        pipes(s, (620, 32, 120, 5), horizontal=True)

        # (4) left band
        neon_sign(s, (8, 90, 24, 84), "バー", theme.NEON_PINK, size=15,
                  vertical=True)
        tube_canopy(s, (12, 210, 16, 64), (theme.NEON_PINK,), horizontal=False)
        ac_unit(s, (8, 306, 24, 20))
        pipes(s, (26, 350, 8, 80), horizontal=False)
        crate_stack(s, (6, 452, 30, 34), rng)
        cone(s, (14, 524), self)
        cone(s, (28, 548), self, beacon=True)
        corner_module(s, (6, 584, 28, 40), rng)
        coolant_barrel(s, (16, 644), self)

        # (5) right band (door keep-out) + exit gate frame
        tube_canopy(s, (1250, 110, 14, 160),
                    (theme.NEON_CYAN, theme.VIOLET, theme.NEON_PINK),
                    horizontal=False)
        neon_sign(s, (1246, 288, 30, 13), "出口", theme.NEON_CYAN, size=9)
        self._door_frame(s)
        neon_sign(s, (1246, 418, 30, 13), "出口", theme.NEON_CYAN, size=9)
        tube_canopy(s, (1250, 444, 14, 150),
                    (theme.NEON_PINK, theme.NEON_CYAN), horizontal=False)
        ac_unit(s, (1248, 612, 26, 20))
        jersey_barrier(s, (1248, 644, 16, 34), self, vertical=True)

        # (6) bottom band (behind the semi-transparent HUD bar)
        awning(s, (296, 681, 34, 5), (96, 62, 128), (62, 40, 86), rng)
        kiosk(s, (300, 686, 26, 26), self)
        cafe_set(s, (420, 688, 80, 24), rng)
        tube_canopy(s, (560, 694, 200, 10), (theme.NEON_PINK,))
        crate_stack(s, (820, 688, 44, 22), rng)
        coolant_barrel(s, (896, 698), self)
        ac_unit(s, (950, 688, 26, 20))
        dumpster(s, (1060, 686, 52, 24))
        cone(s, (1160, 694), self)
        cone(s, (1180, 702), self, beacon=True)

        # (6b) procedural edge clutter: seed-driven environmental props
        # lining the perimeter ring and corners. Decorative in this frozen
        # room (see systems/props.py); placement reads only the RoomSpec, so
        # a generated room gets a different edge layout from the same kit.
        self.props = generate_props(spec, random.Random(spec.seed ^ 0x9E3779B9))
        draw_props(s, self.props, rng)

        # (6c) road-level vignettes on the road itself: wrecked cars, tyre
        # piles, roadwork. A dedicated rng stream (placement + art) so the
        # shared decoration rng — and the pillars/cables drawn after — stay
        # identical to the reviewed baseline.
        road_rng = random.Random(spec.seed ^ 0x5C0BAD5E)
        self.road_scenes = generate_road_scenes(spec, road_rng)
        draw_props(s, self.road_scenes, road_rng)

        # (7) heavy circular cover: the four config pillars
        for px, py, pr in spec.pillars:
            pillar_cover(s, (px, py), pr, rng, self)

        # (8) sagging corner power cables (sway is drawn per frame)
        self.cables = [
            ((26, 16), (300, 10), 9, 0.0),
            ((1254, 16), (980, 10), 9, 1.7),
            ((14, 120), (10, 320), 7, 0.9),
            ((1266, 470), (1270, 620), 7, 2.4),
        ]
        for p1, p2, _sag, _ph in self.cables:
            cable_anchor(s, p1)
            cable_anchor(s, p2)

        self._static = s
        return s

    def _vent_grate(self, s, pos):
        x, y = int(pos[0]), int(pos[1])
        pygame.draw.rect(s, theme.GUTTER, (x - 8, y - 5, 16, 10))
        pygame.draw.rect(s, (38, 43, 49), (x - 8, y - 5, 16, 10), 1)
        for k in range(3):
            pygame.draw.line(s, (46, 52, 58), (x - 5 + k * 5, y - 3),
                             (x - 5 + k * 5, y + 3), 1)

    def _door_frame(self, s):
        """Recessed armored doorway around the gate gap (static part)."""
        spec = self.spec
        x = int(spec.play[2])
        y0, y1 = int(spec.door[1]), int(spec.door[2])
        frame = pygame.Rect(x - 2, y0 - 6, spec.width - x + 2,
                            (y1 - y0) + 12)
        theme.bevel(s, frame, (30, 35, 42))
        theme.rivets(s, frame, inset=5, step=18)
        recess = pygame.Rect(x + 4, y0, spec.width - x - 8, y1 - y0)
        pygame.draw.rect(s, (14, 17, 22), recess)
        pygame.draw.rect(s, (44, 50, 57), recess, 1)
        # hazard chevrons on the frame lips
        for i in range(4):
            pygame.draw.rect(s, theme.GOLD_BRIGHT, (x + 2 + i * 7, y0 - 5, 4, 3))
            pygame.draw.rect(s, theme.GOLD_BRIGHT, (x + 2 + i * 7, y1 + 2, 4, 3))

    # --- per-frame ---------------------------------------------------------

    def draw_static(self, surf, ox, oy):
        if self._static is None:
            self.bake()
        surf.blit(self._static, (ox, oy))

    def draw_dynamic(self, surf, ox, oy, t, door):
        """Pulsing lights, beacons, and the exit-gate energy barrier."""
        # pillar curb lights
        for (px, py), phase in self.pillar_lights:
            k = 0.55 + 0.45 * math.sin(t * 2.4 + phase)
            pygame.draw.circle(surf, theme.AMBER, (px + ox, py + oy), 2)
            pygame.draw.circle(surf, theme.dim(theme.AMBER, 0.25 * k),
                               (px + ox, py + oy), 4, 1)
        # barrier beacons blink amber
        for (bx, by), phase in self.beacons:
            on = math.sin(t * 3.1 + phase) > -0.2
            if on:
                pygame.draw.circle(surf, theme.ORANGE, (bx + ox, by + oy), 2)
                pygame.draw.circle(surf, theme.dim(theme.ORANGE, 0.3),
                                   (bx + ox, by + oy), 4, 1)
            else:
                pygame.draw.circle(surf, theme.dim(theme.ORANGE, 0.2),
                                   (bx + ox, by + oy), 1)
        # junction box blinkers
        for (bx, by), phase in self.box_blinkers:
            if math.sin(t * 1.9 + phase) > 0:
                pygame.draw.circle(surf, (255, 70, 60), (bx + ox, by + oy), 1)
        self._draw_gate(surf, ox, oy, t, door)

    def _glow_surface(self, color):
        """Pre-rendered soft radial glow (SRCALPHA). A flat ellipse would
        read as a blob on the textured asphalt; the gradient has soft
        edges, and the per-frame pulse is a global set_alpha. The peak is
        bright enough to read as light spilling on dark asphalt, not a
        discolored patch."""
        surf = self._glows.get(color)
        if surf is None:
            size = 180
            half = size // 2
            surf = pygame.Surface((size, size), pygame.SRCALPHA)
            for r in range(half, 0, -3):
                k = 1.0 - r / half
                a = int(52 * (k ** 1.6))
                if a <= 0:
                    continue
                pygame.draw.circle(surf, (*color, a), (half, half), r)
            self._glows[color] = surf
        return surf

    def _draw_gate(self, surf, ox, oy, t, door):
        spec = self.spec
        x = int(spec.play[2])
        y0, y1 = int(spec.door[1]), int(spec.door[2])
        gap = y1 - y0
        rx, ry = x + 4 + ox, y0 + oy
        rw = spec.width - x - 8

        def spill(color, alpha):
            """Soft light pool across the crosswalk, cropped at the wall
            face so it never bleeds onto the band or HUD."""
            g = self._glow_surface(color)
            g.set_alpha(max(0, min(255, int(alpha))))
            cx = x + 2 + ox
            cy = (y0 + y1) // 2 + oy
            left = cx - g.get_width() // 2
            top = cy - g.get_height() // 2
            area_w = min(g.get_width(), int(spec.play[2]) + ox - left)
            if area_w > 0:
                surf.blit(g, (left, top),
                          pygame.Rect(0, 0, area_w, g.get_height()))
            g.set_alpha(255)

        if not door.open:
            # pulsing crimson laser-grid barrier (#FF3636)
            k = 0.62 + 0.38 * math.sin(t * 3.6)
            spill(theme.LASER_RED, 100 + 140 * k)
            pygame.draw.rect(surf, (34, 10, 12), (rx, ry, rw, gap))
            grid = theme.mix((60, 14, 16), theme.LASER_RED, k)
            for gy in range(ry + 3, ry + gap - 1, 8):
                pygame.draw.line(surf, grid, (rx + 1, gy), (rx + rw - 1, gy), 1)
            for gx in range(rx + 4, rx + rw - 2, 8):
                pygame.draw.line(surf, theme.dim(grid, 0.55),
                                 (gx, ry + 2), (gx, ry + gap - 2), 1)
            pygame.draw.rect(surf, theme.dim(theme.LASER_RED, 0.35 * k),
                             (rx - 1, ry - 1, rw + 2, gap + 2), 2)
        else:
            # switches off / green when the room clears
            h = int(gap * (1.0 - door.anim))
            band = (gap - h) // 2
            bright = (255, 214, 150)
            if band > 0:  # warm light in the revealed part
                spill(bright, 190)
                warm = (150, 112, 60)
                pygame.draw.rect(surf, warm, (rx, ry, rw, band))
                pygame.draw.rect(surf, warm, (rx, ry + gap - band, rw, band))
                pygame.draw.line(surf, bright, (rx, ry + band - 1),
                                 (rx + rw, ry + band - 1), 1)
                pygame.draw.line(surf, bright, (rx, ry + gap - band),
                                 (rx + rw, ry + gap - band), 1)
            if h > 0:  # remaining green energy slab
                cy = ry + gap // 2
                slab = pygame.Rect(rx, cy - h // 2, rw, h)
                pygame.draw.rect(surf, (24, 54, 38), slab)
                pygame.draw.rect(surf, (96, 224, 148), slab, 2)
                pygame.draw.rect(surf, theme.dim((96, 224, 148), 0.4),
                                 (slab.x - 1, slab.y - 1, slab.w + 2,
                                  slab.h + 2), 1)
            else:
                pygame.draw.rect(surf, (140, 105, 55), (rx, ry, rw, gap))
                pygame.draw.rect(surf, (96, 224, 148), (rx - 1, ry - 1,
                                                        rw + 2, gap + 2), 2)