"""Reads and changes the folder shown in the File Explorer window."""

import logging
import os
import subprocess
from typing import Any, Optional

import pythoncom
import win32com.client
import win32con
import win32gui
from win32com.shell import shell

from cedric.core.priority import normal_priority

logger = logging.getLogger("cedric.explorer_window")


def _top_window() -> int:
    """Returns the Explorer window used last, preferring ones that are not minimized, or 0."""
    handles = []

    def collect(hwnd, _):  # called from the top window to the bottom one
        if win32gui.GetClassName(hwnd) == "CabinetWClass" and win32gui.IsWindowVisible(hwnd):
            handles.append(hwnd)

    win32gui.EnumWindows(collect, None)
    return next((h for h in handles if not win32gui.IsIconic(h)), handles[0] if handles else 0)


def _is_active_tab(view: Any, hwnd: int) -> bool:
    """Every tab is a view of its own with the same window handle. The active tab is on top."""
    active = win32gui.FindWindowEx(hwnd, 0, "ShellTabWindowClass", None)
    if not active:  # Windows 10 has no tabs
        return True
    services = view._oleobj_.QueryInterface(pythoncom.IID_IServiceProvider)
    return services.QueryService(shell.SID_STopLevelBrowser, shell.IID_IShellBrowser).GetWindow() == active


def _current_view() -> Optional[Any]:
    """Returns the active tab of the Explorer window used last, or None."""
    try:
        hwnd = _top_window()
        if not hwnd:
            return None
        for view in win32com.client.Dispatch("Shell.Application").Windows():
            try:
                if view.HWND == hwnd and _is_active_tab(view, hwnd):
                    return view
            except Exception as e:  # a window that is just closing
                logger.debug(f"Skipped an Explorer window: {e}")
    except Exception as e:
        logger.warning(f"Could not look up the Explorer window: {e}")
    return None


def get_open_folder() -> Optional[str]:
    """Returns the folder shown in Explorer. None if there is no window, or it shows
    something that is not a folder on a drive, such as "Home" or "This PC"."""
    view = _current_view()
    try:
        path = view.Document.Folder.Self.Path if view else ""
    except Exception as e:  # still loading
        logger.debug(f"Could not read the Explorer folder: {e}")
        return None
    return os.path.abspath(path) if os.path.isabs(path) and os.path.isdir(path) else None


def show_folder(folder_path: str) -> None:
    """Shows the folder in the open Explorer window, or in a new one if there is none."""
    view = _current_view()
    if view:
        try:
            if win32gui.IsIconic(view.HWND):
                win32gui.ShowWindow(view.HWND, win32con.SW_RESTORE)
            view.Navigate2(folder_path)
            logger.info(f"Navigated existing Explorer window to: {folder_path}")
            return
        except Exception as e:
            logger.warning(f"COM Explorer navigation failed: {e}")

    logger.info(f"Opening a new Explorer window: {folder_path}")
    with normal_priority():
        subprocess.Popen(["explorer.exe", folder_path])
