"""Wake word detection and the push-to-talk hotkey."""

import json
import logging
from collections import deque
from typing import Any, Callable, Deque, List, Optional

from pynput import keyboard
from vosk import KaldiRecognizer

logger = logging.getLogger("cedric.wakeword")


class VoskWakeWordEngine:
    """Offline wake word detection using Vosk with a constrained grammar."""

    # Without these, everything that sounds a little like "Cedric" is heard as "Cedric",
    # because the grammar offers nothing closer.
    DECOYS = (
        "said rick", "said", "rick", "eric", "derek", "frederick", "patrick", "electric", "credit", "critic",
        "cedar", "secret", "metric", "generic", "set", "trick", "read", "red", "sad",
    )

    # How much audio to keep, so that a command said right after the wake word is not lost
    RECENT_SEC = 1.5

    def __init__(self, model: Any, keyword: str = "cedric", sample_rate: int = 16000):
        keyword = keyword.strip().lower()
        self.keywords = {keyword}
        decoys = set()
        if keyword == "cedric":
            self.keywords.add("cedrick")  # the spelling Vosk usually returns
            decoys.update(self.DECOYS)
        self._recent: Deque[bytes] = deque()
        self._recent_bytes = int(self.RECENT_SEC * sample_rate) * 2  # 16-bit samples
        self._recognizer = None
        try:
            grammar = json.dumps(sorted(self.keywords | decoys | {"hey", "[unk]"}))
            self._recognizer = KaldiRecognizer(model, sample_rate, grammar)
            logger.info(f"Vosk wake word engine initialized (keyword: '{keyword}').")
        except Exception as e:
            logger.error(f"Failed to initialize Vosk wake word engine: {e}", exc_info=True)

    @property
    def is_available(self) -> bool:
        return self._recognizer is not None

    def process_frame(self, pcm_bytes: bytes) -> bool:
        """Processes a frame of 16-bit mono audio. Returns True if the wake word was heard."""
        if self._recognizer is None or not pcm_bytes:
            return False

        self._recent.append(pcm_bytes)
        while sum(map(len, self._recent)) > self._recent_bytes:
            self._recent.popleft()

        try:
            if self._recognizer.AcceptWaveform(pcm_bytes):
                text = json.loads(self._recognizer.Result()).get("text", "")
            else:
                text = json.loads(self._recognizer.PartialResult()).get("partial", "")
            if self._matches(text):
                logger.info(f"Wake word detected: '{text}'")
                self._recognizer.Reset()
                return True
        except Exception as e:
            logger.debug(f"Wake word process_frame error: {e}")
        return False

    def take_recent_audio(self) -> List[bytes]:
        """Returns the last frames, wake word included, and forgets them."""
        frames = list(self._recent)
        self._recent.clear()
        return frames

    def _matches(self, text: str) -> bool:
        return not self.keywords.isdisjoint(text.lower().split())

    def close(self) -> None:
        self._recognizer = None


class PushToTalkTrigger:
    """Global hotkey listener (e.g. "ctrl+alt+space")."""

    _NAMED_KEYS = {"ctrl", "alt", "shift", "space", "cmd", "win"}

    def __init__(self, hotkey_str: str, on_trigger: Callable[[], None]):
        self.hotkey_str = hotkey_str
        self.on_trigger = on_trigger
        self._listener: Optional[keyboard.GlobalHotKeys] = None

    def _handle_hotkey(self) -> None:
        logger.info(f"Push-to-talk hotkey '{self.hotkey_str}' triggered.")
        self.on_trigger()

    def start(self) -> None:
        # pynput expects named keys in angle brackets: <ctrl>+<alt>+<space>
        keys = [k.strip() for k in self.hotkey_str.lower().split("+")]
        hotkey = "+".join(f"<{k}>" if k in self._NAMED_KEYS else k for k in keys)
        try:
            self._listener = keyboard.GlobalHotKeys({hotkey: self._handle_hotkey})
            self._listener.start()
            logger.info(f"Push-to-talk hotkey listener active on {self.hotkey_str}")
        except Exception as e:
            logger.error(f"Failed to start push-to-talk listener: {e}", exc_info=True)

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None
