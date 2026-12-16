"""Unit tests for VoskWakeWordEngine."""

import pytest
from cedric.core.wakeword import VoskWakeWordEngine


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
