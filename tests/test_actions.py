"""Unit tests for launching commands. Nothing is really opened."""

import subprocess
import sys

import psutil
import pytest
from cedric.core import actions
from cedric.core.priority import normal_priority
from cedric.core.registry import CommandEntry


@pytest.fixture
def launched(monkeypatch):
    calls = []
    monkeypatch.setattr(actions.subprocess, "Popen", lambda args, **kw: calls.append(args))
    monkeypatch.setattr(actions.webbrowser, "open", lambda url: calls.append(url))
    monkeypatch.setattr(actions, "focus_window_by_process_name", lambda name: False)
    return calls


@pytest.fixture
def app(tmp_path):
    path = tmp_path / "app.exe"
    path.write_text("")
    return str(path)


def test_url_in_chrome(launched, app):
    cmd = CommandEntry("x", type="url", target="https://example.com", browser="chrome")
    assert actions.execute_action(cmd, {"chrome": app})
    assert launched == [[app, "https://example.com"]]


def test_url_without_browser_uses_default(launched):
    assert actions.execute_action(CommandEntry("x", type="url", target="https://example.com"), {})
    assert launched == ["https://example.com"]


def test_exe_uses_configured_path(launched, app):
    assert actions.execute_action(CommandEntry("x", type="exe", target="my_app"), {"myapp": app})
    assert launched == [[app]]


def test_uri_falls_back_to_exe(launched, app, monkeypatch):
    def fail(uri):
        raise OSError("not registered")

    monkeypatch.setattr(actions.os, "startfile", fail)
    cmd = CommandEntry("x", type="uri", target="x:", fallback_exe="myapp")
    assert actions.execute_action(cmd, {"myapp": app})
    assert launched == [[app]]


def test_unknown_app_or_type_fails(launched):
    assert not actions.execute_action(CommandEntry("x", type="exe", target="no-such-app-zzz"), {})
    assert not actions.execute_action(CommandEntry("x", type="bogus"), {})
    assert launched == []


def test_programs_do_not_inherit_low_priority():
    me = psutil.Process()
    before = me.nice()
    me.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    try:
        with normal_priority():
            child = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
        assert psutil.Process(child.pid).nice() == psutil.NORMAL_PRIORITY_CLASS
        assert me.nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS
        child.communicate()
    finally:
        me.nice(before)
