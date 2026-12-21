"""Movement physics tests (§3.1, §11 verification table)."""

from game import config
from game.core import Game
from game.mathx import vlength


def make_game() -> Game:
    return Game(headless=True, seed=7)


def test_accelerates_to_max_speed():
    g = make_game()
    g.input.move = (1.0, 0.0)
    for _ in range(8):  # 8/60 ≈ 0.133 s >> 0.035 s (340/9600) to top speed
        g.step()
    assert vlength(g.player.vel) >= config.PLAYER_MAX_SPEED - 2.0


def test_friction_stops_player():
    g = make_game()
    g.input.move = (1.0, 0.0)
    for _ in range(30):
        g.step()
    g.input.move = (0.0, 0.0)
    for _ in range(11):  # 340/5600 ≈ 0.061 s ≈ 3.7 ticks; 11 is ample
        g.step()
    assert vlength(g.player.vel) < 1.0


def test_diagonal_input_normalized():
    g = make_game()
    g.input.move = (1.0, 1.0)
    for _ in range(30):
        g.step()
    v = g.player.vel
    assert vlength(v) <= config.PLAYER_MAX_SPEED + 1e-6
    assert abs(v[0] - v[1]) < 1e-6


def test_wall_clamp():
    g = make_game()
    g.input.move = (1.0, 0.0)
    for _ in range(600):  # 10 s: pinned to the right wall
        g.step()
    assert g.player.pos[0] <= config.PLAY_RIGHT - config.PLAYER_RADIUS + 1e-6


def test_pillar_pushout():
    g = make_game()
    g.player.pos = (360.0, 175.0)  # inside pillar (360,210) reach (24+14=38)
    g.input.move = (0.0, 0.0)
    g.step()
    # Pushed straight up to exactly radius-sum distance from (360, 210).
    assert abs(g.player.pos[0] - 360.0) < 1e-6
    assert abs(g.player.pos[1] - (210.0 - 38.0)) < 1e-6