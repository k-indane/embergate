"""Autopilot playthrough gate (§11): the bot completes 3 waves plus the
cache/door sequence within 400 s of sim time, without crashing, and the
stats JSON is well-formed."""

import json

from tools.bot import run_bot


def test_bot_completes_run():
    result = run_bot()
    json.dumps(result)  # stats JSON must be serializable
    assert result["state"] == "END"
    assert result["victory"] is True
    assert result["time"] <= 400.0
    assert result["kills"] >= 14  # 3+1+4+3+5 = 16 spawns; allow slack