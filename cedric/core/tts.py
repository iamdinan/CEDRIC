"""Text-to-speech through Windows SAPI5."""

import logging
import math
import time
from typing import Callable, Optional

import win32com.client

logger = logging.getLogger("cedric.tts")


def _wpm_to_sapi_rate(wpm: float) -> int:
    """Maps words per minute onto SAPI's -10..10 scale."""
    return max(-10, min(10, int(math.log(max(wpm, 1) / 156.63, 1.11))))


class SapiSpeaker:
    """Windows SAPI5 voice, driven directly through COM.

    Do not swap this for pyttsx3: version 2.99 cancels every utterance after the
    first one, which leaves Cedric mute and re-opens the microphone immediately.
    """

    # SpeechVoiceSpeakFlags
    _SPEAK_ASYNC = 1
    _PURGE_BEFORE_SPEAK = 2
    _IS_NOT_XML = 16

    def __init__(
        self,
        rate: int = 185,
        volume: float = 1.0,
        voice_id: Optional[str] = None,
        on_start: Callable[[str], None] = lambda text: None,
        on_finish: Callable[[], None] = lambda: None,
        should_stop: Callable[[], bool] = lambda: False,
    ):
        self.rate = rate
        self.volume = volume
        self.voice_id = voice_id
        self.on_start = on_start
        self.on_finish = on_finish
        self.should_stop = should_stop
        self._voice = None
        self._init_voice()

    def _init_voice(self) -> None:
        try:
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            if self.voice_id:
                match = next((v for v in voice.GetVoices() if v.Id == self.voice_id), None)
                if match is not None:
                    voice.Voice = match
                else:
                    logger.warning(f"Voice '{self.voice_id}' not found. Using the default voice.")
            voice.Rate = _wpm_to_sapi_rate(self.rate)
            voice.Volume = max(0, min(100, round(self.volume * 100)))
            self._voice = voice
            logger.info("Initialized SAPI5 speaker.")
        except Exception as e:
            logger.error(f"Failed to initialize SAPI5 speaker: {e}", exc_info=True)

    def speak(self, text: str) -> None:
        """Speaks the text and blocks until it has finished, or should_stop() says so."""
        if not text:
            return

        logger.info(f"Speaking: '{text}'")
        self.on_start(text)
        try:
            if self._voice is None:
                self._init_voice()
            if self._voice is not None and not self.should_stop():
                self._speak_and_wait(text)
        except Exception as e:
            logger.error(f"Error during TTS speak: {e}", exc_info=True)
            self._voice = None  # re-initialize on the next call
        finally:
            self.on_finish()

    def _speak_and_wait(self, text: str) -> None:
        # Asynchronous with a deadline, so a hung audio device cannot freeze Cedric
        deadline = time.monotonic() + 10 + 0.3 * len(text)
        self._voice.Speak(text, self._SPEAK_ASYNC | self._IS_NOT_XML)
        while not self._voice.WaitUntilDone(50):
            is_late = time.monotonic() > deadline
            if is_late:
                logger.error("Speech did not finish in time. Cancelling it.")
            if is_late or self.should_stop():
                self._voice.Speak("", self._SPEAK_ASYNC | self._PURGE_BEFORE_SPEAK)
                return
