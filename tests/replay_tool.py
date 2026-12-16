"""Runs text or a WAV recording through Cedric's router without opening anything.

Usage:
    python tests/replay_tool.py --text "open youtube"
    python tests/replay_tool.py --text-file queries.txt
    python tests/replay_tool.py --wav sample.wav      (mono, 16-bit, 16 kHz)
"""

import argparse
import json
import sys
import wave
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from vosk import KaldiRecognizer

from cedric.core.registry import CommandRegistry
from cedric.core.router import RuleRouter, normalize_utterance
from cedric.core.stt import VoskSTT


def replay_text(router: RuleRouter, text: str) -> None:
    result = router.route(text)
    print(f"\n--- Utterance: '{text}' ---")
    print(f"  Normalized:  '{normalize_utterance(text)}'")
    print(f"  Status:      {result.status} ({result.confidence:.1f}%, closest: '{result.matched_phrase}')")
    if result.command:
        print(f"  Command:     {result.command.id}: {result.command.type} -> {result.command.target}")
    elif result.meta_action:
        print(f"  Built-in:    {result.meta_action}")


def transcribe(wav_path: str) -> str:
    """Transcribes a recording with open vocabulary."""
    with wave.open(wav_path, "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 16000):
            sys.exit("Error: the WAV file must be mono, 16-bit, 16 kHz.")
        recognizer = KaldiRecognizer(VoskSTT().model, 16000)
        recognizer.AcceptWaveform(wav.readframes(wav.getnframes()))
    return json.loads(recognizer.FinalResult())["text"]


def main():
    parser = argparse.ArgumentParser(description="Cedric router and speech replay tool")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--text", help="one utterance")
    group.add_argument("--text-file", help="file with one utterance per line; # starts a comment")
    group.add_argument("--wav", help="recording to transcribe and route")
    args = parser.parse_args()

    router = RuleRouter(CommandRegistry(str(PROJECT_ROOT / "cedric" / "config" / "commands.yaml")))

    if args.text:
        replay_text(router, args.text)
    elif args.text_file:
        for line in Path(args.text_file).read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                replay_text(router, line.strip())
    else:
        transcript = transcribe(args.wav)
        print(f"Transcript: '{transcript}'")
        if transcript:
            replay_text(router, transcript)


if __name__ == "__main__":
    main()
