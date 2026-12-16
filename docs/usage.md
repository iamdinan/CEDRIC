# Using Cedric

- [Starting and stopping](#starting-and-stopping)
- [Voice commands](#voice-commands)
- [File Explorer mode](#file-explorer-mode)
- [On screen](#on-screen)
- [Troubleshooting](#troubleshooting)

## Starting and stopping

Run `.\cedric`, or double-click `cedric.bat`. Only one copy runs at a time; a second one closes itself.

To stop Cedric, say "quit", choose **Quit Cedric** in the tray menu, or press <kbd>Ctrl</kbd>+<kbd>C</kbd> in its console.

To start Cedric at logon without a console window, run it once as above, then:

```powershell
.\.venv\Scripts\python scripts/setup_autostart.py --install
```

Use `--uninstall` to undo this.

## Voice commands

Say **"Cedric"** or press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Space</kbd>, wait for the reply, then speak. Or say it all in one breath: "Cedric, open GitHub".

| Say | Result |
|---|---|
| "open ..." YouTube, GitHub, Gmail, WhatsApp, Claude, Gemini, ChatGPT | Opens the site in Chrome |
| "open ..." VS Code, Terminal, Spotify, Postman, OpenCode, Antigravity, Settings | Opens the app |
| "open file explorer" | Starts [File Explorer mode](#file-explorer-mode) |
| "what can you do", "help" | Lists commands |
| "repeat that" | Repeats the last reply |
| "cancel", "never mind", "stop" | Cancels |
| "stop listening", "go to sleep" | Ignores the wake word until you press the hotkey or wake Cedric from the tray |
| "quit", "goodbye", "shut down" | Closes Cedric, after a "yes" |

"Launch", "start", "run" and "pull up" work like "open", and "open" can be left out.

If Cedric is unsure, it asks "Did you mean ...?". Answer yes or no, or say another command.

To add your own commands, see [Configuration](configuration.md#commands).

## File Explorer mode

Cedric starts in the folder that is open in File Explorer, or opens a window if there is none. It keeps up when you click into another folder or when files are added, so you can mix mouse and voice.

| Say | Result |
|---|---|
| a folder or file name, with or without "open" | Opens it |
| "go back", "go up" | Previous folder, parent folder |
| "downloads", "documents", "desktop", "c drive", ... | Jumps there |
| "read this folder", "show more" | Reads the entries, 10 at a time |
| "one" to "five", or "none" / "cancel" | Picks from several matches |
| "exit", "done" | Leaves the mode; so do 15 seconds of silence |

Cedric asks before it runs a program or script, or opens a file it is not sure about.

## On screen

**The card** at the bottom of the screen shows what Cedric heard and says. A green dot means it is listening, a blue one that it is talking. When Cedric asks something, you can click the answer instead of saying it, even while it is still talking. The card never takes the keyboard focus.

**The tray icon** shows what Cedric is doing:

| Colour | Meaning |
|---|---|
| Blue | Ready, waiting for the wake word |
| Green | Listening or talking |
| Grey | Starting or asleep |
| Red | No microphone found |

Click the icon to make Cedric listen. Right-click it to put Cedric to sleep, open the commands, settings or log, or quit.

To run without the card and the icon, use `.\cedric --no-ui`.

## Troubleshooting

| Problem | What to do |
|---|---|
| The first run was interrupted | Delete the `.venv` folder and run `.\cedric` again |
| Errors about missing packages after an update | Run `.\.venv\Scripts\pip install -r requirements.txt` |
| There is no tray icon | Windows may hide it behind the **^** arrow next to the clock. Drag it out to keep it visible |
| The microphone was unplugged | Plug it in again; Cedric reconnects by itself |
| Cedric uses the wrong microphone | Change the default microphone in Windows, then restart Cedric |
| Cedric misses the start of a command | It cannot hear you while it replies "Yes?". Say the command in one breath with "Cedric", or [turn the reply off](configuration.md#settings) |
| Cedric wakes up by mistake | Words that nearly rhyme with "Cedric", such as "theatric", can trigger it. Say "go to sleep" when you do not need it |
| "Did you mean Gmail?" when you said "open maps" | Cedric has no such command and offers the closest one. Say no, or [add the command](configuration.md#commands) |
| A file called "done" or "exit" closes File Explorer mode | Say "open done" |
| A file is not found in File Explorer mode | Cedric looks only in the current folder, not in subfolders, and at no more than 500 entries |
| Anything else | Open the log from the tray menu, or look at `logs/cedric.log`. It lists everything Cedric heard and how well it matched |
