"""Shared test helpers.

DummyTarget satisfies the combat target protocol documented in
game/systems/combat.py. The enemies unit's Enemy base implements the same
protocol.
"""

from game.core import Game


class DummyTarget:
    _next_eid = 1

    def __init__(self, pos, radius=13.0, hp=100.0):
        self.pos = [float(pos[0]), float(pos[1])]
        self.radius = radius
        self.hp = hp
        self.eid = DummyTarget._next_eid
        DummyTarget._next_eid += 1
        self.alive = True
        self.kb: tuple = (0.0, 0.0)
        self.statuses = {}
        self.stagger_t = 0.0
        self.recovery_extension = 0.0

    def extend_recovery(self, amount):
        self.recovery_extension += amount


def make_game(auto_waves: bool = False) -> Game:
    """Engine-isolated game by default: the wave director spawns only
    when a test opts in, so combat and AI tests stay deterministic."""
    return Game(headless=True, seed=7, auto_waves=auto_waves)


def step_until(game: Game, predicate, max_ticks: int = 600) -> int:
    """Step until predicate(game) is true. Returns the tick count used."""
    n = 0
    while not predicate(game) and n < max_ticks:
        game.step()
        n += 1
    return n


def switch_weapon(game: Game, index: int) -> None:
    """Equip weapon `index` directly and let a few ticks run. Test
    harness only: gameplay no longer switches in-run (operator lock
    2026-12-23); the pre-launch menu picks the run's weapon."""
    game.player.weapon_index = index
    for _ in range(10):
        game.step()