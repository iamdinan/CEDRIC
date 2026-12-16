![Cedric: open apps, websites, files and folders by voice](docs/images/banner.svg)

# Cedric

Cedric is a lightweight voice assistant for Windows that opens apps, websites, files and folders. Speech is processed on your machine, so only the web commands need internet. It uses about 185 MB of RAM.

## Quick start

You need Windows 10 or 11 (64-bit), Python 3.11+ and a microphone.

```powershell
.\cedric
```

The first run installs what Cedric needs, which requires internet. When the tray icon turns blue, say:

> **"Cedric, open GitHub"**

You can also press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Space</kbd>, wait for the reply, and speak. Some things to try:

- "open YouTube", "open VS Code", "open Settings"
- "open file explorer", then the name of a folder or file
- "what can you do"
- "go to sleep", "quit"

A card at the bottom of the screen shows what Cedric hears and says. Right-click the tray icon for the menu.

## Documentation

- [Using Cedric](docs/usage.md): all commands, File Explorer mode, starting at logon, troubleshooting
- [Configuration](docs/configuration.md): add commands, change the hotkey, wake word and voice
- [Design and development](docs/design.md): tests, how it works, limitations, plans
