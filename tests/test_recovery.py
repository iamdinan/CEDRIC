"""Tests that errors in the main loop are logged and survived."""

from unittest.mock import MagicMock
import pytest
import cedric.main as main_module
from cedric.main import CedricAssistant


@pytest.fixture
def assistant(monkeypatch):
    monkeypatch.setattr(main_module.time, "sleep", lambda s: None)
    a = CedricAssistant.__new__(CedricAssistant)  # skip loading models and devices
    a.speaker = MagicMock()
    a.audio_manager = MagicMock()
    a.explorer_nav = MagicMock()
    a._use_command_grammar = MagicMock()
    a.pending_command = object()
    a.state = a.STATE_LISTENING
    a.is_running = True
    a._consecutive_errors = 0
    return a


def test_error_is_logged_and_cedric_keeps_running(assistant, caplog):
    assistant._run_state_step = MagicMock(side_effect=RuntimeError("boom"))
    assistant._run_guarded_step()
    assert assistant.is_running
    assert assistant.state == assistant.STATE_IDLE
    assert assistant.pending_command is None
    assert "boom" in caplog.text

    assistant._run_state_step = MagicMock()
    assistant._run_guarded_step()
    assert assistant._consecutive_errors == 0


def test_error_in_explorer_restores_main_grammar(assistant):
    assistant.state = assistant.STATE_EXPLORER_NAV
    assistant._run_state_step = MagicMock(side_effect=RuntimeError("boom"))
    assistant._run_guarded_step()
    assert assistant.state == assistant.STATE_IDLE
    assistant._use_command_grammar.assert_called_once()


def test_gives_up_after_repeated_errors(assistant):
    assistant._run_state_step = MagicMock(side_effect=RuntimeError("boom"))
    for _ in range(assistant.MAX_CONSECUTIVE_ERRORS):
        assert assistant.is_running
        assistant._run_guarded_step()
    assert not assistant.is_running
    assistant.speaker.speak.assert_called_once()


def test_startup_crash_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(main_module, "CedricAssistant", MagicMock(side_effect=ValueError("bad settings")))
    monkeypatch.setattr(main_module.sys, "argv", ["run.py", "--no-ui"])
    monkeypatch.setattr(main_module.threading, "excepthook", main_module.threading.excepthook)
    with pytest.raises(SystemExit):
        main_module.main()
    assert "bad settings" in caplog.text
