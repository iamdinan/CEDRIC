"""Tests for quitting, one-breath commands and the single instance check."""

from unittest.mock import MagicMock

import pytest
import cedric.main as main_module
from cedric.core.router import RoutingResult
from cedric.main import CedricAssistant
from cedric.ui.bridge import UiBridge


@pytest.fixture
def assistant(monkeypatch):
    monkeypatch.setattr(main_module, "play_wake_beep", lambda *args, **kwargs: None)
    a = CedricAssistant.__new__(CedricAssistant)  # skip loading models and devices
    for name in ("speaker", "audio_manager", "stt", "router", "wakeword_engine"):
        setattr(a, name, MagicMock())
    a.ui = UiBridge()
    a.state = a.STATE_IDLE
    a.is_running = True
    a.sleep_paused = a._wake_requested = False
    a.pending_command = a._last_wake_reply = None
    a.spoken_reply = True
    a.wake_grace = 0.6
    return a


@pytest.mark.parametrize("answer, still_running", [("yes", False), ("no", True), ("", True)])
def test_quit_needs_a_yes(assistant, answer, still_running):
    assistant._handle_meta_action("quit")
    assert assistant.is_running
    assert assistant.state == assistant.STATE_AWAITING_CONFIRMATION

    assistant.stt.recognize_stream.return_value = (answer, not answer)
    assistant._handle_confirmation_state()
    assert assistant.is_running is still_running


def test_one_breath_command_skips_the_wake_reply(assistant):
    assistant.stt.recognize_after_wake_word.return_value = "open youtube"
    assistant.router.route.return_value = RoutingResult("meta", meta_action="cancel")
    assistant._handle_idle_state()
    assert assistant.state == assistant.STATE_IDLE
    assistant.speaker.speak.assert_called_once_with("Cancelled.")


@pytest.mark.parametrize("heard", ["", "mumble"])
def test_wake_word_alone_gets_the_usual_reply(assistant, heard):
    assistant.stt.recognize_after_wake_word.return_value = heard
    assistant.router.route.return_value = RoutingResult("no_match")
    assistant._handle_idle_state()
    assert assistant.state == assistant.STATE_LISTENING
    assert assistant.speaker.speak.call_args[0][0] in assistant.WAKE_RESPONSES


def test_wake_reply_can_be_turned_off(assistant):
    assistant.spoken_reply = False
    assistant._start_listening()
    assert assistant.state == assistant.STATE_LISTENING
    assistant.speaker.speak.assert_not_called()


def test_only_one_instance():
    first = main_module._claim_single_instance("CedricTest")
    assert first is not None
    assert main_module._claim_single_instance("CedricTest") is None
    main_module.win32api.CloseHandle(first)
    again = main_module._claim_single_instance("CedricTest")
    assert again is not None
    main_module.win32api.CloseHandle(again)
