"""Speech-to-text using Vosk, with grammar-restricted and open-vocabulary modes."""

import json
import logging
import time
from pathlib import Path
from typing import AbstractSet, Any, Callable, Dict, List, Optional, Sequence, Tuple

from vosk import KaldiRecognizer, Model, SetLogLevel

from cedric.core.isolated import IsolatedRecognizer

logger = logging.getLogger("cedric.stt")

MODELS_DIR = Path(__file__).resolve().parents[2] / "models"
DEFAULT_MODEL = "vosk-model-small-en-us-0.15"


def _clean_text(result_json: str) -> str:
    """Extracts the text from a Vosk result, without the '[unk]' tokens for unrecognised words."""
    raw = json.loads(result_json).get("text", "")
    if raw:
        logger.info(f"Heard: '{raw}'")
    return _strip_unknown(raw)


def _strip_unknown(text: str) -> str:
    return " ".join(text.replace("[unk]", " ").split())


def _after_keyword(words: List[str], keywords: AbstractSet[str]) -> str:
    """Returns what follows the last keyword, or an empty string if there is none."""
    last = max((i for i, word in enumerate(words) if word in keywords), default=len(words))
    return " ".join(words[last + 1:])


class VoskSTT:
    """Vosk speech recognition."""

    # Seconds of silence that end an utterance, and the longest utterance allowed
    END_SILENCE_SEC = 1.2
    MAX_UTTERANCE_SEC = 15.0

    # Frames (of 32 ms) to hand back when stop_waiting() ends the wait. Speech may just have
    # begun, and the recognizer for the next vocabulary would miss it. Never do this when the
    # same recognizer goes on: Vosk keeps undecoded audio and would hear it twice.
    PUT_BACK_FRAMES = 10

    # Always in the grammar, whatever the commands or folder contents are
    CONTROL_WORDS = (
        "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "zero",
        "yes", "no", "cancel", "stop", "exit", "done", "back", "up", "more", "help",
        "open", "launch", "start", "go", "to", "read", "show", "this", "folder", "files",
        "[unk]",
    )

    def __init__(self, model_path: Optional[str] = None, model_name: str = DEFAULT_MODEL, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self._grammar_json: Optional[str] = None  # None = open vocabulary
        # Recognizers in this process are kept and reused, because creating many of them
        # crashes libvosk. Vocabularies that keep changing belong in the isolated one.
        self._recognizers: Dict[Optional[str], Any] = {}
        self._use_isolated = False

        SetLogLevel(-1)  # suppress noisy Vosk C++ logs
        path = Path(model_path) if model_path else MODELS_DIR / model_name
        if path.is_dir():
            logger.info(f"Loading Vosk model from {path}")
            self.model = Model(str(path))
        else:
            logger.info(f"Vosk model not found at {path}. Looking up '{model_name}' (may download it)...")
            self.model = Model(model_name=model_name)
        self._isolated = IsolatedRecognizer(str(path.resolve()) if path.is_dir() else model_name, sample_rate)

    def set_grammar(self, phrases: List[str], isolated: bool = False) -> None:
        """Restricts recognition to these phrases and their words. An empty list means open vocabulary.

        Use isolated=True for vocabularies that keep changing. Its worker process runs until
        the next call without it.
        """
        cleaned = {p.strip().lower() for p in phrases} - {""}
        words = {w for p in cleaned for w in p.split()}
        self._grammar_json = json.dumps(sorted(cleaned | words | set(self.CONTROL_WORDS))) if cleaned else None
        self._use_isolated = isolated and bool(cleaned)
        if self._use_isolated:
            self._isolated.set_grammar(self._grammar_json)
        elif not isolated:
            self._isolated.close()

    def close(self) -> None:
        self._isolated.close()

    def _get_recognizer(self, use_grammar: bool = True) -> Any:
        """Returns a clean recognizer for the active grammar, reusing an earlier one if possible."""
        if use_grammar and self._use_isolated:
            rec = self._isolated
        else:
            key = self._grammar_json if use_grammar else None
            if key not in self._recognizers:
                self._recognizers[key] = KaldiRecognizer(self.model, self.sample_rate, *([key] if key else []))
            rec = self._recognizers[key]
        rec.Reset()
        return rec

    def recognize_after_wake_word(
        self,
        audio_stream_manager,
        lead_in: Sequence[bytes],
        keywords: AbstractSet[str],
        grace_sec: float,
        abort: Callable[[], bool] = lambda: False,
    ) -> str:
        """Returns a command said in one breath with the wake word ("Cedric, open GitHub").

        lead_in is the audio up to now, wake word included. Returns an empty string if no
        command starts within grace_sec, or if abort() says so. The keywords must be part of the grammar.
        """
        rec = self._get_recognizer()
        waiting = list(lead_in)
        start_time = time.monotonic()
        last_speech_time = None
        heard: List[str] = []

        while True:
            now = time.monotonic()
            if abort():
                rec.FinalResult()
                return ""
            if last_speech_time is None and not waiting and now - start_time > grace_sec:
                return ""
            if last_speech_time is not None and now - last_speech_time > self.END_SILENCE_SEC:
                break
            if now - start_time > self.MAX_UTTERANCE_SEC:
                break

            frame = waiting.pop(0) if waiting else audio_stream_manager.get_frame(timeout=0.05)
            if not frame:
                continue
            if rec.AcceptWaveform(frame):
                heard += _clean_text(rec.Result()).split()
                if _after_keyword(heard, keywords):
                    return _after_keyword(heard, keywords)
            else:
                partial = _strip_unknown(json.loads(rec.PartialResult()).get("partial", "")).split()
                if _after_keyword(heard + partial, keywords):
                    last_speech_time = now

        return _after_keyword(heard + _clean_text(rec.FinalResult()).split(), keywords)

    def recognize_stream(
        self,
        audio_stream_manager,
        silence_timeout_sec: float = 5.0,
        stop_waiting: Callable[[], bool] = lambda: False,
        abort: Callable[[], bool] = lambda: False,
    ) -> Tuple[str, bool]:
        """Listens until an utterance ends. Returns (transcript, timed_out).

        Also returns ("", True) when stop_waiting() says so, unless speech has begun. The
        caller is expected to change the vocabulary then. abort() ends it in any case, even
        in the middle of speech, and what was said is dropped.

        Uses the grammar first; if that yields nothing usable, the same audio is
        retried once with open vocabulary.
        """
        rec = self._get_recognizer()
        start_time = time.monotonic()
        last_speech_time = None
        captured_frames = []

        while True:
            now = time.monotonic()

            if abort():
                rec.FinalResult()  # otherwise the next utterance begins with this audio
                return "", True
            if last_speech_time is None and now - start_time > silence_timeout_sec:
                logger.info("Speech recognition timed out (initial silence).")
                return "", True
            if last_speech_time is None and stop_waiting():
                audio_stream_manager.put_back(captured_frames[-self.PUT_BACK_FRAMES:])
                return "", True
            if last_speech_time is not None and now - last_speech_time > self.END_SILENCE_SEC:
                break
            if now - start_time > self.MAX_UTTERANCE_SEC:
                break

            frame = audio_stream_manager.get_frame(timeout=0.05)
            if not frame:
                continue
            captured_frames.append(frame)

            if rec.AcceptWaveform(frame):
                text = _clean_text(rec.Result())
                if text:
                    return text, False
            elif json.loads(rec.PartialResult()).get("partial"):
                # Not "now": restarting a crashed worker takes time, which is not silence
                last_speech_time = time.monotonic()

        text = _clean_text(rec.FinalResult())
        if not text and captured_frames:
            logger.info("Grammar recognition returned nothing. Retrying with open vocabulary...")
            open_rec = self._get_recognizer(use_grammar=False)
            for frame in captured_frames:
                open_rec.AcceptWaveform(frame)
            text = _clean_text(open_rec.FinalResult())
        return text, False
