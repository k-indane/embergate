"""Same seed -> identical state after 600 steps (§11 determinism row).

Waves run here: two seeded 600-step simulations must agree on player,
enemy, projectile, pickup, stat, and director state."""

import hashlib

from helpers import make_game


def _state_hash(g):
    h = hashlib.sha256()
    h.update(repr((g.player.pos, g.player.hp, g.player.dodge_cd,
                   g.player.alive)).encode())
    for e in g.enemies:
        h.update(repr((getattr(e, "eid", 0), e.pos, e.hp,
                       e.state)).encode())
    for pr in g.projectiles:
        h.update(repr((pr.pos, pr.alive)).encode())
    for pk in g.pickups:
        h.update(repr((pk.pos, getattr(pk, "value", None))).encode())
    h.update(repr((g.stats["time"], g.stats["coins"], g.stats["kills"],
                   g.stats["hits_taken"],
                   g.stats["perfect_dodges"])).encode())
    h.update(repr((g.waves.phase, g.waves.wave, g.waves.next_order,
                   g.waves.tranche_b_started)).encode())
    return h.hexdigest()


def test_same_seed_same_state_after_600_steps():
    runs = []
    for _ in range(2):
        g = make_game(auto_waves=True)
        for _ in range(600):
            g.step()
        runs.append(_state_hash(g))
    assert runs[0] == runs[1]