"""Tests for local configuration files and for finding apps."""

import pytest
import yaml
import cedric.main as main_module
from cedric.core import actions
from cedric.core.config import load_config, save_local
from cedric.main import CedricAssistant
from cedric.modes.explorer_nav import ExplorerNavMode


@pytest.fixture
def settings_file(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("# a comment\nhotkey: ctrl+alt+space\ntts:\n  rate: 185\n  volume: 1.0\n", encoding="utf-8")
    return path


def test_local_values_win_and_sections_are_merged(settings_file, tmp_path):
    assert load_config(settings_file)["tts"] == {"rate": 185, "volume": 1.0}
    (tmp_path / "settings.local.yaml").write_text("tts:\n  rate: 120\npaths:\n  x: y\n", encoding="utf-8")
    assert load_config(settings_file) == {
        "hotkey": "ctrl+alt+space", "tts": {"rate": 120, "volume": 1.0}, "paths": {"x": "y"},
    }
    assert load_config(tmp_path / "missing.yaml") == {}


def test_saving_keeps_other_local_values(settings_file, tmp_path):
    local = tmp_path / "settings.local.yaml"
    local.write_text("hotkey: f9\npaths:\n  a: old\n  b: kept\n", encoding="utf-8")
    save_local(settings_file, "paths", {"a": "C:\\Jürgen\\a.exe"})
    assert yaml.safe_load(local.read_text(encoding="utf-8")) == {
        "hotkey": "f9", "paths": {"a": "C:\\Jürgen\\a.exe", "b": "kept"},
    }


@pytest.mark.parametrize("paths", ["", "paths:\n", "paths:\n  demo: C:\\gone\\demo.exe\n"])
def test_found_apps_are_saved_locally(settings_file, tmp_path, monkeypatch, paths):
    """Regression: they used to go to settings.yaml, and from there into commits."""
    settings_file.write_text(settings_file.read_text(encoding="utf-8") + paths, encoding="utf-8")
    before = settings_file.read_bytes()
    monkeypatch.setattr(main_module, "resolve_exe_path", lambda target, paths, exact: "C:\\new\\demo.exe")
    a = CedricAssistant.__new__(CedricAssistant)  # skip loading models and devices
    a.APPS = {"demo": "demo"}
    a.settings_file = settings_file
    a.settings = load_config(settings_file)
    a._update_app_paths()
    assert a._section("paths") == {"demo": "C:\\new\\demo.exe"}
    assert settings_file.read_bytes() == before
    assert load_config(settings_file)["paths"] == {"demo": "C:\\new\\demo.exe"}


def test_explorer_shortcuts_can_be_local(tmp_path):
    shared = tmp_path / "explorer_aliases.yaml"
    shared.write_text("music: C:/Music\n", encoding="utf-8")
    (tmp_path / "explorer_aliases.local.yaml").write_text("My Project: C:/Project\n", encoding="utf-8")
    nav = ExplorerNavMode(None, None, alias_file=str(shared))
    assert nav.aliases == {"music": "C:/Music", "my project": "C:/Project"}


@pytest.mark.parametrize("has_exe, expected", [(True, "code.exe"), (False, "bin/code.cmd")])
def test_program_is_preferred_over_its_console_script(tmp_path, monkeypatch, has_exe, expected):
    script = tmp_path / "bin" / "code.cmd"
    script.parent.mkdir()
    script.touch()
    if has_exe:
        (tmp_path / "code.exe").touch()
    monkeypatch.setattr(actions.shutil, "which", lambda name: str(script) if name == "code" else None)
    assert actions.resolve_exe_path("code") == str(tmp_path / expected)


@pytest.fixture
def install(tmp_path, monkeypatch):
    """Returns a function that installs a fake app with a Start Menu shortcut. Nothing else is found."""
    targets = {}

    def add(shortcut, exe):
        path = tmp_path / shortcut / exe
        path.parent.mkdir()
        path.touch()
        targets[f"{shortcut}.lnk"] = str(path)
        return str(path)

    def no_registry(*args):
        raise OSError

    monkeypatch.setattr(actions.shutil, "which", lambda name: None)
    monkeypatch.setattr(actions.winreg, "OpenKey", no_registry)
    monkeypatch.setattr(actions, "_files_under", lambda folder, ext: list(targets) if ext == ".lnk" else targets.values())
    monkeypatch.setattr(actions, "_resolve_lnk_target", targets.get)
    return add


def test_vs_code_is_not_confused_with_other_apps(install):
    """Regression: "open VS Code" started OpenCode if VS Code was not installed."""
    opencode = install("OpenCode", "OpenCode.exe")
    install("Claude Code", "claude.exe")
    assert actions.resolve_exe_path("code", exact=True) is None
    assert actions.resolve_exe_path("code", {"opencode": opencode}, exact=True) is None
    assert actions.resolve_exe_path("opencode", exact=True) == opencode

    vscode = install("Visual Studio Code", "Code.exe")
    assert actions.resolve_exe_path("code", exact=True) == vscode


@pytest.mark.parametrize("shortcut, exe, app", [
    ("Google Chrome", "chrome.exe", "chrome"),
    ("Microsoft Edge", "msedge.exe", "edge"),
    ("Visual Studio 2022", "devenv.exe", "visual studio"),
    ("Notepad++", "notepad++.exe", "notepad++"),
    ("My_App (x64)", "run.exe", "my app"),
])
def test_custom_commands_can_use_part_of_a_name(install, shortcut, exe, app):
    path = install(shortcut, exe)
    assert actions.resolve_exe_path(app) == path
