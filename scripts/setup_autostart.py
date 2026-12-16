"""Starts Cedric at Windows logon, without a console window.

Usage:
    python scripts/setup_autostart.py --install
    python scripts/setup_autostart.py --uninstall
"""

import os
import sys
import argparse
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = Path(os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\CedricAssistant.vbs"))


def get_pythonw_path() -> Path:
    """Returns pythonw.exe (no console) from the project's venv, or from the running Python."""
    candidates = (PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe", Path(sys.executable).with_name("pythonw.exe"))
    return next((p for p in candidates if p.is_file()), Path(sys.executable))


def install_autostart() -> None:
    pythonw = get_pythonw_path()
    run_py = PROJECT_ROOT / "run.py"
    LAUNCHER.write_text(
        'Set WshShell = CreateObject("WScript.Shell")\n'
        f'WshShell.CurrentDirectory = "{PROJECT_ROOT}"\n'
        f'WshShell.Run """{pythonw}"" ""{run_py}""", 0, False\n',
        encoding="utf-8",
    )
    print(f"Cedric will start at logon: {LAUNCHER}")


def uninstall_autostart() -> None:
    if LAUNCHER.is_file():
        LAUNCHER.unlink()
        print("Cedric will no longer start at logon.")
    else:
        print("Cedric auto-start was not installed.")


def main():
    parser = argparse.ArgumentParser(description="Configure Cedric auto-start")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--install", action="store_true", help="start Cedric at logon")
    group.add_argument("--uninstall", action="store_true", help="stop starting Cedric at logon")
    args = parser.parse_args()

    try:
        install_autostart() if args.install else uninstall_autostart()
    except OSError as e:
        sys.exit(f"Failed to configure auto-start: {e}")


if __name__ == "__main__":
    main()
