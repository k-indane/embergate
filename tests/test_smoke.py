"""Headless smoke test.

Runs the real game loop for a fixed number of ticks with the SDL dummy
video driver. Proves pygame-ce initializes and the loop runs on this
machine.
"""

import pygame

from game.core import Game


def test_pygame_ce_available():
    assert pygame.version.ver


def test_game_runs_headless():
    game = Game(headless=True)
    game.run(max_ticks=30)
    assert game.ticks == 30


def test_render_path_draws():
    """The real window draws every frame; exercise that path headless."""
    game = Game(headless=True)
    game.input.move = (1.0, 0.5)
    for _ in range(30):
        game.step()
        game.render()
    pygame.display.flip()
    pygame.quit()


def test_render_path_draws_enemies():
    """Every enemy render path draws headless: bodies in every state,
    windup telegraphs, the slam arc, spawn portals, and status pips."""
    from game.entities import enemies as en

    game = Game(headless=True)
    states = [
        ("hexcaller", en.WINDUP, "orb"),
        ("acolyte", en.WINDUP, "slam"),
        ("acolyte", en.ATTACK, "slam"),
        ("stalker", en.WINDUP, "lunge"),
        ("stalker", en.SPAWN, None),
        ("stalker", en.EVADE, None),
        ("stalker", en.FLINCH, None),
    ]
    pos = [(640, 360), (500, 300), (560, 420), (760, 420),
           (400, 300), (820, 260), (380, 460)]
    for (kind, state, attack), p in zip(states, pos):
        e = en.spawn_enemy(game, kind, (float(p[0]), float(p[1])))
        e.state = state
        e.state_t = 0.2
        e.attack = attack
        if attack is not None and state == en.WINDUP:
            e.windup_total = 0.5
    game.enemies[0].statuses["burn"] = {"time": 1.0, "next": 1.0}
    game.enemies[3].statuses["sunder"] = 2.0
    en.queue_spawn(game, "stalker", (900.0, 500.0), delay=0.1)
    game.portals[0].t = 0.5  # mid-telegraph
    for _ in range(3):
        game.render()
    pygame.display.flip()
    pygame.quit()


def test_audio_cues_synth_headless():
    """Every §8.5 cue synthesizes and plays on the dummy audio driver."""
    from game import audio

    audio.reset()  # Sounds from the previous test's pygame.quit() are stale
    pygame.init()
    for name in audio.CUE_NAMES:
        audio.play(name)
    assert audio.toggle_drone() is True
    assert audio.toggle_drone() is False
    pygame.quit()


def test_pause_controls_and_wheel_switch():
    """§2: R restarts from pause, Q quits from pause, wheel cycles weapons."""
    from game.core import State

    g = Game(headless=True)
    g.state = State.PAUSE
    g.running = True
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_q))
    g._pump_events()
    assert not g.running

    g2 = Game(headless=True)
    g2.state = State.PAUSE
    g2.running = True
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_r))
    g2._pump_events()
    assert g2.restart_requested and not g2.running

    g3 = Game(headless=True)
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=5))
    g3._pump_events()
    assert g3.input.switch_to == 1  # wheel down from weapon 0
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=4))
    g3._pump_events()
    assert g3.input.switch_to == 2  # wheel up wraps from weapon 0
    pygame.quit()