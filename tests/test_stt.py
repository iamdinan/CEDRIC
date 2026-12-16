"""Tests for recognizer reuse in VoskSTT."""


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


def test_recognizer_cache_is_bounded(stt, monkeypatch):
    monkeypatch.setattr(stt, "MAX_CACHED_RECOGNIZERS", 2)
    for phrase in ("one", "two", "three"):
        stt.set_grammar([phrase + " folder"])
        stt._get_recognizer()
    assert len(stt._recognizers) == 2
