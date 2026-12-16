"""Tests for the SAPI5 speaker. Uses the real Windows voice at zero volume."""

import time
import pytest
from cedric.core.tts import SapiSpeaker


@pytest.fixture
def speaker():
    s = SapiSpeaker(volume=0.0)
    if s._voice is None:
        pytest.skip("No SAPI5 voice on this machine")
    return s


def test_every_utterance_is_spoken_in_full(speaker):
    """Regression: only the first utterance used to play; later ones returned at once."""
    durations = []
    for _ in range(3):
        start = time.monotonic()
        speaker.speak("Opening GitHub in your browser now.")
        durations.append(time.monotonic() - start)
    assert min(durations) > 1.0, durations


def test_microphone_hooks_wrap_speech(speaker):
    events = []
    speaker.on_start = lambda: events.append("pause")
    speaker.on_finish = lambda: events.append("resume")
    speaker.speak("Yes?")
    assert events == ["pause", "resume"]
