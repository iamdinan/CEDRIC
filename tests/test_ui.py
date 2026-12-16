"""Tests for the overlay, the tray icon and the clicks they send to the assistant."""

import time
from unittest.mock import MagicMock

import pytest
import win32gui
import cedric.main as main_module
from cedric.core.registry import CommandEntry
from cedric.main import CedricAssistant
from cedric.modes.explorer_nav import ExplorerNavMode
from cedric.ui import tray
from cedric.ui.bridge import Choice, Phase, Request, UiBridge, View
from cedric.ui.overlay import Overlay, card_text

YES_NO = CedricAssistant.YES_NO_CHOICES


# --- Bridge ---


def test_click_on_an_old_question_is_ignored():
    """A late click on "Yes" must never confirm the next question."""
    ui = UiBridge()
    ui.prompt(reply="Open notes?", choices=YES_NO)
    old = ui.view.prompt
    ui.prompt(reply="setup is a program. Run it?", choices=YES_NO)
    ui.answer(old, "yes")
    assert ui.take_answer() is None

    ui.answer(ui.view.prompt, "no")
    assert ui.is_interrupted()
    prompt = ui.view.prompt
    assert ui.take_answer() == "no"
    ui.answer(prompt, "yes")  # a second click on the same question
    assert ui.take_answer() is None


def test_going_idle_drops_clicks():
    ui = UiBridge()
    ui.prompt(phase=Phase.LISTENING, dismiss="")
    ui.answer(ui.view.prompt, "")
    ui.idle(asleep=False, mic_lost=False)
    assert not ui.is_interrupted()
    assert ui.view.dismiss is None


def test_listen_request_only_counts_while_waiting():
    ui = UiBridge()
    ui.show(phase=Phase.SPEAKING)
    ui.request(Request.LISTEN)
    assert ui.take_request() is None
    ui.show(phase=Phase.ASLEEP)
    ui.request(Request.LISTEN)
    assert ui.take_request() is Request.LISTEN
    assert ui.take_request() is None


# --- Assistant ---


@pytest.fixture
def assistant(monkeypatch):
    monkeypatch.setattr(main_module, "play_wake_beep", lambda *args, **kwargs: None)
    a = CedricAssistant.__new__(CedricAssistant)  # skip loading models and devices
    for name in ("audio_manager", "stt", "router", "wakeword_engine", "explorer_nav"):
        setattr(a, name, MagicMock())
    a.ui = UiBridge()
    a.audio_manager.is_lost = False
    a.audio_manager.get_frame.return_value = None
    a.speaker = MagicMock()
    a.speaker.speak.side_effect = a._on_speak
    a.state = a.STATE_IDLE
    a.is_running = True
    a.sleep_paused = a._wake_requested = False
    a.pending_command = a._last_wake_reply = None
    a.spoken_reply = True
    a.wake_grace = 0.6
    a.silence_timeout = 5.0
    a.stt.recognize_stream.return_value = ("", True)
    return a


@pytest.mark.parametrize("answer, still_running", [("yes", False), ("no", True)])
def test_clicks_answer_a_question(assistant, answer, still_running):
    assistant._handle_meta_action("quit")
    view = assistant.ui.view
    assert (view.reply, view.choices, view.phase) == ("Do you want me to quit?", YES_NO, Phase.SPEAKING)

    assistant.ui.answer(view.prompt, answer)
    assistant._run_state_step()
    assert assistant.is_running is still_running
    assert assistant.ui.view.choices == ()


def test_close_button_ends_listening_silently(assistant):
    assistant._start_listening()
    assert assistant.ui.view.dismiss == ""
    assistant.speaker.speak.reset_mock()
    assistant.ui.answer(assistant.ui.view.prompt, "")
    assistant._run_state_step()
    assert assistant.state == assistant.STATE_IDLE
    assistant.speaker.speak.assert_not_called()


def test_view_follows_a_command(assistant, monkeypatch):
    monkeypatch.setattr(main_module, "execute_action", lambda cmd, paths: True)
    assistant.settings = {}
    assistant._start_listening()
    assistant.stt.recognize_stream.return_value = ("open git hub", False)
    assistant.router.route.return_value = MagicMock(
        status="matched", confidence=100.0, command=CommandEntry("GitHub", type="url", reply="Opening GitHub.")
    )
    assistant._run_state_step()
    view = assistant.ui.view
    assert (view.heard, view.reply, view.dismiss) == ("open git hub", "Opening GitHub.", None)
    assistant._run_state_step()
    assert assistant.ui.view.phase is Phase.IDLE


def test_tray_requests(assistant):
    assistant._run_state_step()
    assistant.ui.request(Request.SLEEP)
    assistant._run_state_step()
    assistant._run_state_step()
    assert assistant.ui.view.phase is Phase.ASLEEP

    assistant.ui.request(Request.WAKE)
    assistant._run_state_step()
    assistant._run_state_step()
    assert assistant.ui.view.phase is Phase.IDLE

    assistant.ui.request(Request.LISTEN)
    assistant._run_state_step()
    assert assistant.state == assistant.STATE_LISTENING


@pytest.fixture
def explorer(assistant, tmp_path, monkeypatch):
    """The assistant in File Explorer mode, in a real folder."""
    for name in ("final report.pdf", "final report.docx", "setup.exe"):
        (tmp_path / name).touch()
    monkeypatch.setattr("cedric.modes.explorer_nav.explorer_window", MagicMock(get_open_folder=lambda: str(tmp_path)))
    opened = []
    monkeypatch.setattr("cedric.modes.explorer_nav.os.startfile", opened.append)
    assistant.explorer_nav = ExplorerNavMode(assistant.speaker, MagicMock())
    assistant._use_command_grammar = MagicMock()
    assistant.state = assistant.STATE_EXPLORER_NAV
    assistant.explorer_nav.enter()
    assistant.opened = opened
    return assistant


def say(assistant, text):
    assistant.stt.recognize_stream.return_value = (text, False)
    assistant._run_state_step()
    assistant.stt.recognize_stream.return_value = ("", True)


def click(assistant, answer):
    assert answer in [c.answer for c in assistant.ui.view.choices] + [assistant.ui.view.dismiss]
    assistant.ui.answer(assistant.ui.view.prompt, answer)
    assistant._run_state_step()


def test_explorer_choices_show_real_file_names(explorer, tmp_path):
    say(explorer, "final report")
    labels = [c.label for c in explorer.ui.view.choices]
    assert sorted(label[4:] for label in labels[:2]) == ["final report.docx", "final report.pdf"]
    assert labels[2] == "None"

    click(explorer, "two")
    assert explorer.opened == [str(tmp_path / labels[1][4:])]
    assert explorer.ui.view.choices == ()


@pytest.mark.parametrize("answer, runs", [("yes", True), ("no", False)])
def test_programs_still_need_a_yes(explorer, tmp_path, answer, runs):
    say(explorer, "setup")
    assert explorer.opened == []
    assert explorer.ui.view.choices == YES_NO
    click(explorer, answer)
    assert explorer.opened == ([str(tmp_path / "setup.exe")] if runs else [])


def test_close_button_leaves_explorer_mode(explorer, tmp_path):
    assert explorer.ui.view.folder == tmp_path.name
    click(explorer, "exit")
    assert explorer.state == explorer.STATE_IDLE
    explorer._run_state_step()
    assert explorer.ui.view.folder == ""


# --- Overlay and tray ---


@pytest.mark.parametrize("view, expected", [
    (View(Phase.LISTENING), ("Cedric", "Listening…")),
    (View(Phase.LISTENING, mic_lost=True), ("Cedric", "No microphone found")),
    (View(Phase.LISTENING, heard="open dog", reply="Did you mean X?", choices=YES_NO), ("“open dog”", "Did you mean X?")),
    (View(Phase.SPEAKING, reply="Opened Music.", folder="Music"), ("File Explorer  ·  Music", "Opened Music.")),
])
def test_card_text(view, expected):
    assert card_text(view) == expected


def run_for(overlay, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        overlay.update_view()
        overlay.root.update()
        time.sleep(0.01)


def test_overlay_shows_answers_and_hides(monkeypatch):
    monkeypatch.setattr(Overlay, "LINGER_SEC", 0.1)
    active_window = win32gui.GetForegroundWindow()
    ui = UiBridge()
    overlay = Overlay(ui)
    try:
        run_for(overlay, 0.05)
        assert not win32gui.IsWindowVisible(overlay.hwnd)

        choices = tuple(Choice(f"{i}   file {i}", str(i)) for i in range(1, 6)) + (Choice("None", "none"),)
        ui.prompt(phase=Phase.SPEAKING, reply="Five matches.", choices=choices, dismiss="exit")
        run_for(overlay, 0.3)
        assert win32gui.IsWindowVisible(overlay.hwnd)
        left, top, right, bottom = win32gui.GetWindowRect(overlay.hwnd)
        monitor = tray.win32api.MonitorFromWindow(active_window, tray.win32con.MONITOR_DEFAULTTOPRIMARY)
        area = tray.win32api.GetMonitorInfo(monitor)["Work"]
        assert area[0] <= left < right <= area[2] and area[1] <= top < bottom <= area[3]
        assert win32gui.GetForegroundWindow() == active_window  # never takes the keyboard focus
        overlay._buttons[2].event_generate("<Button-1>")
        assert ui.take_answer() == "3"

        ui.idle(asleep=False, mic_lost=False)
        run_for(overlay, 0.6)
        assert not win32gui.IsWindowVisible(overlay.hwnd)
    finally:
        overlay.close()


def test_tray_icon_starts_and_stops(monkeypatch):
    opened = []
    monkeypatch.setattr(tray, "open_text_file", opened.append)
    ui = UiBridge()
    icon = tray.TrayIcon(ui)
    icon.start()
    try:
        assert icon._hwnd
        for phase in Phase:
            ui.show(phase=phase)
            icon.update()
        ui.show(phase=Phase.ASLEEP)
        texts = {item[0]: item[1] for item in icon.menu_items() if item}
        assert texts[icon.SLEEP] == "Wake up"

        win32gui.SendMessage(icon._hwnd, tray.win32con.WM_COMMAND, icon.SLEEP, 0)
        assert ui.take_request() is Request.WAKE
        win32gui.SendMessage(icon._hwnd, tray.win32con.WM_COMMAND, icon.SETTINGS, 0)
        assert opened == [str(tray.CONFIG_DIR / "settings.yaml")]
        win32gui.SendMessage(icon._hwnd, tray.win32con.WM_COMMAND, icon.QUIT, 0)
        assert ui.quit_requested
    finally:
        icon.stop()
    assert not icon._thread.is_alive()
