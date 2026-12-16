"""Unit tests for File Explorer voice navigation matching and ambiguity resolution."""

import os
import pytest
from cedric.modes import explorer_nav as explorer_module
from cedric.modes.explorer_nav import ExplorerNavMode, is_runnable


class DummySpeaker:
    def __init__(self):
        self.spoken = []

    def speak(self, text: str) -> None:
        self.spoken.append(text)


class DummySTT:
    def __init__(self):
        self.grammar = None

    def set_grammar(self, phrases, isolated=False):
        self.grammar = phrases


@pytest.fixture(autouse=True)
def opened_files(monkeypatch):
    """Keeps tests from opening real Explorer windows and files; records what would open."""
    opened = []
    monkeypatch.setattr(explorer_module.os, "startfile", lambda p: opened.append(os.path.basename(p)))
    return opened


class FakeWindow:
    """The folder in the Explorer window. None means there is no window."""

    folder = None

    def show_folder(self, path):
        self.folder = path


@pytest.fixture(autouse=True)
def window(monkeypatch):
    fake = FakeWindow()
    monkeypatch.setattr(explorer_module.explorer_window, "show_folder", fake.show_folder)
    monkeypatch.setattr(explorer_module.explorer_window, "get_open_folder", lambda: fake.folder)
    return fake


@pytest.fixture
def clock(monkeypatch):
    """A clock the test moves by hand."""
    now = [100.0]
    monkeypatch.setattr(explorer_module.time, "monotonic", lambda: now[0])
    return now


@pytest.fixture
def explorer_nav(tmp_path):
    speaker = DummySpeaker()
    stt = DummySTT()
    nav = ExplorerNavMode(
        speaker=speaker,
        stt_engine=stt,
        start_folder=str(tmp_path),
        inactivity_timeout_sec=15.0,
    )
    return nav, speaker, tmp_path


def test_explorer_nav_matching(explorer_nav):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "Final_Report_v2.pdf").write_text("sample")
    (tmp_path / "Budget2026.xlsx").write_text("sample")
    (tmp_path / "Notes.txt").write_text("sample")

    nav.enter()
    assert len(nav.current_entries) == 3

    # Match exact normalized
    matches = nav._find_matching_entries("final report")
    assert len(matches) >= 1
    assert matches[0][0]["name"] == "Final_Report_v2.pdf"

    matches_budget = nav._find_matching_entries("budget 2026")
    assert len(matches_budget) >= 1
    assert matches_budget[0][0]["name"] == "Budget2026.xlsx"


def test_explorer_ambiguity(explorer_nav):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "Report_Draft_A.pdf").write_text("sample")
    (tmp_path / "Report_Draft_B.pdf").write_text("sample")
    (tmp_path / "Report_Draft_C.pdf").write_text("sample")

    nav.enter()
    speaker.spoken.clear()

    # Query 'report draft' matches all three closely
    nav.handle_utterance("report draft")
    assert len(nav.ambiguous_options) == 3
    assert len(speaker.spoken) > 0
    assert "Three matches" in speaker.spoken[-1]

    # Select 'two'
    nav.handle_utterance("two")
    assert len(nav.ambiguous_options) == 0


def test_explorer_history_stack(explorer_nav):
    nav, speaker, tmp_path = explorer_nav
    sub1 = tmp_path / "FolderA"
    sub1.mkdir()
    sub2 = sub1 / "FolderB"
    sub2.mkdir()

    nav.enter()
    nav.handle_utterance("FolderA")
    assert nav.current_path == str(sub1)

    nav.handle_utterance("FolderB")
    assert nav.current_path == str(sub2)

    # Go back
    nav.handle_utterance("go back")
    assert nav.current_path == str(sub1)

    # Go up
    nav.handle_utterance("go up")
    assert nav.current_path == str(tmp_path)


def test_loose_match_never_runs_program(explorer_nav, opened_files):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "theme installer.exe").write_text("sample")
    nav.enter()

    nav.handle_utterance("the")
    assert opened_files == []
    assert "Say yes or no" in speaker.spoken[-1]

    nav.handle_utterance("no")
    assert opened_files == []
    assert nav.pending_file is None


def test_program_needs_yes_even_when_named_exactly(explorer_nav, opened_files):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "setup.exe").write_text("sample")
    nav.enter()

    nav.handle_utterance("open setup")
    assert opened_files == []
    assert nav.handle_utterance("yes") is True
    assert opened_files == ["setup.exe"]


def test_unrelated_reply_drops_pending_file(explorer_nav, opened_files):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "setup.exe").write_text("sample")
    nav.enter()

    nav.handle_utterance("setup")
    nav.handle_utterance("go back")
    nav.handle_utterance("yes")
    assert opened_files == []


def test_clearly_named_document_opens_directly(explorer_nav, opened_files):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "Final_Report_v2.pdf").write_text("sample")
    nav.enter()

    nav.handle_utterance("open final report")
    assert opened_files == ["Final_Report_v2.pdf"]


def test_unclear_document_is_confirmed(explorer_nav, opened_files):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "presentation.pdf").write_text("sample")
    nav.enter()

    nav.handle_utterance("sent")
    assert opened_files == []
    nav.handle_utterance("yes")
    assert opened_files == ["presentation.pdf"]


def test_choosing_a_program_by_number_is_confirmed(explorer_nav, opened_files):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "report a.exe").write_text("sample")
    (tmp_path / "report b.exe").write_text("sample")
    nav.enter()

    nav.handle_utterance("report")
    nav.handle_utterance("one")
    assert opened_files == []
    nav.handle_utterance("yes")
    assert len(opened_files) == 1


def test_names_with_exit_words_can_be_opened(explorer_nav, opened_files):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "done list.txt").write_text("sample")
    (tmp_path / "Cedric").mkdir()
    nav.enter()

    assert nav.handle_utterance("open done list") is True
    assert opened_files == ["done list.txt"]
    assert nav.handle_utterance("open cedric") is True
    assert nav.current_path == str(tmp_path / "Cedric")


@pytest.mark.parametrize("text", ["done", "exit", "quit", "cedric", "hey cedric", "exit file manager", "done now please", "stop"])
def test_leaving_the_mode(explorer_nav, text):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "done list.txt").write_text("sample")
    (tmp_path / "Cedric").mkdir()
    nav.enter()
    assert nav.handle_utterance(text) is False


def test_cancel_while_choosing_stays_in_the_mode(explorer_nav):
    nav, speaker, tmp_path = explorer_nav
    for letter in "AB":
        (tmp_path / f"Report_Draft_{letter}.pdf").write_text("sample")
    nav.enter()
    nav.handle_utterance("report draft")
    assert nav.ambiguous_options
    assert nav.handle_utterance("cancel") is True
    assert nav.ambiguous_options == []
    assert nav.handle_utterance("cancel") is False  # nothing left to cancel


def test_choice_must_be_only_a_number(explorer_nav, opened_files):
    nav, speaker, tmp_path = explorer_nav
    for name in ("Chapter A.pdf", "Chapter B.pdf", "One Pager.pdf"):
        (tmp_path / name).write_text("sample")
    nav.enter()

    nav.handle_utterance("chapter")
    nav.handle_utterance("one pager")
    assert opened_files == ["One Pager.pdf"]

    nav.handle_utterance("chapter")
    second = nav.ambiguous_options[1]["name"]
    nav.handle_utterance("number two please")
    assert opened_files[1:] == [second]


def test_shortcuts_match_whole_names(explorer_nav, opened_files):
    nav, speaker, tmp_path = explorer_nav
    start, music = tmp_path / "start", tmp_path / "elsewhere"
    start.mkdir()
    music.mkdir()
    (start / "Music Theory.pdf").write_text("sample")
    (start / "next steps.txt").write_text("sample")
    nav.current_path = str(start)
    nav.aliases = {"my music": str(music)}
    nav.enter()

    nav.handle_utterance("music theory")
    nav.handle_utterance("next steps")
    assert opened_files == ["Music Theory.pdf", "next steps.txt"]
    assert nav.current_path == str(start)

    nav.handle_utterance("go to the music folder")
    assert nav.current_path == str(music)


def test_is_runnable():
    for name in ("a.exe", "a.BAT", "a.ps1", "a.lnk", "a.py", "a.msi", "invoice.pdf.exe", "a.exe. "):
        assert is_runnable(name), name
    for name in ("a.pdf", "a.txt", "a.docx", "a.mp4", "README"):
        assert not is_runnable(name), name


def test_starts_in_the_folder_open_in_explorer(explorer_nav, window):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "Open Here").mkdir()
    window.folder = str(tmp_path / "Open Here")
    nav.enter()
    assert nav.current_path == str(tmp_path / "Open Here")
    assert speaker.spoken == ["File Explorer ready in Open Here."]


def test_opens_a_window_if_there_is_none(explorer_nav, window):
    nav, speaker, tmp_path = explorer_nav
    nav.enter()
    assert window.folder == str(tmp_path)


def test_follows_clicks_in_explorer(explorer_nav, window, clock, opened_files):
    nav, speaker, tmp_path = explorer_nav
    clicked = tmp_path / "Clicked"
    clicked.mkdir()
    (clicked / "report.pdf").write_text("sample")
    nav.enter()
    clock[0] += 2
    assert not nav.has_changed()
    speaker.spoken.clear()

    window.folder = str(clicked)
    clock[0] += 10
    assert nav.has_changed()
    nav.update()
    assert nav.current_path == str(clicked)
    assert "report" in nav.stt_engine.grammar
    assert speaker.spoken == []  # talking would pause the microphone
    assert not nav.is_inactive()
    assert not nav.has_changed()

    nav.handle_utterance("report")
    assert opened_files == ["report.pdf"]
    nav.handle_utterance("go back")
    assert nav.current_path == window.folder == str(tmp_path)


def test_following_drops_an_unanswered_question(explorer_nav, window, clock, opened_files):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "setup.exe").write_text("sample")
    (tmp_path / "Clicked").mkdir()
    nav.enter()
    nav.handle_utterance("setup")
    window.folder = str(tmp_path / "Clicked")
    clock[0] += 5
    nav.update()
    nav.handle_utterance("yes")
    assert opened_files == []


def test_slow_explorer_does_not_undo_a_voice_command(explorer_nav, window, clock, monkeypatch):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "Target").mkdir()
    nav.enter()
    clock[0] += 5
    assert not nav.has_changed()

    monkeypatch.setattr(explorer_module.explorer_window, "show_folder", lambda path: None)  # not there yet
    nav.handle_utterance("target")
    clock[0] += 2
    assert not nav.has_changed()
    assert nav.current_path == str(tmp_path / "Target")


def test_window_without_a_folder_changes_nothing(explorer_nav, window, clock):
    nav, speaker, tmp_path = explorer_nav
    nav.enter()
    window.folder = None  # closed, or showing "This PC"
    clock[0] += 10
    assert not nav.has_changed()
    nav.update()
    assert nav.current_path == str(tmp_path)


def test_new_files_are_noticed(explorer_nav, clock, opened_files):
    nav, speaker, tmp_path = explorer_nav
    (tmp_path / "old.txt").write_text("sample")
    nav.enter()
    nav.read_index = 1
    (tmp_path / "fresh download.pdf").write_text("sample")
    clock[0] += 2
    assert nav.has_changed()
    nav.update()
    assert nav.read_index == 1  # "show more" continues where it was
    assert nav.history == []
    nav.handle_utterance("fresh download")
    assert opened_files == ["fresh download.pdf"]
