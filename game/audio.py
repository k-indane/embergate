"""Runtime-synthesized SFX (§8.5): 22050 Hz, 16-bit mono PCM built with
`array`; no asset files. Max 24 concurrent voices, oldest dropped.
M toggles the ambient drone.

Every public call is a no-op when the mixer cannot initialize, so
headless runs and machines without audio stay quiet and green.
Synthesis uses a private RNG: it must never touch the game's seeded
RNG or the global random module.
"""

import array
import math
import random

import pygame

from . import config

RATE = 22050
VOICE_CAP = 24
DEFAULT_VOLUME = 0.30  # operator: SFX were too loud/harsh; start at 30%

CUE_NAMES = (
    "repeat_fire", "blade_swing", "hit", "heavy_land", "enemy_kill",
    "dodge", "perfect_dodge", "orb_windup", "slam_windup",
    "charge_scrape", "charge_thud", "comet_wind", "comet_impact",
    "burn_tick", "coin", "heart", "wave_clear", "rune", "door", "hurt",
    "drone",
)

_rng = random.Random(20261221)
_enabled = None       # None = unprobed; True/False after the first init
_sounds = {}          # cue name -> pygame.mixer.Sound | None (build failure)
_voices = []          # (start ticks, channel), oldest first; capped at VOICE_CAP
_drone = None         # the channel playing the ambient drone, or None
_volume = DEFAULT_VOLUME  # master SFX volume; applied per cue at play time


def _init():
    global _enabled
    if _enabled is None:
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(RATE, -16, 1, 512)
            pygame.mixer.set_num_channels(VOICE_CAP)
            _enabled = True
        except Exception:  # any backend failure: the game must still run
            _enabled = False
    return _enabled


def reset():
    """Drop cached Sounds and channel state after a pygame.quit()."""
    global _enabled, _drone
    _enabled = None
    _drone = None
    _sounds.clear()
    _voices.clear()


def set_volume(v):
    """Master SFX volume, 0.0..1.0. Applied to cues as they play, so the
    pause-menu slider takes effect on the next sound. Deliberately NOT
    reset by reset(): the operator's choice survives a restart."""
    global _volume
    _volume = max(0.0, min(1.0, float(v)))


def get_volume():
    return _volume


# --- synthesis primitives ---

def _n(seconds):
    return int(seconds * RATE)


def _env(n, attack=0.004, release=0.02):
    a = max(1, _n(attack))
    r = max(1, _n(release))
    out = []
    for i in range(n):
        if i < a:
            out.append(i / a)
        elif i > n - r:
            out.append(max(0.0, (n - i) / r))
        else:
            out.append(1.0)
    return out


def _apply(x, env):
    return [x[i] * env[i] for i in range(len(x))]


def _tone(f0, seconds, wave="sine", vol=0.5, f1=None, attack=0.004,
          release=0.02):
    n = _n(seconds)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / max(1, n - 1)
        f = f0 if f1 is None else f0 + (f1 - f0) * t
        phase += f / RATE
        phase -= math.floor(phase)
        if wave == "square":
            s = 1.0 if phase < 0.5 else -1.0
        elif wave == "saw":
            s = 2.0 * phase - 1.0
        else:
            s = math.sin(2.0 * math.pi * phase)
        out.append(s * vol)
    return _apply(out, _env(n, attack, release))


def _lowpass(x, fc):
    a = min(1.0, 2.0 * math.pi * fc / RATE)
    y = 0.0
    out = []
    for v in x:
        y += a * (v - y)
        out.append(y)
    return out


def _highpass(x, fc):
    lp = _lowpass(x, fc)
    return [x[i] - lp[i] for i in range(len(x))]


def _noise(seconds, vol=0.3, lp=None, hp=None, bp=None, attack=0.002,
           release=0.01):
    n = _n(seconds)
    out = [_rng.uniform(-1.0, 1.0) * vol for _ in range(n)]
    if lp is not None:
        out = _lowpass(out, lp)
    if bp is not None:
        out = _highpass(_lowpass(out, bp[1]), bp[0])
    if hp is not None:
        out = _highpass(out, hp)
    return _apply(out, _env(n, attack, release))


def _sweep_noise(seconds, f0, f1, vol=0.3, attack=0.005, release=0.02):
    """Noise through a one-pole lowpass whose cutoff sweeps f0 -> f1."""
    n = _n(seconds)
    out = []
    y = 0.0
    for i in range(n):
        fc = f0 + (f1 - f0) * (i / max(1, n - 1))
        a = min(1.0, 2.0 * math.pi * fc / RATE)
        y += a * (_rng.uniform(-1.0, 1.0) - y)
        out.append(y * vol)
    return _apply(out, _env(n, attack, release))


def _mix(*layers):
    n = max(len(l) for l in layers)
    out = [0.0] * n
    for layer in layers:
        for i in range(len(layer)):
            out[i] += layer[i]
    return out


def _to_bytes(x):
    buf = array.array("h")
    for v in x:
        buf.append(int(max(-1.0, min(1.0, v)) * 32767.0))
    return buf.tobytes()


# --- cue builders (§8.5 table) ---

def _build(name):
    if name == "repeat_fire":
        return _noise(0.040, vol=0.35, hp=2000.0)
    if name == "blade_swing":
        return _sweep_noise(0.090, 800.0, 300.0, vol=0.40)
    if name == "hit":
        return _mix(_tone(110.0, 0.050, "square", vol=0.30),
                    _noise(0.008, vol=0.30, hp=3000.0))
    if name == "heavy_land":
        return _mix(_tone(70.0, 0.120, vol=0.50, attack=0.002),
                    _noise(0.040, vol=0.22, lp=1200.0))
    if name == "enemy_kill":
        return _tone(220.0, 0.150, "saw", vol=0.35, f1=60.0)
    if name == "dodge":
        return _noise(0.120, vol=0.30, bp=(900.0, 2400.0),
                      attack=0.02, release=0.05)
    if name == "perfect_dodge":
        return _mix(_tone(880.0, 0.200, vol=0.22, attack=0.01, release=0.08),
                    _tone(1320.0, 0.200, vol=0.14, attack=0.01, release=0.08))
    if name == "orb_windup":
        return _tone(300.0, config.HEX_ORB_WINDUP, vol=0.16, f1=600.0,
                     attack=0.05, release=0.03)
    if name == "slam_windup":
        w = config.ACOL_SLAM_WINDUP
        return _mix(_tone(80.0, w, vol=0.32, attack=0.05, release=0.05),
                    _noise(w, vol=0.06, lp=300.0, attack=0.1, release=0.1))
    if name == "charge_scrape":
        return _noise(config.ACOL_CHARGE_WINDUP, vol=0.22,
                      bp=(300.0, 1400.0), attack=0.05, release=0.08)
    if name == "charge_thud":
        return _mix(_tone(60.0, 0.25, vol=0.45, f1=35.0, attack=0.002),
                    _noise(0.06, vol=0.2, lp=900.0))
    if name == "comet_wind":
        wind = next(w.heavy.windup for w in config.WEAPONS
                    if w.heavy.shape == "comet")
        return _tone(200.0, wind, vol=0.18, f1=650.0,
                     attack=0.08, release=0.02)
    if name == "comet_impact":
        return _mix(_noise(0.30, vol=0.45, lp=400.0, attack=0.002,
                           release=0.12),
                    _tone(120.0, 0.20, vol=0.40, f1=40.0, attack=0.002))
    if name == "burn_tick":
        return _noise(0.030, vol=0.10, lp=3000.0)
    if name == "coin":
        return _tone(990.0, 0.060, vol=0.30, f1=1480.0, attack=0.002,
                     release=0.015)
    if name == "heart":
        return _mix(*[_tone(f, 0.200, vol=0.13, attack=0.01, release=0.06)
                      for f in (440.0, 550.0, 660.0)])
    if name == "wave_clear":
        out = []
        for f in (523.0, 659.0, 784.0):
            out.extend(_tone(f, 0.110, vol=0.22, attack=0.005, release=0.02))
            out.extend([0.0] * _n(0.02))
        return out
    if name == "rune":
        return _mix(_tone(1046.0, 0.30, vol=0.26, attack=0.004, release=0.15),
                    _tone(2092.0, 0.30, vol=0.07, attack=0.004, release=0.15))
    if name == "door":
        return _mix(_tone(45.0, 0.40, vol=0.42, attack=0.01, release=0.10),
                    _sweep_noise(0.20, 400.0, 150.0, vol=0.14))
    if name == "hurt":
        sq = _tone(90.0, 0.15, "square", vol=0.5)
        sq = [math.tanh(2.2 * v) * 0.6 for v in sq]  # distortion
        return _mix(sq, _noise(0.06, vol=0.15, lp=2000.0))
    if name == "drone":
        n = _n(2.5)
        out = []
        for i in range(n):
            t = i / RATE
            lfo = 0.75 + 0.25 * math.sin(2.0 * math.pi * 0.25 * t)
            s = (math.sin(2.0 * math.pi * 55.0 * t) * 0.05
                 + math.sin(2.0 * math.pi * 110.3 * t) * 0.035)
            out.append(s * lfo)
        return out
    raise KeyError(name)


# --- playback ---

def _acquire():
    """A free channel; when all 24 are busy, drop the oldest voice (§8.5)."""
    _voices[:] = [v for v in _voices if v[1].get_busy()]
    ch = pygame.mixer.find_channel(False)
    if ch is not None:
        return ch
    if not _voices:
        return None
    _, oldest_ch = _voices.pop(0)
    oldest_ch.stop()
    return oldest_ch


def _apply_volume(snd):
    """Scale a cue to the master volume. A backend without per-sound
    volume simply plays at the current level (never crash the game)."""
    try:
        snd.set_volume(_volume)
    except Exception:
        pass


def play(name):
    """Fire one synthesized cue. No-op when audio is unavailable."""
    if not _init():
        return
    if name not in _sounds:
        try:
            _sounds[name] = pygame.mixer.Sound(
                buffer=_to_bytes(_build(name)))
        except Exception:  # bad name or backend failure: never crash the game
            _sounds[name] = None
    snd = _sounds[name]
    if snd is None:
        return
    _apply_volume(snd)
    ch = _acquire()
    if ch is None:
        return
    ch.play(snd)
    _voices.append((pygame.time.get_ticks(), ch))


def toggle_drone():
    """M key: start or stop the ambient drone. Returns the new state."""
    global _drone
    if not _init():
        return False
    if _drone is not None:
        _drone.stop()
        _drone = None
        return False
    if "drone" not in _sounds:
        try:
            _sounds["drone"] = pygame.mixer.Sound(
                buffer=_to_bytes(_build("drone")))
        except Exception:
            _sounds["drone"] = None
    snd = _sounds.get("drone")
    if snd is None:
        return False
    _apply_volume(snd)
    ch = _acquire()
    if ch is None:
        return False
    ch.play(snd, loops=-1)
    _voices.append((pygame.time.get_ticks(), ch))
    _drone = ch
    return True