"""The icon in the notification area, with a menu."""

import logging
import math
import os
import struct
import subprocess
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import win32api
import win32con
import win32gui

from cedric.ui.bridge import Phase, Request, UiBridge, View

logger = logging.getLogger("cedric.tray")

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"

BLUE, GREEN, GREY, RED = (0x3B, 0x82, 0xF6), (0x22, 0xB0, 0x68), (0x80, 0x86, 0x8B), (0xD9, 0x3F, 0x3F)


def describe(view: View) -> Tuple[str, Tuple[int, int, int]]:
    """Returns the tooltip and the icon colour for a view."""
    if view.phase is Phase.STARTING:
        return "Cedric is starting…", GREY
    if view.mic_lost:
        return "Cedric: no microphone found", RED
    if view.phase is Phase.ASLEEP:
        return "Cedric is asleep", GREY
    if view.phase is Phase.IDLE:
        return "Cedric is ready", BLUE
    return "Cedric is active", GREEN


def _icon_bits(color: Tuple[int, int, int], size: int) -> bytes:
    """Draws a white "C" on a coloured disc, as the contents of an icon resource."""
    samples = [(i + 0.5) / 3 for i in range(3)]  # 3 x 3 per pixel, for smooth edges
    centre = size / 2
    pixels = bytearray()
    for y in reversed(range(size)):  # bitmaps start at the bottom
        for x in range(size):
            disc = letter = 0
            for sy in samples:
                for sx in samples:
                    dx, dy = (x + sx - centre) / centre, (y + sy - centre) / centre
                    distance = math.hypot(dx, dy)
                    if distance <= 1:
                        disc += 1
                        if 0.36 <= distance <= 0.62 and abs(math.atan2(dy, dx)) > 0.75:
                            letter += 1
            share = letter / disc if disc else 0
            red, green, blue = (round(c + (255 - c) * share) for c in color)
            pixels += bytes((blue, green, red, round(255 * disc / 9)))
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    mask = bytes(((size + 31) // 32) * 4 * size)  # unused, because the pixels have transparency
    return header + bytes(pixels) + mask


def _log_file() -> Optional[str]:
    handlers = logging.getLogger().handlers
    return next((h.baseFilename for h in handlers if isinstance(h, logging.FileHandler)), None)


def open_text_file(path: str) -> None:
    try:
        os.startfile(path)
    except OSError:  # no program is set for this type of file
        subprocess.Popen(["notepad.exe", path])


class TrayIcon:
    """Runs in its own thread, because an open menu blocks the thread it belongs to."""

    _NOTIFY = win32con.WM_APP + 1
    _UPDATE = win32con.WM_APP + 2
    LISTEN, SLEEP, COMMANDS, SETTINGS, LOG, QUIT = range(1, 7)

    def __init__(self, ui: UiBridge):
        self.ui = ui
        self._hwnd = 0
        self._icons: Dict[Tuple[int, int, int], int] = {}
        self._is_added = False
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="tray", daemon=True)

    # --- Called from other threads ---

    def start(self) -> None:
        self._thread.start()
        self._ready.wait(timeout=5)

    def update(self) -> None:
        """Shows the current view."""
        self._post(self._UPDATE)

    def stop(self) -> None:
        self._post(win32con.WM_CLOSE)
        self._thread.join(timeout=2)

    def _post(self, message: int) -> None:
        if self._hwnd:
            try:
                win32gui.PostMessage(self._hwnd, message, 0, 0)
            except win32gui.error as e:
                logger.debug(f"The tray window has gone: {e}")

    # --- The tray thread ---

    def _run(self) -> None:
        try:
            window_class = win32gui.WNDCLASS()
            window_class.hInstance = win32api.GetModuleHandle(None)
            window_class.lpszClassName = "CedricTray"
            window_class.lpfnWndProc = {
                self._NOTIFY: self._on_notify,
                self._UPDATE: self._on_update,
                # Explorer was restarted, or was not ready yet when Cedric started at logon
                win32gui.RegisterWindowMessage("TaskbarCreated"): self._on_taskbar_created,
                win32con.WM_COMMAND: self._on_command,
                win32con.WM_CLOSE: self._on_close,
                win32con.WM_DESTROY: self._on_destroy,
            }
            atom = win32gui.RegisterClass(window_class)
            self._hwnd = win32gui.CreateWindow(
                atom, "Cedric", win32con.WS_POPUP, 0, 0, 0, 0, 0, 0, window_class.hInstance, None
            )
            self._show()
        finally:
            self._ready.set()
        win32gui.PumpMessages()

    def _icon(self, color: Tuple[int, int, int]) -> int:
        if color not in self._icons:
            size = win32api.GetSystemMetrics(win32con.SM_CXSMICON)
            self._icons[color] = win32gui.CreateIconFromResource(_icon_bits(color, size), True, 0x00030000)
        return self._icons[color]

    def _show(self) -> None:
        tooltip, color = describe(self.ui.view)
        flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
        data = (self._hwnd, 0, flags, self._NOTIFY, self._icon(color), tooltip)
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY if self._is_added else win32gui.NIM_ADD, data)
            self._is_added = True
        except win32gui.error as e:
            logger.warning(f"Could not show the tray icon: {e}")

    def _on_update(self, hwnd, message, wparam, lparam) -> int:
        self._show()
        return 0

    def _on_taskbar_created(self, hwnd, message, wparam, lparam) -> int:
        self._is_added = False
        self._show()
        return 0

    def _on_notify(self, hwnd, message, wparam, lparam) -> int:
        if lparam == win32con.WM_LBUTTONUP:
            self.ui.request(Request.LISTEN)
        elif lparam == win32con.WM_RBUTTONUP:
            self._show_menu()
        return 0

    def menu_items(self) -> List[Optional[Tuple[int, str, bool]]]:
        """Returns (id, text, enabled) for each item, or None for a separator."""
        phase = self.ui.view.phase
        is_waiting = phase in (Phase.IDLE, Phase.ASLEEP)
        sleep_text = "Wake up" if phase is Phase.ASLEEP else "Go to sleep"
        return [
            (self.LISTEN, "Listen now", is_waiting),
            (self.SLEEP, sleep_text, is_waiting),
            None,
            (self.COMMANDS, "Edit commands", True),
            (self.SETTINGS, "Edit settings", True),
            (self.LOG, "Open log", _log_file() is not None),
            None,
            (self.QUIT, "Quit Cedric", True),
        ]

    def _show_menu(self) -> None:
        menu = win32gui.CreatePopupMenu()
        try:
            for item in self.menu_items():
                if item is None:
                    win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
                else:
                    item_id, text, enabled = item
                    win32gui.AppendMenu(menu, win32con.MF_STRING if enabled else win32con.MF_GRAYED, item_id, text)
            x, y = win32gui.GetCursorPos()
            try:
                win32gui.SetForegroundWindow(self._hwnd)  # or the menu stays open when clicking elsewhere
            except win32gui.error as e:
                logger.debug(f"Could not bring the menu to the front: {e}")
            win32gui.TrackPopupMenu(menu, win32con.TPM_RIGHTBUTTON, x, y, 0, self._hwnd, None)
            win32gui.PostMessage(self._hwnd, win32con.WM_NULL, 0, 0)
        finally:
            win32gui.DestroyMenu(menu)

    def _on_command(self, hwnd, message, wparam, lparam) -> int:
        item = win32api.LOWORD(wparam)
        if item == self.LISTEN:
            self.ui.request(Request.LISTEN)
        elif item == self.SLEEP:
            self.ui.request(Request.WAKE if self.ui.view.phase is Phase.ASLEEP else Request.SLEEP)
        elif item == self.COMMANDS:
            open_text_file(str(CONFIG_DIR / "commands.yaml"))
        elif item == self.SETTINGS:
            open_text_file(str(CONFIG_DIR / "settings.yaml"))
        elif item == self.LOG and _log_file():
            open_text_file(_log_file())
        elif item == self.QUIT:
            logger.info("Quit from the tray menu.")
            self.ui.quit()
        return 0

    def _on_close(self, hwnd, message, wparam, lparam) -> int:
        win32gui.DestroyWindow(hwnd)
        return 0

    def _on_destroy(self, hwnd, message, wparam, lparam) -> int:
        if self._is_added:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (hwnd, 0))
        self._hwnd = 0
        win32gui.PostQuitMessage(0)
        return 0
