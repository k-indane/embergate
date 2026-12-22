"""Run dungeon generation: the room graph and every room's RoomSpec.

Plan contract (docs/PLAN_FULL_GAME.md §2): nodes live on a small grid
(5x5); a biased random walk from the start cell carves the room tree
(connected by construction); occasional side-branch edges give rooms
multiple doors. Start = first cell, end = BFS-farthest cell (the boss
room). Each edge becomes a door pair sharing one wall fraction
(0.30-0.70) so both rooms' gaps sit at the same point along their wall.

Long-run structure (REQUIREMENTS.md addendum, 2026-12-21): a run is
~20 rooms. Every room carries a display number (1-based, ordered by BFS
distance from start so depth reads as progression; the boss room is
forced to the final number) and a kind:

- ``start``      room 1 — the proven duel (combat waves)
- ``combat``     the bulk of the run
- ``shop``       supply posts at ~35% / ~70% / ~95% of the run — rooms
                 7 / 14 / 19 of 20. No waves; the merchant trades coins.
- ``gatekeeper`` the midpoint room — a scaled-down Warden
- ``boss``       the final room — the Emberwright (cutscene + fight)

Every room is fully procedural: size (variance slider), theme (four
palettes, consecutive rooms avoid repeats), obstacles (density slider,
rejection placement with keep-outs, flood-fill validated), spawn
points (near walls/corners, away from doors and the entry), and the
decoration density passthrough.

Determinism: every stream derives from (run seed, node index) — the
game RNG is never touched, so baking a room can never drift the sim.
"""

import math
import random
from dataclasses import dataclass, field

from . import config
from .systems.scene import RoomSpec
from .world import Door

GRID_W, GRID_H = 5, 5
MAX_ROOMS = GRID_W * GRID_H - 1   # 24: the walk always leaves headroom
DOOR_GAP = 96.0            # demo door width
DOOR_CORNER_MARGIN = 60.0  # gap centre stays this far from room corners
SIDE_BRANCH_P = 0.30       # extra-edge probability per candidate pair
MAX_DOORS = 4

# Supply-post placement (fractions of the run length). Of a 20-room
# run: rooms 7 / 14 / 19. The gatekeeper guards the midpoint (n/2).
SHOP_FRACTIONS = (0.35, 0.70, 0.95)

OPP = {"top": "bottom", "bottom": "top",
       "left": "right", "right": "left"}
DIRS = {"right": (1, 0), "left": (-1, 0),
        "top": (0, -1), "bottom": (0, 1)}

# Theme identity: palette name + sector stencil prefix.
THEME_PREFIX = {"street": "SEC", "market": "MKT",
                "transit": "TRN", "foundry": "FND"}
THEME_ORDER = ("street", "market", "transit", "foundry")

WALL = int(config.WALL_THICKNESS)
MIN_PLAY_W, MIN_PLAY_H = 880, 500   # plan minimum fight area

# Keep-out radii (px) used by obstacle/spawn placement.
CENTER_KEEP_OUT = 100.0    # the rune ring (r=90) stays fully approachable
SPAWN_KEEP_OUT = 56.0     # clear ground around every spawn point
DOOR_ZONE_DEPTH = 130.0   # approach depth kept clear in front of doors
DOOR_ZONE_PAD = 48.0      # gap +/- pad for the approach zone
PLAYER_R = config.PLAYER_RADIUS   # flood-fill clearance radius


@dataclass
class RoomNode:
    """One room in the run graph."""
    index: int
    gx: int
    gy: int
    spec: RoomSpec
    # side -> neighbour index (tree or side-branch edges alike)
    neighbors: dict = field(default_factory=dict)
    # room kind: start | combat | shop | gatekeeper | boss
    kind: str = "combat"
    # 1-based display number (start = 1, boss = the run length)
    number: int = 0


@dataclass
class Dungeon:
    """The whole run: nodes, start, boss room, and the entry-side map."""
    seed: int
    nodes: list
    start: int
    end: int
    # index -> (parent index, side facing the parent) over the tree
    tree_parent: dict = field(default_factory=dict)

    def node(self, index):
        return self.nodes[index]

    def kind(self, index):
        """The room kind of one node ('combat' when unset)."""
        return getattr(self.nodes[index], "kind", "combat")

    def number(self, index):
        """The 1-based display number of one node."""
        return self.nodes[index].number

    def entry_side(self, index):
        """The wall side the player enters `index` from (None for start)."""
        parent = self.tree_parent.get(index)
        return None if parent is None else parent[1]

    def door_side_to(self, index, neighbour):
        for side, nb in self.nodes[index].neighbors.items():
            if nb == neighbour:
                return side
        return None


# --- map graph ---------------------------------------------------------------

def _random_walk(rng, n_rooms):
    """Biased random walk carving a tree of `n_rooms` cells.

    Returns (start_cell, visited list, parent map cell -> (from_cell,
    side), edge list (cell_a, side, cell_b)). Connectivity is by
    construction: every new cell is adjacent to the walked set.
    """
    start = (rng.randrange(GRID_W), rng.randrange(GRID_H))
    visited = [start]
    vset = {start}
    parent = {}
    edges = []          # (cell, side, neighbour) — side from cell's view
    current = start
    last_side = None
    while len(visited) < n_rooms:
        cands = []
        for dname, (dx, dy) in DIRS.items():
            nb = (current[0] + dx, current[1] + dy)
            if (0 <= nb[0] < GRID_W and 0 <= nb[1] < GRID_H
                    and nb not in vset):
                cands.append((nb, dname))
        if not cands:
            # Stuck: hop to any visited cell with an unvisited neighbour.
            options = []
            for cell in visited:
                for dname, (dx, dy) in DIRS.items():
                    nb = (cell[0] + dx, cell[1] + dy)
                    if (0 <= nb[0] < GRID_W and 0 <= nb[1] < GRID_H
                            and nb not in vset):
                        options.append((cell, dname, nb))
            if not options:
                break  # grid exhausted (impossible: 25 cells >= 24 rooms)
            current, last_side, nb = rng.choice(options)
        else:
            straight = [c for c in cands if c[1] == last_side]
            if straight and rng.random() < 0.55:
                nb, last_side = rng.choice(straight)
            else:
                nb, last_side = rng.choice(cands)
        parent[nb] = (current, last_side)
        edges.append((current, last_side, nb))
        visited.append(nb)
        vset.add(nb)
        current = nb
    return start, visited, parent, edges


def _side_branches(rng, visited, edges, max_extra=None, forbidden=()):
    """Add side-branch/loop edges between grid-adjacent visited cells
    that the tree did not connect (plan §2: some rooms get 2-4 doors).

    `max_extra` caps the total added edges (long runs stay tree-like so
    progression reads); `forbidden` cells never take a side-branch door
    — the boss room is a dead-end destination, never a shortcut target."""
    tree_pairs = set()
    for (cell, _side, nb) in edges:
        tree_pairs.add((cell, nb))
        tree_pairs.add((nb, cell))
    vset = set(visited)
    out = []
    degree = {}
    for (cell, side, nb) in edges:
        degree[cell] = degree.get(cell, 0) + 1
        degree[nb] = degree.get(nb, 0) + 1
    added = 0
    for cell in visited:
        for dname, (dx, dy) in DIRS.items():
            nb = (cell[0] + dx, cell[1] + dy)
            if nb not in vset or (cell, nb) in tree_pairs:
                continue
            if cell in forbidden or nb in forbidden:
                continue
            if degree.get(cell, 0) >= MAX_DOORS or degree.get(nb, 0) >= MAX_DOORS:
                continue
            if max_extra is not None and added >= max_extra:
                return out
            if rng.random() < SIDE_BRANCH_P:
                out.append((cell, dname, nb))
                added += 1
                degree[cell] = degree.get(cell, 0) + 1
                degree[nb] = degree.get(nb, 0) + 1
    return out


def _build_graph(rng, n_rooms):
    """Full graph: cells, tree, side branches, start/end.

    Long runs stay tree-like: side branches are capped (max(2, n//6)
    extra edges) and the tentative boss cell is forbidden as an
    endpoint, so the final gate is reachable only through the tree.
    """
    start, visited, parent, edges = _random_walk(rng, n_rooms)
    # Tentative boss cell (tree-only BFS) so side branches never touch it.
    adj0 = {}
    for (cell, _side, nb) in edges:
        adj0.setdefault(cell, []).append(nb)
        adj0.setdefault(nb, []).append(cell)
    dist0 = _bfs_dist(adj0, start, n_rooms)
    tentative_end = max(dist0, key=lambda c: dist0[c])
    max_extra = max(2, n_rooms // 6)
    edges.extend(_side_branches(rng, visited, edges, max_extra=max_extra,
                                forbidden=(tentative_end,)))
    # Airtight dead end: if the full-graph boss differs from the
    # tentative one, drop any side-branch edge touching it — the final
    # room keeps exactly its tree door.
    tree_set = set()
    for c, (fc, _s) in parent.items():
        tree_set.add((fc, c))
        tree_set.add((c, fc))
    # BFS-farthest cell over the FULL graph = boss room (plan §2).
    adj = {}
    for (cell, _side, nb) in edges:
        adj.setdefault(cell, []).append(nb)
        adj.setdefault(nb, []).append(cell)
    dist = {start: 0}
    queue = [start]
    while queue:
        cur = queue.pop(0)
        for nb in adj.get(cur, ()):
            if nb not in dist:
                dist[nb] = dist[cur] + 1
                queue.append(nb)
    end = max(dist, key=lambda c: dist[c])
    if end != tentative_end:
        edges = [e for e in edges
                 if not ((e[0] == end or e[2] == end)
                         and (e[0], e[2]) not in tree_set)]
        adj = {}
        for (cell, _side, nb) in edges:
            adj.setdefault(cell, []).append(nb)
            adj.setdefault(nb, []).append(cell)
        dist = {start: 0}
        queue = [start]
        while queue:
            cur = queue.pop(0)
            for nb in adj.get(cur, ()):
                if nb not in dist:
                    dist[nb] = dist[cur] + 1
                    queue.append(nb)
        end = max(dist, key=lambda c: dist[c])
    return start, end, parent, edges, adj, visited


# --- per-room generation ------------------------------------------------------

def _node_rng(master_seed, index, salt):
    """Independent stream per (node, purpose): (seed, index)-derived."""
    h = (master_seed * 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
    h ^= (index + 1) * 0xBF58476D1CE4E5B9
    h ^= (salt + 1) * 0x94D049BB133111EB
    h &= 0xFFFFFFFFFFFFFFFF
    return random.Random(h)


def _room_size(rng, settings):
    var = float(settings.room_size_variance)
    width = int(round(config.WINDOW_WIDTH
                      - rng.uniform(0.0, 240.0) * var))
    height = int(round(config.WINDOW_HEIGHT
                       - rng.uniform(0.0, 140.0) * var))
    width = max(width, MIN_PLAY_W + 2 * WALL)
    height = max(height, MIN_PLAY_H + 2 * WALL)
    return width, height


def _pick_theme(rng, prev_theme):
    theme = rng.choice(THEME_ORDER)
    if prev_theme is not None and theme == prev_theme:
        # Consecutive rooms avoid the same theme when possible.
        i = THEME_ORDER.index(theme)
        theme = THEME_ORDER[(i + rng.randint(1, len(THEME_ORDER) - 1))
                            % len(THEME_ORDER)]
    return theme


def _door_zones(spec):
    """Approach rects (x0, y0, x1, y1) in front of every door."""
    rx, ry = spec.origin
    rw, rh = spec.width, spec.height
    l, t, r, b = spec.play
    zones = []
    for d in spec.doors:
        g0, g1 = d.gap0 - DOOR_ZONE_PAD, d.gap1 + DOOR_ZONE_PAD
        if d.side == "right":
            zones.append((r - DOOR_ZONE_DEPTH, g0, r + 1, g1))
        elif d.side == "left":
            zones.append((l - 1, g0, l + DOOR_ZONE_DEPTH, g1))
        elif d.side == "top":
            zones.append((g0, t - 1, g1, t + DOOR_ZONE_DEPTH))
        else:
            zones.append((g0, b - DOOR_ZONE_DEPTH, g1, b + 1))
    return zones


def _door_mouth(spec, door):
    """A point DOOR_ZONE_DEPTH/2 inside the room at the door centre."""
    l, t, r, b = spec.play
    depth = DOOR_ZONE_DEPTH * 0.5
    if door.side == "right":
        return (r - depth, door.center)
    if door.side == "left":
        return (l + depth, door.center)
    if door.side == "top":
        return (door.center, t + depth)
    return (door.center, b - depth)


def _place_obstacles(rng, spec, keep_outs):
    """Rejection-place circles + rects under density, then flood-fill
    validate; blocking obstacles are removed until the room is open."""
    density = float(getattr(keep_outs["settings"], "obstacle_density", 0.55))
    l, t, r, b = spec.play
    zones = keep_outs["zones"]
    spawns = keep_outs["spawns"]
    cx, cy = ((l + r) / 2.0, (t + b) / 2.0)

    def zone_hit(x, y, pad):
        for z0, zy0, z1, zy1 in zones:
            if z0 - pad <= x <= z1 + pad and zy0 - pad <= y <= zy1 + pad:
                return True
        return False

    def spawn_hit(x, y, pad):
        return any(math.hypot(x - sx, y - sy) < SPAWN_KEEP_OUT + pad
                   for sx, sy in spawns)

    circles = []
    n_circ = int(round(density * rng.uniform(3.0, 6.0)))
    for _ in range(n_circ):
        for _attempt in range(80):
            rad = rng.uniform(18.0, 30.0)
            x = rng.uniform(l + rad + 12.0, r - rad - 12.0)
            y = rng.uniform(t + rad + 12.0, b - rad - 12.0)
            if math.hypot(x - cx, y - cy) < CENTER_KEEP_OUT + rad:
                continue
            if zone_hit(x, y, rad) or spawn_hit(x, y, rad):
                continue
            if any(math.hypot(x - ox, y - oy) < rad + orad + 46.0
                   for ox, oy, orad in circles):
                continue
            circles.append((x, y, rad))
            break

    rects = []
    n_rect = int(round(density * rng.uniform(1.0, 3.0)))
    for _ in range(n_rect):
        for _attempt in range(80):
            if rng.random() < 0.5:
                w, h = rng.uniform(70.0, 130.0), rng.uniform(36.0, 60.0)
            else:
                w, h = rng.uniform(36.0, 60.0), rng.uniform(70.0, 130.0)
            x0 = rng.uniform(l + 14.0, r - w - 14.0)
            y0 = rng.uniform(t + 14.0, b - h - 14.0)
            x1, y1 = x0 + w, y0 + h
            mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            half = math.hypot(w, h) / 2.0
            # The rect's nearest corner must stay outside the rune ring
            # (centre keep-out = ring radius + half-diagonal).
            if math.hypot(mx - cx, my - cy) < CENTER_KEEP_OUT + 10.0 + half:
                continue
            if (zone_hit(x0, y0, 0) or zone_hit(x1, y1, 0)
                    or zone_hit(mx, my, 0)):
                continue
            if spawn_hit(mx, my, half * 0.6):
                continue
            if any(math.hypot(mx - ox, my - oy) < half + orad + 40.0
                   for ox, oy, orad in circles):
                continue
            if any(_rects_overlap_expanded((x0, y0, x1, y1), rc, 36.0)
                   for rc in rects):
                continue
            rects.append((x0, y0, x1, y1))
            break

    # Flood-fill validation: every door mouth, spawn point and the centre
    # must be reachable from the entry mouth. Remove blockers until valid.
    reach = [_door_mouth(spec, d) for d in spec.doors]
    reach.extend(spawns)
    reach.append((cx, cy))
    while not _flood_valid(spec, circles, rects, reach):
        removed = False
        if circles:
            circles.pop(rng.randrange(len(circles)))
            removed = True
        if rects:
            rects.pop(rng.randrange(len(rects)))
            removed = True
        if not removed:
            break
    return tuple(circles), tuple(rects)


def _rects_overlap_expanded(a, b, pad):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return not (ax1 + pad <= bx0 or bx1 + pad <= ax0
                or ay1 + pad <= by0 or by1 + pad <= ay0)


def _flood_valid(spec, circles, rects, reach_points):
    """Coarse-grid flood fill: all reach points mutually connected.

    Blocked cells are obstacles grown by PLAYER_RADIUS (the clearance a
    moving body needs). 24 px cells keep the check cheap; the grid is
    over the play rect only.
    """
    l, t, r, b = spec.play
    cell = 24.0
    gw = max(1, int((r - l) / cell))
    gh = max(1, int((b - t) / cell))

    def blocked(gx, gy):
        px = l + (gx + 0.5) * cell
        py = t + (gy + 0.5) * cell
        for cx, cy, cr in circles:
            if math.hypot(px - cx, py - cy) < cr + PLAYER_R:
                return True
        for x0, y0, x1, y1 in rects:
            if (x0 - PLAYER_R <= px <= x1 + PLAYER_R
                    and y0 - PLAYER_R <= py <= y1 + PLAYER_R):
                return True
        return False

    def grid_point(pt):
        gx = int((pt[0] - l) / cell)
        gy = int((pt[1] - t) / cell)
        return (max(0, min(gw - 1, gx)), max(0, min(gh - 1, gy)))

    start = grid_point(reach_points[0])
    if blocked(*start):
        return False
    seen = {start}
    queue = [start]
    while queue:
        gx, gy = queue.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = gx + dx, gy + dy
            if 0 <= nx < gw and 0 <= ny < gh and (nx, ny) not in seen \
                    and not blocked(nx, ny):
                seen.add((nx, ny))
                queue.append((nx, ny))
    return all(grid_point(pt) in seen for pt in reach_points)


def _spawn_points(rng, spec, keep_outs):
    """4-6 spawn sites near walls/corners, clear of doors and the entry.

    Separation relaxes 170 -> 120 -> 80 px; if the room is still short
    of four, the remaining slots fill in with separation waived (door
    approaches and bounds always hold), so the count contract never
    depends on room luck.
    """
    l, t, r, b = spec.play
    inset = 100.0
    mid_x, mid_y = (l + r) / 2.0, (t + b) / 2.0
    slots = [
        (l + inset, t + inset), (mid_x, t + inset * 0.8),
        (r - inset, t + inset), (r - inset * 0.8, mid_y),
        (r - inset, b - inset), (mid_x, b - inset * 0.8),
        (l + inset, b - inset), (l + inset * 0.8, mid_y),
    ]
    zones = keep_outs["zones"]
    rng.shuffle(slots)
    points = []
    n_target = rng.randint(4, 6)

    def zone_hit(x, y):
        return any(z0 - 26.0 <= x <= z1 + 26.0
                   and zy0 - 26.0 <= y <= zy1 + 26.0
                   for z0, zy0, z1, zy1 in zones)

    for min_sep in (170.0, 120.0, 80.0):  # relax separation if crowded
        for (sx, sy) in slots:
            if len(points) >= n_target:
                break
            x = sx + rng.uniform(-22.0, 22.0)
            y = sy + rng.uniform(-22.0, 22.0)
            x = max(l + 40.0, min(r - 40.0, x))
            y = max(t + 40.0, min(b - 40.0, y))
            if zone_hit(x, y):
                continue
            if any(math.hypot(x - px, y - py) < min_sep for px, py in points):
                continue
            points.append((x, y))
        if len(points) >= 4:
            break
    if len(points) < 4:
        # Last resort: fill remaining slots, separation waived.
        for (sx, sy) in slots:
            if len(points) >= 4:
                break
            x = max(l + 40.0, min(r - 40.0, sx))
            y = max(t + 40.0, min(b - 40.0, sy))
            if zone_hit(x, y):
                continue
            if any(math.hypot(x - px, y - py) < 40.0
                   for px, py in points):
                continue
            points.append((x, y))
    return tuple(points)


def _make_doors(spec_width, spec_height, rx, ry, edge_fracs, sides):
    """Door objects for one room. `sides` pairs each side with the edge's
    shared wall fraction; gaps sit at the fraction along the wall, clamped
    clear of the corner modules."""
    doors = []
    for side, fr in zip(sides, edge_fracs):
        if side in ("left", "right"):
            span = spec_height
            center = ry + fr * span
            lo = ry + DOOR_CORNER_MARGIN + DOOR_GAP / 2.0
            hi = ry + spec_height - DOOR_CORNER_MARGIN - DOOR_GAP / 2.0
            center = max(lo, min(hi, center))
            doors.append(Door(side, center - DOOR_GAP / 2.0,
                              center + DOOR_GAP / 2.0))
        else:
            span = spec_width
            center = rx + fr * span
            lo = rx + DOOR_CORNER_MARGIN + DOOR_GAP / 2.0
            hi = rx + spec_width - DOOR_CORNER_MARGIN - DOOR_GAP / 2.0
            center = max(lo, min(hi, center))
            doors.append(Door(side, center - DOOR_GAP / 2.0,
                              center + DOOR_GAP / 2.0))
    return doors


def _bfs_dist(adj, start, n_rooms):
    """BFS distance from start over the full graph (tree + side edges)."""
    dist = {start: 0}
    queue = [start]
    while queue:
        cur = queue.pop(0)
        for nb in adj.get(cur, ()):
            if nb not in dist:
                dist[nb] = dist[cur] + 1
                queue.append(nb)
    return dist


def _assign_labels(n_rooms, start, end, dist):
    """Display numbers + per-room kinds (dungeon addendum, 2026-12-21).

    Numbers order rooms by BFS distance from start (visit index breaks
    ties) so depth reads as progression; the boss room is forced to the
    final number. Supply posts sit at SHOP_FRACTIONS of the run (rooms
    7/14/19 of 20); the gatekeeper guards the midpoint when that slot
    is free. Pure function of the graph — no RNG.
    """
    order = sorted(range(n_rooms), key=lambda i: (dist[i], i))
    numbers = {i: pos + 1 for pos, i in enumerate(order)}
    last = order[-1]
    if last != end:
        # The boss room always carries the final number.
        numbers[last], numbers[end] = numbers[end], numbers[last]
    num_to_idx = {v: k for k, v in numbers.items()}

    kinds = {i: "combat" for i in range(n_rooms)}
    kinds[start] = "start"
    kinds[end] = "boss"
    shop_nums = set()
    for f in SHOP_FRACTIONS:
        num = int(f * n_rooms + 0.5)          # round half up
        # Clamp into [2, n-1]: never the start (1) or the boss (n).
        num = max(2, min(n_rooms - 1, num))
        shop_nums.add(num)
    for num in shop_nums:
        idx = num_to_idx.get(num)
        if idx is not None and kinds[idx] == "combat":
            kinds[idx] = "shop"
    mid = max(2, min(n_rooms - 1, int(n_rooms / 2.0 + 0.5)))
    mid_idx = num_to_idx.get(mid)
    if mid_idx is not None and kinds[mid_idx] == "combat":
        kinds[mid_idx] = "gatekeeper"
    return numbers, kinds


# --- public entry point -------------------------------------------------------

def generate_dungeon(seed, settings):
    """Build the whole run: graph + one RoomSpec per room.

    Deterministic in (seed, settings). Room 0 is the start; the last
    room (BFS-farthest) is the boss room. Returns a Dungeon.
    """
    master = int(seed) & 0xFFFFFFFF
    rng = _node_rng(master, -1, 0)   # graph-level stream
    n_rooms = max(4, min(MAX_ROOMS, int(settings.rooms)))
    start, end, parent, edges, adj, visited = _build_graph(rng, n_rooms)
    # Index cells in visit order: start first, then walk order.
    cell_to_index = {cell: i for i, cell in enumerate(visited)}

    # Edge fractions (shared by both rooms of an edge), keyed by pair.
    fracs = {}
    for (cell, side, nb) in edges:
        key = (min(cell, nb), max(cell, nb))
        if key not in fracs:
            fracs[key] = rng.uniform(0.30, 0.70)

    # Per-room side -> fraction map.
    side_fracs = {i: {} for i in range(len(visited))}
    for (cell, side, nb) in edges:
        ia, ib = cell_to_index[cell], cell_to_index[nb]
        key = (min(cell, nb), max(cell, nb))
        side_fracs[ia][side] = fracs[key]
        side_fracs[ib][OPP[side]] = fracs[key]

    # Display numbers + room kinds (long-run addendum): BFS distance
    # from start orders the rooms; the boss room takes the last number.
    # dist/_assign_labels speak in room indices, the graph in cells.
    dist_cells = _bfs_dist(adj, start, len(visited))
    dist = {cell_to_index[c]: d for c, d in dist_cells.items()}
    numbers, kinds = _assign_labels(len(visited), cell_to_index[start],
                                    cell_to_index[end], dist)

    # Node seeds + themes (consecutive-avoid uses visit order).
    nodes = []
    prev_theme = None
    for i, cell in enumerate(visited):
        nrng = _node_rng(master, i, 1)
        width, height = _room_size(nrng, settings)
        theme = _pick_theme(nrng, prev_theme)
        prev_theme = theme
        prefix = THEME_PREFIX[theme]
        sector = f"{prefix}-{nrng.randint(1, 29):02d}"
        rx, ry = (config.WINDOW_WIDTH - width) // 2, \
                 (config.WINDOW_HEIGHT - height) // 2
        play = (rx + WALL, ry + WALL,
                rx + width - WALL, ry + height - WALL)
        sides = list(side_fracs[i].keys())
        fr_list = [side_fracs[i][s] for s in sides]
        doors = _make_doors(width, height, rx, ry, fr_list, sides)
        spec = RoomSpec(
            width=width, height=height, play=play, wall=WALL,
            doors=doors,
            obstacle_circles=(), obstacle_rects=(),
            seed=nrng.randrange(1 << 30),
            sector=sector, theme=theme,
            spawn_points=(),
            deco_density=float(settings.deco_density),
        )
        neighbors = {}
        for dname, (dx, dy) in DIRS.items():
            if dname in side_fracs[i]:
                nb_cell = (cell[0] + dx, cell[1] + dy)
                neighbors[dname] = cell_to_index[nb_cell]
        nodes.append(RoomNode(index=i, gx=cell[0], gy=cell[1],
                              spec=spec, neighbors=neighbors,
                              kind=kinds[i], number=numbers[i]))

    # Second pass: obstacles + spawns need the finished specs.
    for i, node in enumerate(nodes):
        spec = node.spec
        keep_outs = {
            "zones": _door_zones(spec),
            "spawns": (),
            "rects": (),
            "settings": settings,
        }
        spawns = _spawn_points(_node_rng(master, i, 2), spec, keep_outs)
        # Spawn points are fixed before obstacles so obstacle keep-outs
        # can respect them.
        spec.spawn_points = spawns
        keep_outs["spawns"] = spawns
        circles, rects = _place_obstacles(_node_rng(master, i, 3),
                                          spec, keep_outs)
        spec.obstacle_circles = circles
        spec.obstacle_rects = rects

    tree_parent = {}
    for cell, (from_cell, side) in parent.items():
        # Store the entry side from the CHILD's perspective: the parent
        # sits in the opposite direction.
        tree_parent[cell_to_index[cell]] = (cell_to_index[from_cell],
                                            OPP[side])
    return Dungeon(seed=master, nodes=nodes,
                   start=cell_to_index[start],
                   end=cell_to_index[end],
                   tree_parent=tree_parent)