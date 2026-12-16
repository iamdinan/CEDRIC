# Configuration

The files are in `cedric/config/`. The first two can also be opened from the tray menu. Restart Cedric after changing them.

| File | Contents |
|---|---|
| `commands.yaml` | [Voice commands](#commands) |
| `settings.yaml` | [Hotkey, wake word, voice and timeouts](#settings) |
| `explorer_aliases.yaml` | [Folder shortcuts for File Explorer mode](#folder-shortcuts) |

### Local files

Put settings that belong only to your PC in `settings.local.yaml`, and your own folder shortcuts in `explorer_aliases.local.yaml`, next to the normal files. They need only the lines you want to add or change, and Git ignores them:

```yaml
tts:
  rate: 160
```

## Commands

A new website only needs this in `commands.yaml`:

```yaml
- id: wikipedia
  name: Wikipedia
  type: url
  target: "https://www.wikipedia.org"
  needs_internet: true
```

You can then say "open Wikipedia".

| Key | Meaning |
|---|---|
| `id` | Unique name of the command |
| `name` | What you say after "open" |
| `aliases` | Other names for it, for example `["wiki"]` |
| `type`, `target` | What to open, see below |
| `reply` | What Cedric says first. Default: "Opening *name*." |
| `needs_internet` | `true` to check the connection first |
| `browser` | `chrome`, or leave it out for the default browser. Only for `url` |
| `fallback_exe` | App to start if the target cannot be opened. Only for `uri` |
| `description` | Not used yet |

| Type | Target |
|---|---|
| `url` | A web address |
| `exe` | An app name such as `postman`, or the full path of a program. Switches to the app if it is already open |
| `uri` | A Windows link such as `ms-settings:` or `spotify:` |
| `shell` | A command line |
| `special` | Reserved for File Explorer mode |

## Settings

The settings in `settings.yaml` you are most likely to change:

| Setting | Meaning |
|---|---|
| `hotkey` | Makes Cedric listen, for example `ctrl+alt+space` |
| `wakeword.keyword` | The wake word |
| `wakeword.spoken_reply` | `false` replaces "Yes?" with just the beep |
| `wakeword.grace_sec` | How long Cedric waits for a command in the same breath before it replies |
| `thresholds.high_confidence` | From this match score (0 to 100) a command runs without asking |
| `thresholds.low_confidence` | Below this score Cedric says it did not understand; in between it asks "Did you mean ...?" |
| `timeouts.silence_timeout_sec` | How long Cedric waits for you to speak |
| `timeouts.explorer_inactivity_sec` | How long File Explorer mode stays open in silence |
| `tts.rate`, `tts.volume` | Speed in words per minute, and volume from 0 to 1 |
| `explorer.start_folder` | Where File Explorer mode starts if no window is open |
| `explorer.max_entries` | How many entries of a folder can be opened by name |
| `paths` | Where apps are installed, in `settings.local.yaml` |

Cedric looks for missing app paths when it starts and saves what it finds in `settings.local.yaml`, which removes comments from that file. If it picks the wrong program, correct the path there.

## Folder shortcuts

Each line in `explorer_aliases.yaml` or `explorer_aliases.local.yaml` is a spoken name and a folder or file. `~` is your user folder:

```yaml
invoices: "~/Documents/Invoices"
```
