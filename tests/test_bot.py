"""Autopilot playthrough gates (§11 + full-game plan §7): the bot
completes the demo trial room within 400 s of sim time, and the
easy-settings full-run profile proves the whole dungeon loop end to
end — every room, the Warden, the victory screen."""

import json

from tools.bot import run_bot


def test_bot_completes_run():
    result = run_bot()
    json.dumps(result)  # stats JSON must be serializable
    assert result["state"] == "END"
    assert result["victory"] is True
    assert result["time"] <= 400.0
    assert result["kills"] >= 14  # 3+1+4+3+5 = 16 spawns; allow slack


def test_bot_full_run_easy_profile():
    result = run_bot(profile="full", easy=True, max_seconds=900)
    json.dumps(result)
    assert result["state"] == "END"
    assert result["victory"] is True
    assert result["rooms_total"] >= 4
    assert result["rooms_cleared"] == result["rooms_total"]
    assert result["time"] <= 900.0
    # The supply-post economy must fire under real play: the bot stocks
    # up at the first post it can afford, so purchases >= 1 proves the
    # shop cannot drift the run silently (zero would mean unexercised).
    assert result["purchases"] >= 1