"""Runs the assistant together with its on-screen interface."""

import signal
import threading
from typing import Callable

import pythoncom

from cedric.ui.bridge import Phase, UiBridge
from cedric.ui.overlay import Overlay
from cedric.ui.tray import TrayIcon


class App:
    """The interface gets the main thread, because Tkinter is only reliable there. The
    assistant blocks while it listens and speaks, so it runs in a thread of its own."""

    def __init__(self, ui: UiBridge):
        self.ui = ui
        self.tray = TrayIcon(ui)
        self.overlay = Overlay(ui, on_change=lambda view: self.tray.update())

    def run(self, run_assistant: Callable[[], bool]) -> bool:
        """Returns what run_assistant returned."""
        results = []

        def work() -> None:
            pythoncom.CoInitialize()  # for the Windows voice and File Explorer
            try:
                results.append(run_assistant())
            finally:
                self.ui.show(phase=Phase.STOPPED)
                pythoncom.CoUninitialize()

        # Ctrl+C would otherwise raise KeyboardInterrupt inside a Tkinter callback, which ignores it
        previous_handler = signal.signal(signal.SIGINT, lambda signum, frame: self.ui.quit())
        worker = threading.Thread(target=work, name="assistant", daemon=True)
        try:
            self.tray.start()
            worker.start()
            self.overlay.run()
            worker.join(timeout=5)
        finally:
            self.tray.stop()
            self.overlay.close()
            signal.signal(signal.SIGINT, previous_handler)
        return bool(results and results[0])
