"""Tests for microphone recovery, with a fake sounddevice."""

import pytest
from cedric.core import audio
from cedric.core.audio import AudioStreamManager


class FakeStream:
    plugged_in = True

    def __init__(self, callback, **kwargs):
        if not self.plugged_in:
            raise OSError("no input device")
        self.callback = callback

    def start(self):
        pass

    abort = close = start


@pytest.fixture
def clock(monkeypatch):
    """A clock the test moves by hand."""
    now = [100.0]
    monkeypatch.setattr(audio.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(audio.sd, "RawInputStream", FakeStream)
    monkeypatch.setattr(audio.sd, "_terminate", lambda: None)
    monkeypatch.setattr(audio.sd, "_initialize", lambda: None)
    monkeypatch.setattr(FakeStream, "plugged_in", True)
    return now


def test_lost_microphone_is_reopened(clock, monkeypatch):
    mic = AudioStreamManager()
    assert mic.start()
    first = mic._stream
    first.callback(b"ab", 1, None, None)
    assert mic.get_frame(0.001) == b"ab"

    clock[0] += 1
    assert mic.get_frame(0.001) is None
    assert mic._stream is first  # a short gap is normal

    monkeypatch.setattr(FakeStream, "plugged_in", False)
    clock[0] += 5
    mic.get_frame(0.001)
    assert mic._stream is None

    monkeypatch.setattr(FakeStream, "plugged_in", True)
    clock[0] += 5
    mic.get_frame(0.001)
    mic._stream.callback(b"cd", 1, None, None)
    assert mic.get_frame(0.001) == b"cd"


def test_microphone_connected_after_start(clock, monkeypatch):
    monkeypatch.setattr(FakeStream, "plugged_in", False)
    mic = AudioStreamManager()
    assert not mic.start()
    monkeypatch.setattr(FakeStream, "plugged_in", True)
    clock[0] += 5
    mic.get_frame(0.001)
    assert mic._stream is not None


def test_not_reopened_while_paused_or_after_stop(clock):
    mic = AudioStreamManager()
    mic.start()
    stream = mic._stream
    mic.pause()
    clock[0] += 10
    stream.callback(b"ab", 1, None, None)  # audio still arrives, it is just ignored
    mic.resume()
    mic.get_frame(0.001)
    assert mic._stream is stream

    mic.stop()
    clock[0] += 10
    mic.get_frame(0.001)
    assert mic._stream is None


def test_returned_frames_come_first():
    mic = AudioStreamManager()
    mic._audio_callback(b"c", 1, None, None)
    mic.put_back([b"a", b"b"])
    assert [mic.get_frame(0.001) for _ in range(3)] == [b"a", b"b", b"c"]

    mic.put_back([b"a"])
    mic.pause()
    assert mic.get_frame(0) is None
