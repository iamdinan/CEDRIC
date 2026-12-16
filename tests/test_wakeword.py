"""Unit tests for VoskWakeWordEngine."""

import pytest
from cedric.core.wakeword import VoskWakeWordEngine
from tests.test_stt import synthesize


@pytest.fixture(scope="module")
def engine(stt):
    return VoskWakeWordEngine(stt.model)


def test_keyword_matching(engine):
    assert engine.is_available
    for text in ("cedric", "hey cedric", "cedrick", "[unk] cedrick"):
        assert engine._matches(text), text
    for text in ("", "hello world", "computer"):
        assert not engine._matches(text), text


def test_silence_does_not_trigger(engine):
    assert engine.process_frame(b"\x00" * 1024) is False


def test_recent_audio_is_kept_and_bounded(engine):
    engine.take_recent_audio()
    for _ in range(200):
        engine.process_frame(b"\x00" * 1024)
    audio = b"".join(engine.take_recent_audio())
    assert 0 < len(audio) <= engine.RECENT_SEC * 32000
    assert engine.take_recent_audio() == []


@pytest.mark.parametrize("said, expected", [
    ("Cedric", True), ("Hey Cedric", True), ("Cedric open youtube", True),
    ("Frederick", False), ("secret", False), ("cedar", False), ("he said it", False), ("said rick", False),
])
def test_similar_words_do_not_trigger(engine, said, expected):
    engine._recognizer.Reset()
    assert any([engine.process_frame(frame) for frame in synthesize(said)]) is expected
