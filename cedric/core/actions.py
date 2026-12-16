"""Launches commands: finds executables, focuses running apps, opens URLs and URIs."""

import logging
import os
import re
import shutil
import subprocess
import webbrowser
import winreg
from typing import Dict, Iterator, List, Optional

import psutil
import win32com.client
import win32con
import win32gui
import win32process

from cedric.core.priority import normal_priority
from cedric.core.registry import CommandEntry

logger = logging.getLogger("cedric.actions")


def _words(name: str) -> List[str]:
    return [w for w in re.split(r"[\s_.()-]+", name.lower().removesuffix(".exe")) if w]


def _is_named(name: str, app_key: str, exact: bool) -> bool:
    """True if the name is that of the app or, unless exact, contains it as whole words:
    "Google Chrome" is named "chrome", but "OpenCode" is not named "code"."""
    words = _words(name)
    if exact:
        return "".join(words) == app_key
    count = len(words)
    return any("".join(words[i:j]) == app_key for i in range(count) for j in range(i + 1, count + 1))


def _resolve_lnk_target(lnk_path: str) -> str:
    """Returns the target of a .lnk shortcut, or an empty string."""
    try:
        return win32com.client.Dispatch("WScript.Shell").CreateShortcut(lnk_path).TargetPath
    except Exception as e:
        logger.debug(f"Failed to resolve shortcut {lnk_path}: {e}")
        return ""


def _files_under(folder: str, extension: str) -> Iterator[str]:
    for root, _, files in os.walk(os.path.expandvars(folder)):
        for f in files:
            if f.lower().endswith(extension):
                yield os.path.join(root, f)


def _candidate_paths(app_name: str, configured_paths: Dict[str, str], exact: bool) -> Iterator[str]:
    """Yields possible locations of an application, most reliable first."""
    app_key = "".join(_words(app_name))

    # 1. The "paths" setting
    for key, path in configured_paths.items():
        if _is_named(key, app_key, exact):
            yield os.path.expandvars(path or "")

    # 2. PATH
    found = shutil.which(app_name) or ""
    if found.lower().endswith((".cmd", ".bat")):
        # VS Code puts bin\code.cmd on the PATH, which starts ..\Code.exe through a console
        yield os.path.join(os.path.dirname(os.path.dirname(found)), f"{app_name}.exe")
    yield found
    yield shutil.which(f"{app_name}.exe") or ""

    # 3. Registry App Paths
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for name in (f"{app_name}.exe", f"{app_key}.exe", app_name):
            try:
                with winreg.OpenKey(root, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{name}") as key:
                    path = winreg.QueryValueEx(key, "")[0]
            except OSError:
                continue
            yield os.path.expandvars(path or "")

    # 4. Start Menu shortcuts
    for base in ("%APPDATA%", "%ALLUSERSPROFILE%"):
        for lnk in _files_under(rf"{base}\Microsoft\Windows\Start Menu\Programs", ".lnk"):
            name = os.path.basename(lnk)[:-4]
            if _is_named(name, app_key, exact):
                yield _resolve_lnk_target(lnk)
            elif app_key in "".join(_words(name)):  # "Visual Studio Code" starts Code.exe
                target = _resolve_lnk_target(lnk)
                if _is_named(os.path.basename(target), app_key, exact=True):
                    yield target

    # 5. Per-user installs
    for exe in _files_under(r"%LOCALAPPDATA%\Programs", ".exe"):
        if _is_named(os.path.basename(exe), app_key, exact):
            yield exe


def resolve_exe_path(
    app_name: str, configured_paths: Optional[Dict[str, str]] = None, exact: bool = False
) -> Optional[str]:
    """Returns the first existing executable found for an application, or None.

    With exact=True a longer name does not count, so that "code" does not find "Claude Code"."""
    return next((p for p in _candidate_paths(app_name, configured_paths or {}, exact) if os.path.isfile(p)), None)


def focus_window_by_process_name(process_name: str) -> bool:
    """Attempts to find and focus a window belonging to the named process."""
    matches = []

    def check_window(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd):
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            try:
                if process_name.lower() in psutil.Process(pid).name().lower():
                    matches.append(hwnd)
            except (psutil.Error, ValueError):
                pass

    try:
        win32gui.EnumWindows(check_window, None)
        if matches:
            win32gui.ShowWindow(matches[0], win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(matches[0])
            logger.info(f"Focused existing window for {process_name} (hwnd={matches[0]})")
            return True
    except Exception as e:
        logger.debug(f"Window focus attempt failed: {e}")
    return False


def _launch_exe(app_name: str, configured_paths: Dict[str, str]) -> bool:
    path = resolve_exe_path(app_name, configured_paths)
    if not path:
        logger.error(f"Could not resolve executable path for '{app_name}'")
        return False
    logger.info(f"Launching executable: {path}")
    with normal_priority():
        subprocess.Popen([path])
    return True


def execute_action(cmd: CommandEntry, configured_paths: Dict[str, str]) -> bool:
    """Runs a command of type url, exe, uri or shell. Returns False if it could not be launched."""
    logger.info(f"Executing action: id={cmd.id}, type={cmd.type}, target={cmd.target}")

    try:
        if cmd.type == "url":
            chrome = resolve_exe_path("chrome", configured_paths) if cmd.browser == "chrome" else None
            with normal_priority():
                if chrome:
                    # chrome.exe <url> opens a new tab in the running window
                    subprocess.Popen([chrome, cmd.target])
                else:
                    webbrowser.open(cmd.target)
            return True

        if cmd.type == "exe":
            exe_base = os.path.splitext(os.path.basename(cmd.target))[0]
            return focus_window_by_process_name(exe_base) or _launch_exe(cmd.target, configured_paths)

        if cmd.type == "uri":
            try:
                with normal_priority():
                    os.startfile(cmd.target)
                return True
            except OSError as e:
                logger.warning(f"Failed to start URI '{cmd.target}': {e}")
                return bool(cmd.fallback_exe) and _launch_exe(cmd.fallback_exe, configured_paths)

        if cmd.type == "shell":
            with normal_priority():
                subprocess.Popen(cmd.target, shell=True)
            return True

        logger.error(f"Unknown action type: {cmd.type}")
    except Exception as e:
        logger.error(f"Error executing action {cmd.name}: {e}", exc_info=True)
    return False
