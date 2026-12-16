"""Connects the assistant with the on-screen interface, which run in different threads.

The assistant publishes a View; the interface polls it. Clicks come back as the words the
user could have said instead, so they go through the same checks as speech. Neither side
needs the other: without an interface nobody reads the view and no clicks arrive.
"""

import threading
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Optional, Tuple


class Phase(Enum):
    STARTING = "starting"
    IDLE = "idle"  # waiting for the wake word
    ASLEEP = "asleep"  # ignoring the wake word
    LISTENING = "listening"
    SPEAKING = "speaking"
    STOPPED = "stopped"


class Request(Enum):
    LISTEN = "listen"
    SLEEP = "sleep"
    WAKE = "wake"


@dataclass(frozen=True)
class Choice:
    label: str
    answer: str  # what the user could say instead of clicking


@dataclass(frozen=True)
class View:
    """Everything the interface shows."""

    phase: Phase = Phase.STARTING
    heard: str = ""
    reply: str = ""
    folder: str = ""  # set in File Explorer mode
    choices: Tuple[Choice, ...] = ()
    dismiss: Optional[str] = None  # the answer that the close button gives; None hides it
    prompt: int = 0
    mic_lost: bool = False


class UiBridge:
    def __init__(self):
        self._lock = threading.Lock()
        self._answer: Optional[str] = None
        self._request: Optional[Request] = None
        self.view = View()
        self.quit_requested = False

    # --- Called by the assistant ---

    def show(self, **changes: Any) -> None:
        """Changes the view. A question on screen stays open."""
        with self._lock:
            self.view = replace(self.view, **changes)

    def prompt(self, **changes: Any) -> None:
        """Changes the view and begins a new prompt: clicks on the previous one no longer count."""
        with self._lock:
            self._answer = None
            self.view = replace(self.view, prompt=self.view.prompt + 1, **changes)

    def idle(self, asleep: bool, mic_lost: bool) -> None:
        """Shows that Cedric is waiting. Called all the time, so it does little if nothing changed."""
        phase = Phase.ASLEEP if asleep else Phase.IDLE
        if self.view.phase is not phase:
            self.prompt(phase=phase, folder="", choices=(), dismiss=None)
        if self.view.mic_lost != mic_lost:
            self.show(mic_lost=mic_lost)

    def is_interrupted(self) -> bool:
        """True if Cedric should stop talking or listening, because of a click."""
        return self.quit_requested or self._answer is not None

    def take_answer(self) -> Optional[str]:
        """Returns the answer the user clicked, or None. It can be empty: the close button."""
        with self._lock:
            answer, self._answer = self._answer, None
            if answer is not None:
                self.view = replace(self.view, prompt=self.view.prompt + 1, choices=(), dismiss=None)
            return answer

    def take_request(self) -> Optional[Request]:
        with self._lock:
            request, self._request = self._request, None
            return request

    # --- Called by the interface ---

    def answer(self, prompt: int, text: str) -> None:
        """Answers a prompt. Ignored if Cedric has moved on, so that a late click on "Yes"
        never confirms the next question."""
        with self._lock:
            if prompt == self.view.prompt:
                self._answer = text

    def request(self, request: Request) -> None:
        with self._lock:
            if request is Request.LISTEN and self.view.phase not in (Phase.IDLE, Phase.ASLEEP):
                return  # like the hotkey
            self._request = request

    def quit(self) -> None:
        self.quit_requested = True
