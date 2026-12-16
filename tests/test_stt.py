"""Tests for recognizer reuse, the crash-proof worker and one-breath commands."""

import time

import pytest
import win32com.client


def synthesize(text):
    """Returns speech from the Windows voice as frames, followed by silence."""
    voice = win32com.client.Dispatch("SAPI.SpVoice")
    stream = win32com.client.Dispatch("SAPI.SpMemoryStream")
    stream.Format.Type = 18  # 16 kHz, 16-bit, mono
    voice.AudioOutputStream = stream
    voice.Speak(text)
    audio = bytes(stream.GetData()) + bytes(32000 * 2)
    return [audio[i:i + 1024] for i in range(0, len(audio), 1024)]


class FakeMic:
    def __init__(self, frames, on_frame=lambda index: None):
        self.frames = list(frames)
        self.on_frame = on_frame
        self.index = 0

    def get_frame(self, timeout=0.1):
        self.on_frame(self.index)
        self.index += 1
        return self.frames.pop(0) if self.frames else None

    def put_back(self, frames):
        self.frames[:0] = frames


def test_recognizer_is_reused(stt):
    """Regression: a new recognizer per utterance eventually crashes libvosk."""
    stt.set_grammar(["open youtube"])
    first = stt._get_recognizer()
    assert stt._get_recognizer() is first

    stt.set_grammar(["some folder"])
    assert stt._get_recognizer() is not first

    stt.set_grammar(["open youtube"])
    assert stt._get_recognizer() is first
    assert stt._get_recognizer(use_grammar=False) is stt._get_recognizer(use_grammar=False)


@pytest.fixture
def folder_grammar(stt):
    stt.set_grammar(["final report", "open final report", "holiday photos"], isolated=True)
    yield
    stt.set_grammar(["yes"])


def test_changing_vocabularies_use_the_worker(stt, folder_grammar):
    before = len(stt._recognizers)
    text, _ = stt.recognize_stream(FakeMic(synthesize("open final report")))
    assert text == "open final report"
    assert len(stt._recognizers) == before

    process = stt._isolated._process
    assert process.poll() is None
    stt.set_grammar(["yes"])  # leaving Explorer mode ends the worker
    assert process.wait(timeout=5) is not None


@pytest.mark.parametrize("restart_delay", [0, 1.5])
def test_worker_crash_in_mid_utterance_is_survived(stt, folder_grammar, monkeypatch, restart_delay):
    """Regression: a restart longer than END_SILENCE_SEC used to cut off the rest."""
    start = stt._isolated._start
    monkeypatch.setattr(stt._isolated, "_start", lambda: (time.sleep(restart_delay), start()))
    killed = []

    def kill_once(index):
        if index == 20:
            killed.append(stt._isolated._process)
            killed[0].kill()

    text, _ = stt.recognize_stream(FakeMic(synthesize("open final report"), kill_once))
    assert killed
    assert text == "open final report"


def test_worker_that_keeps_crashing_gives_up(stt, folder_grammar, monkeypatch):
    stt._isolated.close()
    monkeypatch.setattr(stt._isolated, "_args", [stt._isolated._args[0], "-c", ""])
    with pytest.raises(RuntimeError):
        stt._isolated.Reset()


@pytest.mark.parametrize("said, expected", [
    ("Cedric, open youtube", "open youtube"),
    ("Cedric", ""),
    ("open youtube", ""),  # without the wake word it is not a command
])
def test_command_in_one_breath_with_the_wake_word(stt, said, expected):
    stt.set_grammar(["open youtube", "youtube", "cedric", "cedrick"])
    frames = synthesize(said)
    text = stt.recognize_after_wake_word(FakeMic(frames[20:]), frames[:20], {"cedric", "cedrick"}, grace_sec=0.6)
    assert text == expected


def test_vocabulary_change_does_not_clip_speech(stt):
    """The wait may end when speech has begun, but Vosk has not reported it yet."""
    frames = synthesize("open youtube")
    for interrupt_at in (3, 6, 9, 12):
        stt.set_grammar(["open github", "github"])
        mic = FakeMic(frames)
        if stt.recognize_stream(mic, stop_waiting=lambda: mic.index >= interrupt_at) != ("", True):
            break  # Vosk had noticed the speech, so the wait was not interrupted
        stt.set_grammar(["open youtube", "youtube"])
        stt._get_recognizer().FinalResult()  # a new recognizer holds no audio from before
        assert stt.recognize_stream(mic) == ("open youtube", False)


def test_abort_drops_what_was_said(stt):
    """A click ends listening at once, and the next utterance must not contain the old audio."""
    stt.set_grammar(["open youtube", "open github"])
    mic = FakeMic(synthesize("open github"))
    assert stt.recognize_stream(mic, abort=lambda: mic.index >= 20) == ("", True)
    assert mic.index == 20
    assert stt.recognize_stream(FakeMic(synthesize("open youtube"))) == ("open youtube", False)
