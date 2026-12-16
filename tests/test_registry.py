"""Unit tests for loading commands.yaml."""

from pathlib import Path
import pytest
from cedric.core.registry import CommandEntry, CommandRegistry

COMMANDS_FILE = Path(__file__).resolve().parent.parent / "cedric" / "config" / "commands.yaml"


@pytest.fixture
def registry():
    return CommandRegistry(str(COMMANDS_FILE))


def test_expected_commands(registry):
    assert set(registry.commands) == {
        "youtube", "file_explorer", "vscode", "github", "mail",
        "whatsapp", "claude", "gemini", "chatgpt", "settings",
        "terminal", "antigravity", "opencode", "postman", "spotify",
    }


def test_command_attributes(registry):
    youtube = registry.commands["youtube"]
    assert youtube.type == "url"
    assert youtube.target == "https://www.youtube.com"
    assert youtube.browser == "chrome"
    assert youtube.needs_internet is True

    assert registry.commands["file_explorer"].type == "special"
    assert registry.commands["settings"].target == "ms-settings:"


def test_defaults():
    cmd = CommandEntry.from_dict({"id": "notes", "name": "Notes", "unknown_key": 1})
    assert cmd.reply == "Opening Notes."
    assert cmd.aliases == []
    assert cmd.needs_internet is False


def test_spoken_phrases(registry):
    phrases = registry.get_all_spoken_phrases()
    assert {"youtube", "visual studio code", "file explorer", "whatsapp"} <= set(phrases)
