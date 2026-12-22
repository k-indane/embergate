"""Per-room encounter generation (docs/PLAN_FULL_GAME.md §3).

Pure functions of (settings, room_index, spawn_points, rng): the enemy
budget, composition weights, wave split, elite rolls and the boss plan.
No game-state reads — the room director feeds the plans into the wave
scheduler, and tests can exercise every branch in isolation.

Determinism: callers pass a seeded rng; nothing here touches the game
RNG or module-level random state.
"""

from ..data_shapes import SpawnOrder

# Stagger between orders inside one wave (demo value: 0.4 s).
WAVE_STAGGER = 0.4
# The Warden enters first; adds trickle in behind it.
BOSS_ADD_DELAY = 0.8

# Kinds that can appear in generated room plans. The Warden is the
# boss-room exclusive; Shardlings only ever exist as Splitter mitosis
# offspring, so neither is plan-eligible.
ROOM_KINDS = ("stalker", "hexcaller", "acolyte", "cinder", "bulwark",
              "siphon", "splitter", "hookline", "deadbolt", "nexus")


def composition_weights(room_index, is_boss=False):
    """Kind weights shift with depth: stalkers dominate the early rooms;
    hexcallers and acolytes gain weight as the run deepens. The roster
    expansion (FULL_GAME_DESIGN.md §9) staggers the new kinds in on a
    slower curve — cinders and splitters by room 2, grapplers and
    snipers by room 3, tanks and cantors by room 4 — so early rooms
    stay the proven duel and depth reads as escalation."""
    depth = min(max(room_index, 0), 6)
    if is_boss:
        return {"stalker": 2.0, "hexcaller": 1.0, "acolyte": 1.0,
                "cinder": 0.6, "hookline": 0.5, "splitter": 0.5}
    return {
        "stalker": max(1.0, 4.0 - 0.55 * depth),
        "hexcaller": 1.0 + 0.5 * depth,
        "acolyte": 0.5 + 0.65 * depth,
        "cinder": 0.0 if depth < 1 else 0.5 + 0.4 * (depth - 1),
        "splitter": 0.0 if depth < 1 else 0.45 + 0.35 * (depth - 1),
        "deadbolt": 0.0 if depth < 2 else 0.5 + 0.3 * (depth - 2),
        "hookline": 0.0 if depth < 2 else 0.45 + 0.3 * (depth - 2),
        "siphon": 0.0 if depth < 3 else 0.45 + 0.3 * (depth - 3),
        "bulwark": 0.0 if depth < 3 else 0.4 + 0.3 * (depth - 3),
        "nexus": 0.0 if depth < 4 else 0.4 + 0.25 * (depth - 4),
    }


def room_budget(settings, room_index, rng):
    """Enemy count for one room: base + growth × depth, ±1 jitter,
    floor 2 (plan §3: count grows slightly per room)."""
    base = (float(settings.enemies_room1)
            + float(settings.enemies_per_room) * room_index)
    n = int(round(base + rng.uniform(-1.0, 1.0)))
    return max(2, n)


def _split_counts(total, waves):
    """Split `total` into `waves` near-equal parts, big ones first."""
    base, rem = divmod(total, waves)
    return [base + (1 if i < rem else 0) for i in range(waves)]


def room_plan(settings, room_index, spawn_points, rng):
    """Wave plan for a generated room.

    Returns a list of waves; each wave is a tuple of SpawnOrder (kind,
    point, stagger delay, elite flag). Points are drawn from the room's
    spawn list without immediate repeats; elites only roll in rooms >= 2
    and only when the slider is above zero.
    """
    budget = room_budget(settings, room_index, rng)
    n_waves = max(1, int(settings.waves_per_room))
    counts = _split_counts(budget, n_waves)
    weights = composition_weights(room_index)
    kinds = tuple(weights)
    wts = [weights[k] for k in kinds]
    elite_ok = room_index >= 1 and float(settings.elite_chance) > 0.0
    points = list(spawn_points)
    rng.shuffle(points)
    plan = []
    pi = 0
    for count in counts:
        wave = []
        for j in range(count):
            kind = rng.choices(kinds, weights=wts, k=1)[0]
            pt = points[pi % len(points)]
            pi += 1
            elite = elite_ok and rng.random() < float(settings.elite_chance)
            wave.append(SpawnOrder(kind, pt, j * WAVE_STAGGER,
                                   elite=elite))
        plan.append(tuple(wave))
    return plan


def boss_plan(settings, spawn_points, rng):
    """Final room: the Warden plus reduced adds (plan §3). One wave —
    the boss's enrage phase is the room's second act."""
    points = list(spawn_points)
    rng.shuffle(points)
    adds = max(2, int(float(settings.enemies_room1) * 0.5))
    wave = [SpawnOrder("warden", points[0], 0.0)]
    weights = composition_weights(0, is_boss=True)
    kinds = tuple(weights)
    wts = [weights[k] for k in kinds]
    for j in range(adds):
        kind = rng.choices(kinds, weights=wts, k=1)[0]
        pt = points[(j + 1) % len(points)]
        wave.append(SpawnOrder(kind, pt, BOSS_ADD_DELAY + j * WAVE_STAGGER))
    return [tuple(wave)]