"""Master SFX volume control (operator: too loud/harsh, start at 30%,
slider in the pause menu).

The mixer is disabled in headless mode, but the volume state is
independent of it, so these test the set/get/clamp contract and the 30%
default without needing audio output.
"""

from game import audio


def test_default_volume_is_30_percent():
    assert audio.DEFAULT_VOLUME == 0.30


def test_set_volume_clamps_and_reads_back():
    old = audio.get_volume()
    try:
        audio.set_volume(0.5)
        assert audio.get_volume() == 0.5
        audio.set_volume(1.5)
        assert audio.get_volume() == 1.0
        audio.set_volume(-0.5)
        assert audio.get_volume() == 0.0
        audio.set_volume(0.3)
        assert audio.get_volume() == 0.3
    finally:
        audio.set_volume(old)