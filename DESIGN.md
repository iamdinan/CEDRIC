# Cedric: design notes

## How it works

```
IDLE ── wake word or hotkey ──> LISTENING ── utterance ──> router
IDLE ── "Cedric, open ..." in one breath ────────────────> router
  matched (score >= 85)   speak the reply, launch        -> IDLE
  unsure  (65 to 85)      "Did you mean X?"              -> AWAITING_CONFIRMATION
  no match                "Sorry, I didn't get that."    -> IDLE
  "open file explorer"                                   -> EXPLORER_NAV
  "quit"                  "Do you want me to quit?"      -> AWAITING_CONFIRMATION
```

| File | Role |
|---|---|
| `cedric.bat`, `run.py` | Launcher with first-time setup; entry point |
| `cedric/main.py` | State machine, startup, error recovery, single instance check |
| `cedric/core/wakeword.py` | Wake word and hotkey |
| `cedric/core/audio.py`, `stt.py`, `tts.py` | Microphone, speech recognition (Vosk), speech (SAPI5) |
| `cedric/core/isolated.py` | Speech recognition in a separate process, for File Explorer mode |
| `cedric/core/router.py`, `registry.py` | Matches text to the commands in `commands.yaml` |
| `cedric/core/actions.py`, `priority.py` | Launches apps and URLs; process priority |
| `cedric/core/explorer_window.py` | Reads and changes the folder shown in the Explorer window |
| `cedric/modes/explorer_nav.py` | File Explorer mode |

## Decisions worth keeping

- **Restricted vocabulary first.** Vosk only listens for known phrases, rebuilt for every folder in Explorer mode. If that yields nothing, the same audio is retried with open vocabulary.
- **Changing vocabularies run in a worker process.** Giving Vosk one new vocabulary after another corrupts its memory. The process then dies while creating a recognizer or while decoding, after anywhere from 1 to 500 vocabularies in stress tests, and Python cannot catch it. `SetGrammar`, never freeing recognizers and leaving out unknown words do not help. So Explorer mode uses `IsolatedRecognizer`: when its worker dies, a new one starts and the current utterance is replayed. In a test with 1000 vocabularies the worker died 19 times, every utterance still got an answer, and 98.8% were transcribed correctly.
- **Cedric's own process creates only three recognizers** (commands, open vocabulary, wake word) and reuses them, which never crashed in tests. Do not call `set_grammar` with varying phrases without `isolated=True`.
- **The wake word grammar contains decoys** such as "said" and "Patrick". Without them Vosk has nothing closer to choose and hears "Cedric" in anything similar.
- **The last 1.5 seconds before the wake word fires are kept** and decoded again with the command vocabulary, because the wake word is only recognized after the next word has begun. If no command follows within `grace_sec`, Cedric replies as usual.
- **Explorer mode follows the Explorer window.** While it waits for speech, it checks once a second which folder the active tab of the last used window shows, and whether the names in that folder changed. It then switches silently, because speaking would pause the microphone. For 3 seconds after Cedric itself changes the folder, the window may still show the old one and is not followed.
- **Audio is handed back only when the vocabulary changes.** A new recognizer would miss the start of a word that was just being said. The same recognizer must not get audio twice: Vosk keeps what it has not decoded yet, even after `Reset`, and would hear "go go up".
- **SAPI5 directly, not pyttsx3.** pyttsx3 2.99 goes silent after the first utterance.
- **Whole-phrase scoring.** Built-in commands use `fuzz.ratio`; token-based scores let a stray "go" trigger "go to sleep". Names are compared without "open", which otherwise makes "open dog" resemble "open code".
- **The microphone is paused while Cedric speaks**, so it does not hear itself.
- **Programs are never run without a "yes"** in Explorer mode, and Cedric does not quit without one.
- **Launches go through `normal_priority()`**, because programs inherit Cedric's below-normal priority.
- **A silent stream means a lost microphone.** PortAudio reports no error, but a working stream delivers audio even in a quiet room. PortAudio has to be restarted to see new devices.

## Known limitations

- File Explorer mode loads a second copy of the speech model, about 170 MB of RAM until you leave it. After a worker crash the current command takes up to about 1.5 seconds longer.
- Anything said while the wake reply is being spoken is lost. Say the command in one breath with "Cedric", or set `spoken_reply: false`.
- Words that nearly rhyme with "Cedric" ("seed trick", "theatric") can still trigger the wake word. In tests with the two Windows voices, phrases chosen to sound similar triggered it 15% of the time, down from 39%. Other voices and accents were not measured.
- Names that sound or look like a command ("open male", "open maps") still lead to "Did you mean Gmail?".
- In Explorer mode, a bare "done", "exit", "quit" or "cedric" always leaves the mode. Say "open done" for a file with that name.
- Explorer mode looks at one folder at a time, not at subfolders, and can open only the first `max_entries` names (500). It does not follow places that are not folders, such as "Home" and "This PC". Switching between several tabs in one window was not tested.
- A lost microphone is noticed after 3 seconds and reported only in the log. Switching to another default microphone while the old one still works needs a restart.

## Planned: LLM fallback

Not built yet. The rule router stays first; a local model is only asked when its score is below `low_confidence`.

- Small instruct model (for example Qwen2.5 1.5B or Llama 3.2 1B/3B, Q4) through llama.cpp or Ollama, using 3 to 4 threads, loaded on demand and unloaded after 1 to 2 idle minutes. Cedric says "One moment" while it loads.
- The prompt is built from each command's `id` and `description`, plus the last action, last utterance and current Explorer folder.
- Output is grammar-constrained JSON, checked against the registry. The model never executes anything itself.
- This adds free phrasing, multi-step commands, requests like "open the latest PDF in downloads", follow-ups ("close that"), and new actions such as reminders.
