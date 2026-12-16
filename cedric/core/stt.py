"""Speech-to-text using Vosk, with grammar-restricted and open-vocabulary modes."""

import json
import logging
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, List, Optional, Tuple

from vosk import KaldiRecognizer, Model, SetLogLevel

logger = logging.getLogger("cedric.stt")

MODELS_DIR = Path(__file__).resolve().parents[2] / "models"
DEFAULT_MODEL = "vosk-model-small-en-us-0.15"


def _clean_text(result_json: str) -> str:
    """Extracts the text from a Vosk result, without the '[unk]' tokens for unrecognised words."""
    raw = json.loads(result_json).get("text", "")
    if raw:
        logger.info(f"Heard: '{raw}'")
    return " ".join(raw.replace("[unk]", " ").split())


class VoskSTT:
    """Vosk speech recognition."""

    # Creating KaldiRecognizers repeatedly eventually crashes the whole process inside
    # libvosk (an access violation Python cannot catch), so they are kept and reused.
    MAX_CACHED_RECOGNIZERS = 8

    # Seconds of silence that end an utterance, and the longest utterance allowed
    END_SILENCE_SEC = 1.2
    MAX_UTTERANCE_SEC = 15.0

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
        self._recognizers: "OrderedDict[Optional[str], Any]" = OrderedDict()

        SetLogLevel(-1)  # suppress noisy Vosk C++ logs
        path = Path(model_path) if model_path else MODELS_DIR / model_name
        if path.is_dir():
            logger.info(f"Loading Vosk model from {path}")
            self.model = Model(str(path))
        else:
            logger.info(f"Vosk model not found at {path}. Looking up '{model_name}' (may download it)...")
            self.model = Model(model_name=model_name)

    def set_grammar(self, phrases: List[str]) -> None:
        """Restricts recognition to these phrases and their words. An empty list means open vocabulary."""
        cleaned = {p.strip().lower() for p in phrases} - {""}
        if not cleaned:
            self._grammar_json = None
            return
        words = {w for p in cleaned for w in p.split()}
        self._grammar_json = json.dumps(sorted(cleaned | words | set(self.CONTROL_WORDS)))

    def _get_recognizer(self, use_grammar: bool = True) -> Any:
        """Returns a clean recognizer for the active grammar, reusing an earlier one if possible."""
        key = self._grammar_json if use_grammar else None
        rec = self._recognizers.get(key)
        if rec is not None:
            self._recognizers.move_to_end(key)
            rec.Reset()
            return rec

        rec = KaldiRecognizer(self.model, self.sample_rate, *([key] if key else []))
        self._recognizers[key] = rec
        while len(self._recognizers) > self.MAX_CACHED_RECOGNIZERS:
            self._recognizers.popitem(last=False)
        return rec

    def recognize_stream(self, audio_stream_manager, silence_timeout_sec: float = 5.0) -> Tuple[str, bool]:
        """Listens until an utterance ends. Returns (transcript, timed_out).

        Uses the grammar first; if that yields nothing usable, the same audio is
        retried once with open vocabulary.
        """
        rec = self._get_recognizer()
        start_time = time.monotonic()
        last_speech_time = None
        captured_frames = []

        while True:
            now = time.monotonic()

            if last_speech_time is None and now - start_time > silence_timeout_sec:
                logger.info("Speech recognition timed out (initial silence).")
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
                last_speech_time = now

        text = _clean_text(rec.FinalResult())
        if not text and captured_frames:
            logger.info("Grammar recognition returned nothing. Retrying with open vocabulary...")
            open_rec = self._get_recognizer(use_grammar=False)
            for frame in captured_frames:
                open_rec.AcceptWaveform(frame)
            text = _clean_text(open_rec.FinalResult())
        return text, False
