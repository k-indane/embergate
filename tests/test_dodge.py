"""Dodge tests: i-frames, cooldown, buffer and cancel rules (§3.2, §11)."""

from game import config
from game.core import Game
from game.mathx import vlength


def make_game() -> Game:
    return Game(headless=True, seed=7)


def test_dodge_starts_and_moves_at_fixed_speed():
    g = make_game()
    g.input.move = (1.0, 0.0)
    g.input.dodge = True
    g.step()
    p = g.player
    assert p.dodging
    assert abs(vlength(p.vel) - config.DODGE_SPEED) < 1e-6
    assert p.dodge_dir == (1.0, 0.0)


def test_dodge_direction_uses_aim_without_input():
    g = make_game()
    g.player.pos = (200.0, 360.0)
    g.input.mouse = (200.0, 100.0)  # aim straight up
    g.step()  # update sets aim
    g.input.dodge = True
    g.step()
    p = g.player
    assert p.dodging
    assert abs(p.dodge_dir[0]) < 1e-6
    assert p.dodge_dir[1] < 0.0


def test_iframes_block_damage():
    g = make_game()
    g.input.dodge = True
    g.step()
    p = g.player
    assert p.iframes_active
    assert p.hurt(10.0) == 0.0
    assert p.hp == config.PLAYER_HP


def test_dodge_duration_then_cooldown_from_end():
    g = make_game()
    g.input.dodge = True
    g.step()  # dodge_t = STEP
    steps = 0
    while g.player.dodging and steps < 60:
        g.step()
        steps += 1
    p = g.player
    assert not p.dodging
    # 0.18 s = 10.8 ticks: the dodge ends on the 11th step after start,
    # i.e. 10 further steps in this loop.
    assert steps == 10
    # Cooldown 0.55 starts at dodge end (§3.2).
    assert abs(p.dodge_cd - config.DODGE_COOLDOWN) < 1e-9


def test_cooldown_blocks_redodge():
    g = make_game()
    g.input.dodge = True
    g.step()
    for _ in range(10):
        g.step()
    p = g.player
    assert not p.dodging  # cooldown just started
    g.input.dodge = True
    g.step()
    assert not p.dodging  # blocked by cooldown
    # After the full cooldown the dodge is available again.
    for _ in range(40):  # 0.66 s > 0.55 s
        g.step()
    g.input.dodge = True
    g.step()
    assert p.dodging


def test_late_attack_cancels_dodge_and_starts_cooldown():
    g = make_game()
    g.input.dodge = True
    g.step()
    for _ in range(8):  # dodge_t ≈ 0.15 > 0.12 buffer window
        g.step()
    p = g.player
    assert p.dodging
    assert p.dodge_t > config.DODGE_BUFFER_WINDOW
    g.input.light = True
    g.step()
    assert not p.dodging
    # Cooldown started at the cancel tick (one update decrement applied).
    assert config.DODGE_COOLDOWN - config.STEP - 1e-9 <= p.dodge_cd <= config.DODGE_COOLDOWN
    assert not p.iframes_active
    assert p.hurt(5.0) == 5.0  # i-frames are gone


def test_early_attack_is_buffered():
    g = make_game()
    g.input.dodge = True
    g.step()  # dodge_t ≈ 0.0167 ≤ 0.12
    g.input.light = True
    g.step()
    p = g.player
    assert p.dodging
    assert p.buffered_attack == "light"


def test_mercy_iframes_after_hit():
    g = make_game()
    p = g.player
    assert p.hurt(10.0) == 10.0
    assert p.hp == config.PLAYER_HP - 10.0
    assert p.mercy_t > 0.0
    assert p.hurt(10.0) == 0.0  # mercy blocks the next hit
    assert p.hp == config.PLAYER_HP - 10.0


def test_knockback_impulse_and_decay():
    g = make_game()
    p = g.player
    p.hurt(1.0, kb_dir=(-1.0, 0.0))
    assert abs(p.kb[0] + config.PLAYER_KB_IMPULSE) < 1e-6
    assert abs(p.kb[1]) < 1e-6
    for _ in range(20):  # 180/600 = 0.3 s = 18 ticks
        g.step()
    assert p.kb == (0.0, 0.0)


def test_dodge_emits_afterimage_ghosts():
    """§8.3: a ghost every 0.03 s across the 0.18 s dodge, pruned after 0.25 s."""
    g = make_game()
    g.input.dodge = True
    g.step()
    for _ in range(10):  # the dodge lasts ~11 ticks
        g.step()
    assert len(g.fx.ghosts) >= 4  # ~5 emissions during the dodge
    for _ in range(30):
        g.step()
    assert len(g.fx.ghosts) == 0  # faded out and pruned