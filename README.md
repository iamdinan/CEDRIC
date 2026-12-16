# Cedric: Voice Task Assistant (Windows)

Cedric opens apps, websites, files and folders by voice. Wake word detection, speech recognition and speech all run on your machine; only the web commands need internet. It runs at below-normal priority and uses about 165 MB of RAM, or about 335 MB in File Explorer mode.

## Setup

You need Windows 10 or 11 (64-bit), Python 3.11+ and a microphone. The speech model is included in `models/`.

```powershell
.\cedric
```

This runs `cedric.bat`, which you can also double-click. The first run creates `.venv` and installs the packages, which needs internet; later runs start right away. If you interrupt the first run, delete the `.venv` folder and start again. After `requirements.txt` changes, run `.\.venv\Scripts\pip install -r requirements.txt`.

Only one copy runs at a time; a second one closes itself. If the microphone is unplugged, Cedric reconnects when it is back.

To start Cedric at logon without a console window, run it once as above, then use `--install` (or `--uninstall` to undo it):

```powershell
.\.venv\Scripts\python scripts/setup_autostart.py --install
```

## Usage

Say **"Cedric"** or press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Space</kbd>, wait for the reply, then speak:

```
You:    "Cedric"
Cedric: [beep] "Listening."
You:    "Open GitHub"
Cedric: "Opening GitHub."
```

You can also say it in one breath, without waiting: "Cedric, open GitHub".

If Cedric is unsure, it asks "Did you mean ...?". Answer yes or no, or say another command.

| Say | Result |
|---|---|
| "open ..." YouTube, GitHub, Gmail, WhatsApp, Claude, Gemini, ChatGPT | Opens the site in Chrome |
| "open ..." VS Code, Terminal, Spotify, Postman, OpenCode, Antigravity, Settings | Opens the app |
| "open file explorer" | Starts File Explorer mode (below) |
| "what can you do", "help" | Lists commands |
| "repeat that" | Repeats the last reply |
| "cancel", "never mind", "stop" | Cancels |
| "stop listening", "go to sleep" | Ignores the wake word until you press the hotkey |
| "quit", "goodbye", "shut down" | Closes Cedric, after a "yes" |

"Launch", "start", "run" and "pull up" work like "open", and "open" can be left out.

### File Explorer mode

Cedric starts in the folder that is open in File Explorer, or opens a window if there is none. It keeps up when you click into another folder or when files are added, so you can mix mouse and voice.

| Say | Result |
|---|---|
| a folder or file name, with or without "open" | Opens it |
| "go back", "go up" | Previous folder, parent folder |
| "downloads", "documents", "desktop", "c drive", ... | Jumps there |
| "read this folder", "show more" | Reads the entries, 10 at a time |
| "one" to "five", or "none" / "cancel" | Picks from several matches |
| "exit", "done" | Leaves the mode; so do 15 seconds of silence. Say "open done" for a file with that name |

Cedric asks before it runs a program or script, or opens a file it is not sure about.

## Configuration

The files are in `cedric/config/`:

- `commands.yaml`: the voice commands. The options are explained at the top of the file.
- `settings.yaml`: hotkey, wake word, match thresholds, timeouts, voice and app paths. Under `wakeword`, `spoken_reply: false` replaces "Yes?" with just the beep, and `grace_sec` is how long Cedric waits for a command in the same breath before it replies. Cedric fills in missing app paths itself, which rewrites the file and drops any comments.
- `explorer_aliases.yaml`: shortcuts for File Explorer mode.

A new website only needs this in `commands.yaml`:

```yaml
- id: wikipedia
  name: Wikipedia
  type: url
  target: "https://www.wikipedia.org"
  needs_internet: true
```

## Development

```powershell
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python tests/replay_tool.py --text "open github"
```

The replay tool shows how Cedric would interpret text or a recording without opening anything. Every utterance and its match score is logged to `logs/cedric.log`. See [DESIGN.md](DESIGN.md) for how it works and what is planned.
