"""Entry point.

Run with: .venv/Scripts/python run_game.py
"""

from game.core import Game

if __name__ == "__main__":
    game = Game(show_menu=True)
    game.run()
    while game.restart_requested:
        game = Game(show_menu=True)
        game.run()