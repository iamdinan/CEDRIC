"""Unit tests for RuleRouter matching, confidence thresholds, and meta commands."""

from pathlib import Path
import pytest
from cedric.core.registry import CommandRegistry
from cedric.core.router import RuleRouter

COMMANDS_FILE = Path(__file__).resolve().parent.parent / "cedric" / "config" / "commands.yaml"


@pytest.fixture
def router():
    registry = CommandRegistry(str(COMMANDS_FILE))
    return RuleRouter(registry, high_confidence=85.0, low_confidence=65.0)


def test_high_confidence_matches(router):
    cases = [
        ("open youtube", "youtube"),
        ("launch visual studio code", "vscode"),
        ("open github", "github"),
        ("please start spotify", "spotify"),
        ("open a new terminal", "terminal"),
        ("start opencode", "opencode"),
        ("can you open antigravity", "antigravity"),
        ("open postman", "postman"),
        ("pull up claude", "claude"),
        ("open gemini", "gemini"),
        ("open windows settings", "settings"),
        ("open file explorer", "file_explorer"),
    ]
    for text, expected_id in cases:
        res = router.route(text)
        assert res.status == "matched", f"Failed for '{text}': got {res.status} with score {res.confidence}"
        assert res.command.id == expected_id, f"Expected {expected_id}, got {res.command.id} for '{text}'"
        assert res.confidence >= 85.0


@pytest.mark.parametrize("name", ["dog", "car", "water", "book", "house", "music", "camera", "notes", "word", "chrome"])
def test_unknown_names_are_not_guessed(router, name):
    assert router.route(f"open {name}").status == "no_match"


def test_every_name_and_alias_matches(router):
    for cmd in CommandRegistry(str(COMMANDS_FILE)).all_commands():
        for name in (cmd.name, *cmd.aliases):
            for phrase in (name, f"open {name}", f"launch {name}"):
                res = router.route(phrase)
                assert (res.status, res.command.id) == ("matched", cmd.id), phrase


def test_meta_commands(router):
    meta_cases = [
        ("cancel", "cancel"),
        ("never mind", "cancel"),
        ("repeat that", "repeat_that"),
        ("say that again", "repeat_that"),
        ("stop listening", "stop_listening"),
        ("what can you do", "what_can_you_do"),
        ("help", "what_can_you_do"),
        ("quit", "quit"),
        ("close cedric", "quit"),
        ("shut down", "quit"),
    ]
    for text, expected_meta in meta_cases:
        res = router.route(text)
        assert res.status == "meta", f"Expected meta for '{text}', got {res.status}"
        assert res.meta_action == expected_meta


def test_no_match(router):
    res = router.route("fly me to the moon and bake a potato")
    assert res.status == "no_match"
    assert res.confidence < 65.0

    # Ensure open-prefixed unknown phrases do not falsely match file explorer
    for bogus in ("open did up", "open dog", "open car", "open water"):
        res = router.route(bogus)
        assert res.command is None or res.command.id != "file_explorer"
        assert res.confidence < 85.0


@pytest.mark.parametrize("text", ["go", "to", "go to", "show", "do", "that", "you", "list", "open help", "mute spotify"])
def test_stray_words_are_not_meta_commands(router, text):
    assert router.route(text).status != "meta"


def test_help_inside_sentence_does_not_list_commands(router):
    assert router.route("help me open youtube").meta_action is None


def test_stop_cancels_instead_of_sleeping(router):
    assert router.route("stop").meta_action == "cancel"


def test_every_listed_meta_phrase_still_works(router):
    for meta_id, phrases in RuleRouter.META_COMMANDS.items():
        for phrase in phrases:
            assert router.route(phrase).meta_action == meta_id, phrase
