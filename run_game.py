"""Entry point.

Run with: .venv/Scripts/python run_game.py

Each restart advances the run number, which shifts the dungeon seed, so
consecutive runs generate different rooms while EMBERGATE_SEED stays
the deterministic base (the first run reproduces the seed exactly).
"""

from game.core import Game

if __name__ == "__main__":
    game = Game(show_menu=True)
    game.run()
    run_number = 1
    while game.restart_requested:
        game = Game(show_menu=True, run_number=run_number)
        run_number += 1
        game.run()