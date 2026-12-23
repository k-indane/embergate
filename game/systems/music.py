"""Per-run background music: an explicit state machine (Embergate
"Ember & Flame" addendum, decisions D3-D5).

States and named transitions:

    SILENT --begin_run--> RUN      start_run: one of the three run
                                    tracks, plain-random pick, played
                                    from 0:00
    RUN     --begin_boss--> BOSS   final boss room entered (the
                                    cutscene starts in _load_room):
                                    V.mp3 from 0:57
    RUN/BOSS --end_run--> SILENT   run end (State.END, win or loss)
    RUN     --begin_run--> RUN     restart reshuffles the pick

The 0:57 start offset applies ONLY to V.mp3 (operator correction
2026-12-22, superseding the earlier D5 reading; moved 0:50 -> 0:57
on 2026-12-23). Looping is manual and per-track (D5): run tracks
play 0:00 -> end, then loop the full track (restart at 0:00);
V.mp3 plays 0:57 -> end, then loops the portion (restart at 0:57 —
the first 57 seconds are never heard).
tick() polls the mixer and replays with the track's own start offset;
an explicit end_run disarms the loop so a stopped track never
restarts. SDL loop-offset semantics are deliberately not relied on.

Headless safety (repo invariant): every headless Game disables the
player — set_enabled(False) pins SILENT and makes all calls no-ops —
so Game(headless=True) never plays music or crashes. Missing files
degrade to silence. The track pick uses a plain unseeded
random.Random: presentation-only, never game.rng (determinism
invariant). The `assests/` folder (the operator's spelling) is
untracked runtime data; nothing here is committed.
"""

import os
import random

import pygame

SILENT = "SILENT"
RUN = "RUN"
BOSS = "BOSS"

# Named transition table: state -> legal destinations.
TRANSITIONS = {
    SILENT: (RUN, BOSS),
    RUN: (RUN, BOSS, SILENT),   # RUN -> RUN: restart reshuffles
    BOSS: (SILENT,),
}

BOSS_TRACK_NAME = "V.mp3"
BOSS_START_OFFSET = 57.0   # V.mp3 enters at 0:57 and loops that portion
RUN_START_OFFSET = 0.0     # run tracks start at 0:00 and loop full
MUSIC_VOLUME = 0.45        # default level; the pause menu has its own slider
START_WINDOW_MS = 250      # a track that just began cannot have ended

_assets_dir_override = None
_pick = random.Random()    # plain, unseeded — presentation only
_backend = None            # test seam: recorder substitute for the mixer
_enabled = False
_state = SILENT
_track = None              # path of the armed track
_offset = 0.0              # this track's own loop start offset
_started_ms = 0            # when the armed track began sounding
_volume = MUSIC_VOLUME     # operator-set music level (persists across reset)


def _now_ms():
    """Clock seam: tests monkeypatch this to advance the loop guard."""
    return pygame.time.get_ticks()


# --- mixer plumbing (every call no-op safe; the game must still run) ------

def _mixer():
    if _backend is not None:
        return _backend
    try:
        return pygame.mixer.music
    except Exception:
        return None


def _load_play(path, offset):
    """Load and start a track at its own offset. Returns True on
    success; a missing/corrupt file degrades to silence, never a
    crash."""
    mixer = _mixer()
    if mixer is None:
        return False
    global _track, _started_ms
    try:
        mixer.load(path)
        try:
            mixer.set_volume(_volume)
        except Exception:
            pass
        mixer.play(start=offset)
    except Exception:
        _track = None
        return False
    _track = path
    _started_ms = _now_ms()
    return True


def _stop_playback():
    mixer = _mixer()
    if mixer is None:
        return
    try:
        mixer.stop()
    except Exception:
        pass


# --- track discovery (the repo's `assests/` folder, untracked) -------------

def _assets_root():
    if _assets_dir_override is not None:
        return _assets_dir_override
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(os.path.dirname(here))  # game/systems -> repo
    return os.path.join(root, "assests")


def _scan():
    """(run track paths, boss track path or None) from the assets
    folder; () when the folder is absent. V.mp3 is matched
    case-insensitively; every other mp3 is a run track."""
    root = _assets_root()
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return (), None
    run, boss = [], None
    for n in names:
        if not n.lower().endswith(".mp3"):
            continue
        path = os.path.join(root, n)
        if n.lower() == BOSS_TRACK_NAME.lower():
            boss = path
        else:
            run.append(path)
    return tuple(run), boss


# --- public state machine --------------------------------------------------

def reset():
    """Full reset to defaults (called by every Game init): pin
    SILENT, stop playback, drop the test seams and the enabled flag.
    Test seams are cleared here on purpose so a stale recorder from
    one test can never leak into the next."""
    global _state, _track, _offset, _enabled, _backend
    global _assets_dir_override
    _stop_playback()
    _state = SILENT
    _track = None
    _offset = 0.0
    _enabled = False
    _backend = None
    _assets_dir_override = None


def set_enabled(enabled):
    """Headless Games disable the player: every call becomes a no-op
    and the state pins SILENT."""
    global _enabled, _state, _track
    _enabled = bool(enabled)
    if not _enabled:
        _stop_playback()
        _state = SILENT
        _track = None


def set_backend(backend):
    """Test seam: swap the mixer for a recorder (None = real mixer)."""
    global _backend
    _backend = backend


def set_assets_dir(path):
    """Test seam: point track discovery somewhere other than the
    repo's assests/ folder."""
    global _assets_dir_override
    _assets_dir_override = path


def state():
    return _state


def current_track():
    return _track


def current_offset():
    return _offset


def get_music_volume():
    return _volume


def set_music_volume(v):
    """Music volume 0.0..1.0. Applied to the sounding track at once,
    so a pause-menu drag is heard live. Deliberately NOT reset by
    reset(): the operator's choice survives a restart (the same
    contract audio.set_volume keeps for SFX)."""
    global _volume
    _volume = max(0.0, min(1.0, float(v)))
    if _state != SILENT:
        mixer = _mixer()
        if mixer is not None:
            try:
                mixer.set_volume(_volume)
            except Exception:
                pass


def begin_run():
    """SILENT/RUN -> RUN: pick one run track (plain random, never
    game.rng) and play it from 0:00."""
    global _offset, _state
    if not _enabled:
        return
    tracks, _ = _scan()
    if not tracks:
        return  # no music files: stay silent (graceful degradation)
    if RUN not in TRANSITIONS[_state]:
        return
    pick = _pick.choice(tracks)
    if _load_play(pick, RUN_START_OFFSET):
        _offset = RUN_START_OFFSET
        _state = RUN


def begin_boss():
    """RUN/SILENT -> BOSS: V.mp3 from 0:57. The gatekeeper room keeps
    run music — only kind == 'boss' calls this. A missing boss file
    keeps the current music playing (graceful)."""
    global _offset, _state
    if not _enabled:
        return
    _, boss = _scan()
    if boss is None:
        return
    if BOSS not in TRANSITIONS[_state]:
        return
    if _load_play(boss, BOSS_START_OFFSET):
        _offset = BOSS_START_OFFSET
        _state = BOSS


def end_run():
    """RUN/BOSS -> SILENT: stop and disarm the loop (D5 guard: a
    stopped track never restarts)."""
    global _state, _track
    if not _enabled:
        return
    _stop_playback()
    _track = None
    if SILENT in TRANSITIONS[_state]:
        _state = SILENT


def tick():
    """Manual loop (D5): when the armed track ends, replay it from
    its own start offset — run tracks at 0:00, V.mp3 at 0:57. An
    explicit stop disarmed the loop, so nothing restarts after
    end_run."""
    if not _enabled or _state == SILENT or _track is None:
        return
    mixer = _mixer()
    if mixer is None:
        return
    try:
        if mixer.get_busy():
            return
    except Exception:
        return
    if _now_ms() - _started_ms < START_WINDOW_MS:
        return  # just armed: a replay storm cannot start inside the window
    _load_play(_track, _offset)