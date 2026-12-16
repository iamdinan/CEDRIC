"""Wake word detection and the push-to-talk hotkey."""

import json
import logging
from typing import Any, Callable, Optional

from pynput import keyboard
from vosk import KaldiRecognizer

logger = logging.getLogger("cedric.wakeword")


class VoskWakeWordEngine:
    """Offline wake word detection using Vosk with a constrained grammar."""

    def __init__(self, model: Any, keyword: str = "cedric", sample_rate: int = 16000):
        keyword = keyword.strip().lower()
        self._keywords = {keyword}
        if keyword == "cedric":
            self._keywords.add("cedrick")  # the spelling Vosk usually returns
        self._recognizer = None
        try:
            grammar = json.dumps(sorted(self._keywords | {"hey", "[unk]"}))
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

    def _matches(self, text: str) -> bool:
        return not self._keywords.isdisjoint(text.lower().split())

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
