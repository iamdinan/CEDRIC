# Cedric: design notes

## How it works

```
IDLE ── wake word or hotkey ──> LISTENING ── utterance ──> router
  matched (score >= 85)   speak the reply, launch        -> IDLE
  unsure  (65 to 85)      "Did you mean X?"              -> AWAITING_CONFIRMATION
  no match                "Sorry, I didn't get that."    -> IDLE
  "open file explorer"                                   -> EXPLORER_NAV
```

| File | Role |
|---|---|
| `cedric/main.py` | State machine, startup, error recovery |
| `cedric/core/wakeword.py` | Wake word and hotkey |
| `cedric/core/audio.py`, `stt.py`, `tts.py` | Microphone, speech recognition (Vosk), speech (SAPI5) |
| `cedric/core/router.py`, `registry.py` | Matches text to the commands in `commands.yaml` |
| `cedric/core/actions.py` | Launches apps and URLs |
| `cedric/modes/explorer_nav.py` | File Explorer mode |

## Decisions worth keeping

- **Restricted vocabulary first.** Vosk only listens for known phrases, rebuilt for every folder in Explorer mode. If that yields nothing, the same audio is retried with open vocabulary.
- **Recognizers are reused.** Creating a Vosk recognizer with a vocabulary sometimes crashes the process (after 11 to 270 of them in stress tests), and Python cannot catch it.
- **SAPI5 directly, not pyttsx3.** pyttsx3 2.99 goes silent after the first utterance.
- **Whole-phrase scoring.** Built-in commands use `fuzz.ratio`; token-based scores let a stray "go" trigger "go to sleep".
- **The microphone is paused while Cedric speaks**, so it does not hear itself.
- **Programs are never run without a "yes"** in Explorer mode.

## Known limitations

- Every new folder in Explorer mode needs a new recognizer, so a long session can still crash.
- Anything said during the wake reply is lost.
- Short unknown names ("open dog") often lead to a wrong "Did you mean ...?".
- Similar sounds ("said rick") can trigger the wake word.
- In Explorer mode, any name containing "done", "exit", "quit" or "cedric" leaves the mode, shortcuts match parts of words, and "cancel" while choosing also leaves it.
- Apps inherit Cedric's below-normal priority.
- A lost microphone is not reconnected, a second running copy is not prevented, and there is no voice command to quit.

## Planned: LLM fallback

Not built yet. The rule router stays first; a local model is only asked when its score is below `low_confidence`.

- Small instruct model (for example Qwen2.5 1.5B or Llama 3.2 1B/3B, Q4) through llama.cpp or Ollama, using 3 to 4 threads, loaded on demand and unloaded after 1 to 2 idle minutes. Cedric says "One moment" while it loads.
- The prompt is built from each command's `id` and `description`, plus the last action, last utterance and current Explorer folder.
- Output is grammar-constrained JSON, checked against the registry. The model never executes anything itself.
- This adds free phrasing, multi-step commands, requests like "open the latest PDF in downloads", follow-ups ("close that"), and new actions such as reminders.
