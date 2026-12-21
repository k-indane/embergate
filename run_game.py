"""Entry point.

Run with: .venv/Scripts/python run_game.py
"""

from game.core import Game

if __name__ == "__main__":
    game = Game()
    game.run()
    while game.restart_requested:
        game = Game()
        game.run()