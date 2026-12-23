"""Music state-machine tests (Embergate addendum, decisions D3-D5 as
corrected 2026-12-22): SILENT/RUN/BOSS with named transitions, the
0:57 offset for V.mp3 ONLY, run tracks looping from 0:00, the manual
loop replay, the stop guard, headless silence, and graceful
degradation when files are missing.

A recording fake stands in for pygame.mixer.music (the module's
documented test seam), and a tmp assets folder stands in for the
repo's untracked assests/ — so every test here passes with or without
real mp3 files on disk.
"""

import os

import pytest

from game.core import Game
from game.systems import music


class FakeMixer:
    """Records the mixer protocol the music module uses."""

    def __init__(self):
        self.loaded = []
        self.played = []   # start offsets, in order
        self.stopped = 0
        self.busy = False
        self.volume = None

    def load(self, path):
        self.loaded.append(path)

    def play(self, start=None):
        self.played.append(start)

    def stop(self):
        self.stopped += 1
        self.busy = False

    def get_busy(self):
        return self.busy

    def set_volume(self, v):
        self.volume = v


@pytest.fixture
def stage(tmp_path):
    """Staged assets folder + fake mixer + enabled player, reset both
    ends (the module state is global)."""
    for n in ("track_a.mp3", "track_b.mp3", "track_c.mp3", "V.mp3"):
        (tmp_path / n).write_bytes(b"not really an mp3")
    music.reset()
    music.set_assets_dir(str(tmp_path))
    mixer = FakeMixer()
    music.set_backend(mixer)
    music.set_enabled(True)
    yield mixer
    music.reset()


def _basenames(paths):
    return {os.path.basename(p) for p in paths}


def _past_start_window(monkeypatch):
    """Advance the loop guard's clock past START_WINDOW_MS."""
    monkeypatch.setattr(
        music, "_now_ms",
        lambda: music._started_ms + music.START_WINDOW_MS + 1)


# --- the state machine and its named transitions ------------------------------

def test_transition_table_is_named():
    assert set(music.TRANSITIONS) == {music.SILENT, music.RUN,
                                      music.BOSS}
    assert music.RUN in music.TRANSITIONS[music.SILENT]
    assert music.BOSS in music.TRANSITIONS[music.RUN]
    assert music.SILENT in music.TRANSITIONS[music.RUN]
    assert music.SILENT in music.TRANSITIONS[music.BOSS]
    assert music.RUN in music.TRANSITIONS[music.RUN]  # reshuffle


def test_begin_run_picks_a_run_track_from_zero(stage):
    music.begin_run()
    assert music.state() == music.RUN
    assert len(stage.loaded) == 1
    assert os.path.basename(stage.loaded[0]) != music.BOSS_TRACK_NAME
    assert stage.played == [music.RUN_START_OFFSET]  # 0:00
    assert music.current_offset() == music.RUN_START_OFFSET
    assert stage.volume == music.MUSIC_VOLUME


def test_begin_boss_uses_its_own_start_offset(stage):
    assert music.BOSS_START_OFFSET == 57.0  # operator move, 2026-12-23
    music.begin_run()
    music.begin_boss()
    assert music.state() == music.BOSS
    assert os.path.basename(stage.loaded[-1]) == music.BOSS_TRACK_NAME
    assert stage.played[-1] == music.BOSS_START_OFFSET  # 0:57, V.mp3 only
    assert music.current_offset() == music.BOSS_START_OFFSET


def test_restart_reshuffles(stage):
    music.begin_run()
    first = stage.loaded[-1]
    music.begin_run()  # RUN -> RUN is legal: a restart reshuffles
    assert music.state() == music.RUN
    assert len(stage.loaded) == 2  # a fresh pick, whatever it is


def test_illegal_transitions_are_ignored(stage):
    music.end_run()  # from SILENT: no crash, stays silent
    assert music.state() == music.SILENT
    music.begin_boss()  # SILENT -> BOSS is legal (table allows it)
    assert music.state() == music.BOSS
    loads = len(stage.loaded)
    music.begin_boss()  # BOSS -> BOSS is NOT in the table: no reload
    assert len(stage.loaded) == loads


def test_music_volume_applies_live_and_clamps(stage):
    old = music.get_music_volume()
    try:
        assert old == music.MUSIC_VOLUME  # the 0.45 default
        music.begin_run()
        assert stage.volume == music.MUSIC_VOLUME
        music.set_music_volume(0.7)
        assert music.get_music_volume() == 0.7
        assert stage.volume == 0.7  # the sounding track follows at once
        music.set_music_volume(1.5)
        assert music.get_music_volume() == 1.0
        music.set_music_volume(-0.5)
        assert music.get_music_volume() == 0.0
    finally:
        music.set_music_volume(old)


def test_music_volume_survives_reset(stage):
    old = music.get_music_volume()
    try:
        music.set_music_volume(0.66)
        music.reset()  # drops seams/state; the operator's volume stays
        assert music.get_music_volume() == 0.66
    finally:
        music.reset()
        music.set_music_volume(old)


# --- the manual loop (D5, corrected) -------------------------------------------

def test_run_track_loops_the_full_track_from_zero(stage, monkeypatch):
    music.begin_run()
    stage.busy = False
    _past_start_window(monkeypatch)
    music.tick()
    assert stage.played[-1] == music.RUN_START_OFFSET  # restart at 0:00


def test_boss_track_loops_its_portion(stage, monkeypatch):
    music.begin_run()
    music.begin_boss()
    stage.busy = False
    _past_start_window(monkeypatch)
    music.tick()
    assert stage.played[-1] == music.BOSS_START_OFFSET  # restart at 0:57
    assert music.current_track().endswith(music.BOSS_TRACK_NAME)


def test_start_window_blocks_an_instant_replay(stage, monkeypatch):
    """A track that just began cannot have ended: tick() inside the
    start window must not replay (the replay-storm guard)."""
    music.begin_run()
    stage.busy = False
    played = len(stage.played)
    music.tick()
    assert len(stage.played) == played  # inside the window: no replay
    _past_start_window(monkeypatch)
    music.tick()
    assert len(stage.played) == played + 1  # window passed: the loop runs


def test_tick_while_busy_is_silent(stage):
    music.begin_run()
    stage.busy = True
    played = len(stage.played)
    music.tick()
    assert len(stage.played) == played


def test_end_run_stops_and_disarms_the_loop(stage):
    music.begin_run()
    music.end_run()
    assert music.state() == music.SILENT
    assert stage.stopped >= 1
    stage.busy = False
    played = len(stage.played)
    music.tick()
    assert len(stage.played) == played  # never restart after a stop


# --- headless + degradation invariants ------------------------------------------

def test_headless_game_never_plays(tmp_path):
    """Game(headless=True) pins SILENT: start_run/load_room/end are
    all no-ops for music (repo invariant)."""
    g = Game(headless=True, seed=7)
    g.start_run()
    assert music.state() == music.SILENT
    boss_idx = next(i for i, n in enumerate(g.dungeon.nodes)
                    if n.kind == "boss")
    g._load_room(boss_idx, entry_side=None)
    assert music.state() == music.SILENT


def test_missing_assets_dir_degrades_to_silence(stage, tmp_path):
    music.set_assets_dir(str(tmp_path / "no_such_folder"))
    music.begin_run()
    assert music.state() == music.SILENT
    music.begin_boss()
    assert music.state() == music.SILENT


def test_missing_boss_file_keeps_run_music(stage, tmp_path):
    no_boss = tmp_path / "no_boss"
    no_boss.mkdir()
    for n in ("track_a.mp3", "track_b.mp3", "track_c.mp3"):
        (no_boss / n).write_bytes(b"x")
    music.set_assets_dir(str(no_boss))
    music.begin_run()
    music.begin_boss()
    assert music.state() == music.RUN  # run music keeps playing
    assert music.current_track().endswith("track_a.mp3") or \
        music.current_track().endswith("track_b.mp3") or \
        music.current_track().endswith("track_c.mp3")


def test_reset_pins_defaults():
    music.reset()
    assert music.state() == music.SILENT
    assert music.current_track() is None