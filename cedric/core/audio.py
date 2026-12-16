"""Microphone capture and feedback beeps."""

import logging
import queue
import threading
import winsound
from typing import Optional

import sounddevice as sd

logger = logging.getLogger("cedric.audio")


def _beep(frequency: int, duration_ms: int) -> None:
    try:
        winsound.Beep(frequency, duration_ms)
    except RuntimeError as e:
        logger.debug(f"Beep failed: {e}")


def play_wake_beep(frequency: int = 1000, duration_ms: int = 80, async_play: bool = True) -> None:
    """Plays a short beep to signal that Cedric is listening."""
    if async_play:
        threading.Thread(target=_beep, args=(frequency, duration_ms), daemon=True).start()
    else:
        _beep(frequency, duration_ms)


class AudioStreamManager:
    """Manages the sounddevice microphone stream and its frame queue."""

    def __init__(
        self,
        sample_rate: int = 16000,
        frame_length: int = 512,
        channels: int = 1,
        max_queue_size: int = 100,
    ):
        self.sample_rate = sample_rate
        self.frame_length = frame_length
        self.channels = channels
        self.frame_queue: queue.Queue[bytes] = queue.Queue(maxsize=max_queue_size)
        self.is_paused = False
        self._stream: Optional[sd.RawInputStream] = None

    def _audio_callback(self, indata, frames, time_info, status):
        if status:
            logger.debug(f"Audio stream status: {status}")
        if self.is_paused:
            return
        if self.frame_queue.full():
            self.get_frame(timeout=0)  # drop the oldest frame to avoid latency buildup
        try:
            self.frame_queue.put_nowait(bytes(indata))
        except queue.Full:
            pass

    def start(self) -> bool:
        """Starts the audio capture stream."""
        try:
            self._stream = sd.RawInputStream(
                samplerate=self.sample_rate,
                blocksize=self.frame_length,
                dtype="int16",
                channels=self.channels,
                callback=self._audio_callback,
            )
            self._stream.start()
            logger.info(f"Audio stream started: {self.sample_rate}Hz, frame={self.frame_length}.")
            return True
        except Exception as e:
            logger.error(f"Failed to start audio stream: {e}", exc_info=True)
            self._stream = None
            return False

    def stop(self) -> None:
        """Stops the audio capture stream."""
        if self._stream:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as e:
                logger.debug(f"Error closing audio stream: {e}")
            self._stream = None
        logger.info("Audio stream stopped.")

    def pause(self) -> None:
        """Stops collecting frames and drops buffered ones (used while Cedric speaks)."""
        self.is_paused = True
        while self.get_frame(timeout=0) is not None:
            pass

    def resume(self) -> None:
        """Resumes frame collection."""
        self.is_paused = False

    def get_frame(self, timeout: float = 0.1) -> Optional[bytes]:
        """Gets the next PCM audio frame from the queue."""
        try:
            return self.frame_queue.get(block=timeout > 0, timeout=timeout or None)
        except queue.Empty:
            return None
