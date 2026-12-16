"""Runs a Vosk recognizer in a separate process.

Giving libvosk one new vocabulary after another corrupts its memory, and sooner or
later the process dies with an access violation that Python cannot catch. File Explorer
mode needs a new vocabulary for every folder, so it uses this worker: when the worker
dies, a new one is started and the current utterance is replayed to it.
"""

import logging
import struct
import subprocess
import sys
from pathlib import Path
from typing import BinaryIO, List, Optional, Tuple

logger = logging.getLogger("cedric.isolated")

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Requests to the worker. All of them are answered, except GRAMMAR.
GRAMMAR, RESET, ACCEPT, RESULT, PARTIAL, FINAL = b"G", b"R", b"A", b"S", b"P", b"F"


def _write(pipe: BinaryIO, data: bytes) -> None:
    pipe.write(struct.pack("<I", len(data)) + data)
    pipe.flush()


def _read(pipe: BinaryIO) -> bytes:
    header = pipe.read(4)
    if len(header) < 4:
        raise EOFError("the other process has gone")
    return pipe.read(struct.unpack("<I", header)[0])


class IsolatedRecognizer:
    """Has the methods of a KaldiRecognizer that Cedric uses, but survives crashes."""

    MAX_ATTEMPTS = 3

    def __init__(self, model: str, sample_rate: int):
        self._args = [sys.executable, "-m", "cedric.core.isolated", model, str(sample_rate)]
        self._process: Optional[subprocess.Popen] = None
        self._grammar = ""
        self._history: List[Tuple[bytes, bytes]] = []  # requests since the last Reset

    def set_grammar(self, grammar_json: str) -> None:
        """Switches the vocabulary. Does not wait, so the worker can load while Cedric speaks."""
        self._grammar = grammar_json
        self._history = []
        try:
            if self._process is None:
                self._start()
            else:
                _write(self._process.stdin, GRAMMAR + grammar_json.encode("utf-8"))
        except OSError:
            self.close()  # it died earlier; the next request starts a new one

    def Reset(self) -> None:
        self._history = []
        self._call(RESET)

    def AcceptWaveform(self, data: bytes) -> bool:
        return self._call(ACCEPT, data) == b"1"

    def Result(self) -> str:
        return self._call(RESULT).decode("utf-8")

    def PartialResult(self) -> str:
        return self._call(PARTIAL).decode("utf-8")

    def FinalResult(self) -> str:
        return self._call(FINAL).decode("utf-8")

    def close(self) -> None:
        """Ends the worker. The next request starts a new one."""
        process, self._process = self._process, None
        if process is None:
            return
        for pipe in (process.stdin, process.stdout):
            try:
                pipe.close()  # the worker exits when its input closes
            except OSError:
                pass
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()

    def _start(self) -> None:
        self._process = subprocess.Popen(
            self._args,
            cwd=PROJECT_ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        _write(self._process.stdin, GRAMMAR + self._grammar.encode("utf-8"))

    def _call(self, op: bytes, data: bytes = b"") -> bytes:
        """Sends a request. If the worker died, starts a new one and repeats the utterance so far."""
        self._history.append((op, data))
        pending = self._history[-1:]
        for _ in range(self.MAX_ATTEMPTS):
            try:
                if self._process is None:
                    self._start()
                    pending = self._history
                answer = b""
                for request in pending:
                    _write(self._process.stdin, b"".join(request))
                    answer = _read(self._process.stdout)
                return answer
            except (OSError, EOFError):
                logger.warning("The speech recognition worker died. Starting a new one.")
                self.close()
        raise RuntimeError("The speech recognition worker keeps crashing")


def _serve(model_name: str, sample_rate: int) -> None:
    """The worker process: answers requests until its input closes."""
    from vosk import KaldiRecognizer, Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(model_name) if Path(model_name).is_dir() else Model(model_name=model_name)
    requests, answers = sys.stdin.buffer, sys.stdout.buffer
    recognizer = None

    while True:
        try:
            request = _read(requests)
        except EOFError:
            return
        op, data = request[:1], request[1:]
        if op == GRAMMAR:
            recognizer = KaldiRecognizer(model, sample_rate, data.decode("utf-8"))
            continue
        answer = ""
        if op == RESET:
            recognizer.Reset()
        elif op == ACCEPT:
            answer = "1" if recognizer.AcceptWaveform(data) else "0"
        elif op == RESULT:
            answer = recognizer.Result()
        elif op == PARTIAL:
            answer = recognizer.PartialResult()
        elif op == FINAL:
            answer = recognizer.FinalResult()
        _write(answers, answer.encode("utf-8"))


if __name__ == "__main__":
    _serve(sys.argv[1], int(sys.argv[2]))
