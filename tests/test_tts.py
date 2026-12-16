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
    speaker.on_start = lambda text: events.append(text)
    speaker.on_finish = lambda: events.append("resume")
    speaker.speak("Yes?")
    assert events == ["Yes?", "resume"]


def test_speech_can_be_cut_short(speaker):
    start = time.monotonic()
    speaker.should_stop = lambda: time.monotonic() - start > 0.3
    speaker.speak("This is a long sentence that goes on and on, and would take many seconds to say.")
    assert time.monotonic() - start < 1.5

    start = time.monotonic()
    speaker.should_stop = lambda: False
    speaker.speak("Opening GitHub in your browser now.")
    assert time.monotonic() - start > 1.0  # the next utterance is not affected
