"""The card at the bottom of the screen that shows what Cedric hears and says."""

import ctypes
import logging
import math
import time
import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, List, Tuple

import win32api
import win32con
import win32gui

from cedric.ui.bridge import Phase, UiBridge, View

logger = logging.getLogger("cedric.overlay")

BACKGROUND = "#202124"
BORDER = "#3c4043"
BUTTON = "#35373b"
BUTTON_HOVER = "#4a4d52"
TEXT = "#f1f3f4"
MUTED = "#9aa0a6"
DOT_COLORS = {Phase.LISTENING: "#34c77b", Phase.SPEAKING: "#5b9dff"}

MAX_REPLY = 220
MAX_LABEL = 48


def shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def shorten_name(name: str, limit: int) -> str:
    """Keeps the end, because the extension may be what tells two files apart."""
    return name if len(name) <= limit else f"{name[: limit - 11]}…{name[-10:]}"


def card_text(view: View) -> Tuple[str, str]:
    """Returns the small line and the main line for a view."""
    if view.folder:
        small = f"File Explorer  ·  {shorten(view.folder, 36)}"
    else:
        small = f"“{shorten(view.heard, MAX_LABEL)}”" if view.heard else "Cedric"

    if view.phase is Phase.LISTENING and not view.choices:
        main = "No microphone found" if view.mic_lost else "Listening…"
    else:
        main = shorten(view.reply, MAX_REPLY)
    return small, main


class Overlay:
    """Shows the assistant's view. Never takes the keyboard focus from the active window."""

    WIDTH = 380
    MARGIN = 24  # to the edge of the screen
    MAX_CHOICES = 6  # five matches and "None"
    OPACITY = 0.97
    LINGER_SEC = 1.8  # how long the last reply stays after Cedric has finished
    FADE_SEC = 0.15
    VISIBLE_POLL_MS = 33
    HIDDEN_POLL_MS = 100

    def __init__(self, ui: UiBridge, on_change: Callable[[View], None] = lambda view: None):
        self.ui = ui
        self.on_change = on_change
        self._view = View()
        self._is_visible = False
        self._opacity = 0.0
        self._idle_since = 0.0
        self._last_tick = time.monotonic()

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # otherwise Windows stretches the card, which blurs it
        except OSError:
            pass  # already set
        self.root = tk.Tk()
        self.root.report_callback_exception = self._log_error  # there is no console under pythonw.exe
        self.root.title("Cedric")
        self.root.overrideredirect(True)  # no title bar
        self.root.geometry("1x1+-10000+-10000")
        self.root.configure(bg=BACKGROUND)
        self.root.attributes("-topmost", True, "-alpha", 0.0)
        self._scale = self.root.winfo_fpixels("1i") / 96
        self._build()
        self.root.update_idletasks()
        self._style_window()
        # From here on the window is shown and hidden behind Tkinter's back: its own
        # deiconify() would take the keyboard focus from the active window
        self.root.update()
        win32gui.ShowWindow(self.hwnd, win32con.SW_HIDE)

    @staticmethod
    def _log_error(*exc_info) -> None:
        logger.error("Error in the overlay", exc_info=exc_info)

    def _px(self, size: float) -> int:
        return round(size * self._scale)

    def _build(self) -> None:
        # Kept as attributes: Tkinter deletes a font when its Python object goes away
        self._small_font = tkfont.Font(family="Segoe UI", size=9)
        self._main_font = tkfont.Font(family="Segoe UI", size=12)
        self._button_font = tkfont.Font(family="Segoe UI", size=10)

        card = tk.Frame(self.root, bg=BACKGROUND, padx=self._px(16), pady=self._px(12))
        card.pack(fill="both", expand=True)
        card.columnconfigure(1, weight=1)

        size = self._px(26)
        self._dot_canvas = tk.Canvas(card, width=size, height=size, bg=BACKGROUND, highlightthickness=0)
        self._dot_canvas.grid(row=0, column=0, rowspan=2, padx=(0, self._px(12)))
        self._dot = self._dot_canvas.create_oval(0, 0, 0, 0, width=0)

        text_width = self._px(self.WIDTH - 16 * 2 - 26 - 12 - 28)
        self._small = tk.Label(card, font=self._small_font, fg=MUTED, bg=BACKGROUND, anchor="w", pady=0)
        self._small.grid(row=0, column=1, sticky="ew")
        self._main = tk.Label(
            card, font=self._main_font, fg=TEXT, bg=BACKGROUND, anchor="w", justify="left", wraplength=text_width, pady=0
        )
        self._main.grid(row=1, column=1, sticky="ew")

        self._close = tk.Label(card, text="✕", font=self._button_font, fg=MUTED, bg=BACKGROUND, padx=self._px(6))
        self._close.grid(row=0, column=2, rowspan=2, sticky="ne")
        self._close.bind("<Button-1>", lambda event: self._click(self._view.dismiss))
        self._close.bind("<Enter>", lambda event: self._close.configure(fg=TEXT))
        self._close.bind("<Leave>", lambda event: self._close.configure(fg=MUTED))

        self._button_row = tk.Frame(card, bg=BACKGROUND)
        self._button_row.columnconfigure((0, 1), weight=1, uniform="choices")
        self._buttons: List[tk.Label] = [self._make_button(i) for i in range(self.MAX_CHOICES)]

    def _make_button(self, index: int) -> tk.Label:
        button = tk.Label(
            self._button_row, font=self._button_font, fg=TEXT, bg=BUTTON, padx=self._px(10), pady=self._px(5)
        )
        button.bind("<Button-1>", lambda event: self._click_choice(index))
        button.bind("<Enter>", lambda event: button.configure(bg=BUTTON_HOVER))
        button.bind("<Leave>", lambda event: button.configure(bg=BUTTON))
        return button

    def _style_window(self) -> None:
        hwnd = win32gui.GetAncestor(self.root.winfo_id(), win32con.GA_ROOT)
        style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
        style |= win32con.WS_EX_NOACTIVATE | win32con.WS_EX_TOOLWINDOW  # no focus, not in Alt+Tab
        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, style)
        self.hwnd = hwnd

        # Round corners and border colour. Windows 10 does not know these and keeps square corners.
        red, green, blue = (int(BORDER[i : i + 2], 16) for i in (1, 3, 5))
        for attribute, value in ((33, 2), (34, red | green << 8 | blue << 16)):
            setting = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(setting), ctypes.sizeof(setting))

    # --- Clicks ---

    def _click_choice(self, index: int) -> None:
        if index < len(self._view.choices):
            self._click(self._view.choices[index].answer)

    def _click(self, answer: str) -> None:
        if answer is not None:
            self.ui.answer(self._view.prompt, answer)  # the prompt on screen, not the newest one

    # --- Updates ---

    def run(self) -> None:
        """Shows the overlay until Cedric has stopped. Must run in the thread that created it."""
        self._tick()
        self.root.mainloop()

    def close(self) -> None:
        self.root.destroy()

    def _tick(self) -> None:
        # Scheduled first, so that an error in here does not end the updates
        self.root.after(self.VISIBLE_POLL_MS if self._is_visible else self.HIDDEN_POLL_MS, self._tick)
        self.update_view()

    def update_view(self) -> None:
        now = time.monotonic()
        elapsed, self._last_tick = now - self._last_tick, now

        view = self.ui.view
        if view is not self._view:
            was_active = self._view.phase in DOT_COLORS
            self._view = view
            if view.phase in DOT_COLORS:
                self._draw(view)
            elif was_active:
                self._idle_since = now
            self.on_change(view)
        if view.phase is Phase.STOPPED:
            self.root.quit()
            return

        is_active = view.phase in DOT_COLORS
        lingers = bool(view.reply) and self._idle_since > 0 and now - self._idle_since < self.LINGER_SEC
        self._fade(is_active or lingers, elapsed)
        if self._is_visible:
            self._animate_dot(now)

    def _draw(self, view: View) -> None:
        small, main = card_text(view)
        self._small.configure(text=small)
        self._main.configure(text=main)
        if view.dismiss is None:
            self._close.grid_remove()
        else:
            self._close.grid()

        is_list = len(view.choices) > 2  # otherwise yes and no, next to each other
        for index, button in enumerate(self._buttons):
            if index >= len(view.choices):
                button.grid_remove()
                continue
            button.configure(
                text=shorten_name(view.choices[index].label, MAX_LABEL), anchor="w" if is_list else "center", bg=BUTTON
            )
            button.grid(
                row=index if is_list else 0,
                column=0 if is_list else index,
                columnspan=2 if is_list else 1,
                sticky="ew",
                padx=0 if is_list else self._px(3),
                pady=self._px(2),
            )
        if view.choices:
            self._button_row.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(self._px(10), 0))
        else:
            self._button_row.grid_remove()
        self._place()

    def _place(self) -> None:
        """Puts the card at the bottom centre of the screen that shows the active window."""
        self.root.update_idletasks()
        width, height = self._px(self.WIDTH), self.root.winfo_reqheight()
        monitor = win32api.MonitorFromWindow(win32gui.GetForegroundWindow(), win32con.MONITOR_DEFAULTTOPRIMARY)
        left, _, right, bottom = win32api.GetMonitorInfo(monitor)["Work"]
        x, y = (left + right - width) // 2, bottom - height - self._px(self.MARGIN)
        self.root.geometry(f"{width}x{height}+{x}+{y}")  # "+-5" is left of the main screen, "-5" is not
        self.root.update_idletasks()  # now, because showing the window discards a move that is still pending

    def _fade(self, show: bool, elapsed: float) -> None:
        if show and not self._is_visible:
            win32gui.SetWindowPos(
                self.hwnd,
                win32con.HWND_TOPMOST,
                *(0, 0, 0, 0),
                win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW,
            )
            self._is_visible = True
            elapsed = self.VISIBLE_POLL_MS / 1000
        if not self._is_visible:
            return
        step = elapsed / self.FADE_SEC
        opacity = min(1.0, self._opacity + step) if show else max(0.0, self._opacity - step)
        if opacity != self._opacity:
            self._opacity = opacity
            self.root.attributes("-alpha", opacity * self.OPACITY)
        if opacity == 0.0:
            win32gui.ShowWindow(self.hwnd, win32con.SW_HIDE)
            self._is_visible = False

    def _animate_dot(self, now: float) -> None:
        phase = self._view.phase
        size = 0.42 + 0.08 * math.sin(now * 5) if phase is Phase.LISTENING else 0.32
        centre = self._px(26) / 2
        radius = centre * 2 * size
        self._dot_canvas.coords(self._dot, centre - radius, centre - radius, centre + radius, centre + radius)
        self._dot_canvas.itemconfigure(self._dot, fill=DOT_COLORS.get(phase, MUTED))
