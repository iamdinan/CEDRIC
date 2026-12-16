"""Microphone capture and feedback beeps."""

import logging
import queue
import threading
import time
import winsound
from collections import deque
from typing import Deque, List, Optional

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

    # A working stream delivers audio all the time, even when it is quiet. If nothing has
    # arrived for this long the microphone is gone; reopening it is tried this often.
    LOST_AFTER_SEC = 3.0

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
        self._returned: Deque[bytes] = deque()  # comes before frame_queue
        self.is_paused = False
        self._stream: Optional[sd.RawInputStream] = None
        self._is_started = False
        self._is_lost = False
        self._last_alive = 0.0  # when audio last arrived, or when opening was last tried

    def _audio_callback(self, indata, frames, time_info, status):
        self._last_alive = time.monotonic()
        if status:
            logger.debug(f"Audio stream status: {status}")
        if self.is_paused:
            return
        if self.frame_queue.full():
            self._next_queued(timeout=0)  # drop the oldest frame to avoid latency buildup
        try:
            self.frame_queue.put_nowait(bytes(indata))
        except queue.Full:
            pass

    @property
    def is_lost(self) -> bool:
        """True while there is no working microphone."""
        return self._is_lost

    def start(self) -> bool:
        """Starts the audio capture stream. If that fails, get_frame keeps trying."""
        self._is_started = True
        if self._open_stream():
            logger.info(f"Audio stream started: {self.sample_rate}Hz, frame={self.frame_length}.")
            return True
        self._is_lost = True
        return False

    def _open_stream(self) -> bool:
        self._last_alive = time.monotonic()
        try:
            self._stream = sd.RawInputStream(
                samplerate=self.sample_rate,
                blocksize=self.frame_length,
                dtype="int16",
                channels=self.channels,
                callback=self._audio_callback,
            )
            self._stream.start()
            return True
        except Exception as e:
            # While the microphone stays away this repeats every few seconds, so log it once
            logger.log(logging.DEBUG if self._is_lost else logging.ERROR, f"Failed to start audio stream: {e}")
            self._close_stream()
            return False

    def _close_stream(self) -> None:
        stream, self._stream = self._stream, None
        if stream:
            try:
                stream.abort()
                stream.close()
            except Exception as e:
                logger.debug(f"Error closing audio stream: {e}")

    def stop(self) -> None:
        """Stops the audio capture stream."""
        self._is_started = False
        self._close_stream()
        logger.info("Audio stream stopped.")

    def _reconnect_if_lost(self) -> None:
        """Reopens the microphone if it has stopped delivering audio."""
        if not self._is_started or time.monotonic() - self._last_alive < self.LOST_AFTER_SEC:
            return
        if not self._is_lost:
            logger.warning("The microphone stopped delivering audio. Trying to reconnect...")
            self._is_lost = True
        self._close_stream()
        try:
            # PortAudio only looks for devices when it starts
            sd._terminate()
            sd._initialize()
        except Exception as e:
            logger.debug(f"Could not restart PortAudio: {e}")
        if self._open_stream():
            self._is_lost = False
            logger.info("Microphone stream reopened.")

    def pause(self) -> None:
        """Stops collecting frames and drops buffered ones (used while Cedric speaks)."""
        self.is_paused = True
        self._returned.clear()
        while self.get_frame(timeout=0) is not None:
            pass

    def resume(self) -> None:
        """Resumes frame collection."""
        self.is_paused = False

    def get_frame(self, timeout: float = 0.1) -> Optional[bytes]:
        """Gets the next PCM audio frame from the queue."""
        if self._returned:
            return self._returned.popleft()
        return self._next_queued(timeout)

    def put_back(self, frames: List[bytes]) -> None:
        """Returns frames, so that the next get_frame calls deliver them again."""
        self._returned.extendleft(reversed(frames))

    def _next_queued(self, timeout: float) -> Optional[bytes]:
        try:
            return self.frame_queue.get(block=timeout > 0, timeout=timeout or None)
        except queue.Empty:
            if timeout > 0:  # not from the audio callback or pause()
                self._reconnect_if_lost()
            return None
