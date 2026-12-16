"""Cedric: main application and state machine."""

import logging
import random
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from cedric.core.actions import execute_action, resolve_exe_path
from cedric.core.audio import AudioStreamManager, play_wake_beep
from cedric.core.net import is_online
from cedric.core.priority import set_below_normal_priority
from cedric.core.registry import CommandEntry, CommandRegistry
from cedric.core.router import RuleRouter, normalize_utterance
from cedric.core.stt import DEFAULT_MODEL, VoskSTT
from cedric.core.tts import SapiSpeaker
from cedric.core.wakeword import PushToTalkTrigger, VoskWakeWordEngine
from cedric.modes.explorer_nav import ExplorerNavMode

PROJECT_ROOT = Path(__file__).resolve().parent.parent

logger = logging.getLogger("cedric.main")


def setup_logging(config: Dict[str, Any]) -> None:
    """Logs to a rotating file, and to the console if there is one."""
    log_path = PROJECT_ROOT / config.get("file", "logs/cedric.log")  # an absolute path stays as it is
    log_path.parent.mkdir(parents=True, exist_ok=True)

    handlers = [
        RotatingFileHandler(
            log_path,
            maxBytes=config.get("max_bytes", 5 * 1024 * 1024),
            backupCount=config.get("backup_count", 5),
            encoding="utf-8",
        )
    ]
    if sys.stdout is not None:  # there is no console under pythonw.exe
        handlers.append(logging.StreamHandler(sys.stdout))

    logging.basicConfig(
        level=getattr(logging, config.get("level", "INFO").upper(), logging.INFO),
        format="[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
        force=True,
    )


class CedricAssistant:
    """State machine controller for Cedric."""

    STATE_IDLE = "IDLE"
    STATE_LISTENING = "LISTENING"
    STATE_AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    STATE_EXPLORER_NAV = "EXPLORER_NAV"

    # Consecutive failed steps before giving up
    MAX_CONSECUTIVE_ERRORS = 5

    WAKE_RESPONSES = ["Yes?", "Listening.", "Go ahead."]
    YES_ANSWERS = {"yes", "yeah", "yep", "sure", "correct", "do it", "open"}
    NO_ANSWERS = {"no", "nope", "cancel", "never mind", "wrong"}

    # Apps whose paths are discovered at startup: settings.yaml key -> executable name
    APPS = {
        "vscode": "code",
        "antigravity": "antigravity",
        "opencode": "opencode",
        "postman": "postman",
        "spotify": "spotify",
        "terminal": "wt.exe",
    }

    def __init__(self, config_dir: Optional[str] = None):
        config_path = Path(config_dir) if config_dir else PROJECT_ROOT / "cedric" / "config"
        self.settings_file = config_path / "settings.yaml"
        self.settings = self._load_settings()
        setup_logging(self._section("logging"))
        set_below_normal_priority()

        audio_cfg = self._section("audio")
        sample_rate = audio_cfg.get("sample_rate", 16000)
        self.audio_manager = AudioStreamManager(
            sample_rate=sample_rate,
            frame_length=audio_cfg.get("frame_length", 512),
            channels=audio_cfg.get("channels", 1),
        )

        # The microphone is paused while Cedric speaks, so it does not hear itself
        tts_cfg = self._section("tts")
        self.speaker = SapiSpeaker(
            rate=tts_cfg.get("rate", 185),
            volume=tts_cfg.get("volume", 1.0),
            voice_id=tts_cfg.get("voice"),
            on_start=self.audio_manager.pause,
            on_finish=self.audio_manager.resume,
        )

        self.registry = CommandRegistry(str(config_path / "commands.yaml"))
        thresholds = self._section("thresholds")
        self.router = RuleRouter(
            registry=self.registry,
            high_confidence=thresholds.get("high_confidence", 85.0),
            low_confidence=thresholds.get("low_confidence", 65.0),
        )

        stt_cfg = self._section("stt")
        self.stt = VoskSTT(
            model_path=stt_cfg.get("model_path"),
            model_name=stt_cfg.get("model_name", DEFAULT_MODEL),
            sample_rate=sample_rate,
        )
        self._use_command_grammar()

        self.keyword = self._section("wakeword").get("keyword", "Cedric")
        self.wakeword_engine = VoskWakeWordEngine(self.stt.model, self.keyword, sample_rate)

        self.hotkey = self.settings.get("hotkey", "ctrl+alt+space")
        self.ptt_trigger = PushToTalkTrigger(self.hotkey, on_trigger=self._on_hotkey)

        timeouts = self._section("timeouts")
        self.silence_timeout = timeouts.get("silence_timeout_sec", 5.0)
        explorer_cfg = self._section("explorer")
        self.explorer_nav = ExplorerNavMode(
            speaker=self.speaker,
            stt_engine=self.stt,
            start_folder=explorer_cfg.get("start_folder", "~"),
            show_hidden=explorer_cfg.get("show_hidden", False),
            max_entries=explorer_cfg.get("max_entries", 500),
            alias_file=str(config_path / "explorer_aliases.yaml"),
            inactivity_timeout_sec=timeouts.get("explorer_inactivity_sec", 15.0),
        )

        self.state = self.STATE_IDLE
        self.is_running = False
        self.sleep_paused = False  # set by the "stop listening" command
        self.pending_command: Optional[CommandEntry] = None  # waiting for a yes/no
        self.last_reply = "I haven't said anything yet."
        self._wake_requested = False
        self._last_wake_reply: Optional[str] = None
        self._consecutive_errors = 0

        self._update_app_paths()

    # --- Settings ---

    def _section(self, name: str) -> Dict[str, Any]:
        return self.settings.get(name) or {}

    def _load_settings(self) -> Dict[str, Any]:
        if not self.settings_file.is_file():
            return {}
        with open(self.settings_file, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    def _save_settings(self) -> None:
        try:
            with open(self.settings_file, "w", encoding="utf-8") as f:
                yaml.safe_dump(self.settings, f, default_flow_style=False, sort_keys=False)
            logger.info(f"Updated settings saved to {self.settings_file}")
        except Exception as e:
            logger.error(f"Failed to save settings: {e}")

    def _update_app_paths(self) -> None:
        """Finds apps whose configured path is missing, and saves the result to settings.yaml."""
        paths = self.settings.setdefault("paths", {})
        updated = False
        for key, target in self.APPS.items():
            if paths.get(key) and Path(paths[key]).exists():
                continue
            resolved = resolve_exe_path(target, paths)
            if resolved:
                paths[key] = resolved
                logger.info(f"Resolved path for '{key}': {resolved}")
                updated = True
            else:
                logger.warning(f"Could not automatically locate path for app '{key}' (target: {target})")
        if updated:
            self._save_settings()

    def _use_command_grammar(self) -> None:
        """Restricts speech recognition to the commands in the registry and the built-in ones."""
        built_in = [p for phrases in RuleRouter.META_COMMANDS.values() for p in phrases]
        self.stt.set_grammar(self.registry.get_all_spoken_phrases() + built_in)

    # --- Main loop ---

    def start(self) -> None:
        """Runs Cedric until it is stopped."""
        logger.info("Starting Cedric Voice Task Assistant...")
        self.ptt_trigger.start()
        if not self.audio_manager.start():
            logger.error("Failed to start audio stream. Cedric cannot hear anything without a microphone.")

        if self.wakeword_engine.is_available:
            logger.info(f"Wake word active. Say '{self.keyword}' or press {self.hotkey} to speak.")
        else:
            logger.warning(f"Wake word engine not active. Press {self.hotkey} to speak.")

        self.is_running = True
        try:
            while self.is_running:
                self._run_guarded_step()
                time.sleep(0.01)
        except KeyboardInterrupt:
            logger.info("Cedric terminated by user.")
        finally:
            self.stop()

    def stop(self) -> None:
        self.is_running = False
        self.audio_manager.stop()
        self.ptt_trigger.stop()
        self.wakeword_engine.close()
        logger.info("Cedric stopped.")

    def _run_guarded_step(self) -> None:
        """Runs one step. An error is logged and Cedric returns to IDLE instead of dying;
        if steps keep failing back to back, it says so and shuts down."""
        try:
            self._run_state_step()
            self._consecutive_errors = 0
            return
        except Exception:
            self._consecutive_errors += 1
            logger.exception(f"Error in state {self.state} ({self._consecutive_errors}/{self.MAX_CONSECUTIVE_ERRORS})")

        if self._consecutive_errors >= self.MAX_CONSECUTIVE_ERRORS:
            logger.critical("Too many errors in a row. Shutting down.")
            self._say("Cedric ran into a problem and has to close.")
            self.is_running = False
            return

        self.audio_manager.resume()
        if self.state == self.STATE_EXPLORER_NAV:
            self._leave_explorer_nav()
        self.state = self.STATE_IDLE
        self.pending_command = None
        time.sleep(0.5)

    def _run_state_step(self) -> None:
        if self.state == self.STATE_IDLE:
            self._handle_idle_state()
        elif self.state == self.STATE_LISTENING:
            self._handle_listening_state()
        elif self.state == self.STATE_AWAITING_CONFIRMATION:
            self._handle_confirmation_state()
        elif self.state == self.STATE_EXPLORER_NAV:
            self._handle_explorer_nav_state()

    def _say(self, text: str) -> None:
        """Speaks a reply and remembers it for "repeat that"."""
        self.last_reply = text
        self.speaker.speak(text)

    # --- States ---

    def _on_hotkey(self) -> None:
        if self.state == self.STATE_IDLE:
            self._wake_requested = True
            self.sleep_paused = False

    def _handle_idle_state(self) -> None:
        """Waits for the hotkey or, unless told to stop listening, the wake word."""
        if self._wake_requested:
            self._wake_requested = False
            self._start_listening()
        elif self.sleep_paused:
            time.sleep(0.05)
        else:
            frame = self.audio_manager.get_frame(timeout=0.02)
            if frame and self.wakeword_engine.process_frame(frame):
                self._start_listening()

    def _start_listening(self) -> None:
        logger.info("Transitioning to LISTENING state.")
        self.state = self.STATE_LISTENING
        play_wake_beep(async_play=False)
        self._last_wake_reply = random.choice([r for r in self.WAKE_RESPONSES if r != self._last_wake_reply])
        self.speaker.speak(self._last_wake_reply)

    def _handle_listening_state(self) -> None:
        """Captures one utterance and acts on it."""
        transcript, timed_out = self.stt.recognize_stream(self.audio_manager, self.silence_timeout)
        self.state = self.STATE_IDLE
        if timed_out:
            self.speaker.speak("Nothing heard.")
        elif transcript:
            self._route_utterance(transcript)

    def _route_utterance(self, text: str) -> None:
        """Matches an utterance against the commands and runs the result."""
        result = self.router.route(text)
        logger.info(
            f"Utterance: raw='{text}', norm='{normalize_utterance(text)}', status='{result.status}', "
            f"score={result.confidence:.1f}, match='{result.matched_phrase}'"
        )

        if result.status == "meta":
            self._handle_meta_action(result.meta_action)
        elif result.status == "matched":
            self._execute_command(result.command)
        elif result.status == "clarification":
            self.pending_command = result.command
            self.state = self.STATE_AWAITING_CONFIRMATION
            self._say(f"Did you mean {result.command.name}?")
        else:
            self._say(f"Sorry, I didn't get that. I heard: {text}.")

    def _handle_meta_action(self, meta_action: str) -> None:
        """Handles the built-in commands."""
        if meta_action == "cancel":
            self._say("Cancelled.")
        elif meta_action == "repeat_that":
            self.speaker.speak(self.last_reply)
        elif meta_action == "stop_listening":
            self.sleep_paused = True  # before speaking, so the hotkey can already undo it
            self._say("Going to sleep. Press Control Alt Space to wake me.")
        elif meta_action == "what_can_you_do":
            names = [cmd.name for cmd in self.registry.all_commands()]
            more = f" and {len(names) - 10} more" if len(names) > 10 else ""
            self._say(f"I can open {', '.join(names[:10])}{more}.")

    def _execute_command(self, cmd: CommandEntry) -> None:
        """Announces and runs a matched command."""
        if cmd.needs_internet and not is_online():
            logger.warning(f"Command '{cmd.name}' requires internet, but device is offline.")
            self._say("No internet connection.")
            return

        self._say(cmd.reply)
        if cmd.type == "special":
            self.state = self.STATE_EXPLORER_NAV
            self.explorer_nav.enter()
        elif not execute_action(cmd, self._section("paths")):
            self._say(f"I couldn't open {cmd.name}.")

    def _handle_confirmation_state(self) -> None:
        """Waits for the answer to "Did you mean ...?"."""
        play_wake_beep(1200, 100)
        transcript, _ = self.stt.recognize_stream(self.audio_manager, silence_timeout_sec=4.0)
        command, self.pending_command = self.pending_command, None
        self.state = self.STATE_IDLE

        if not transcript:
            self._say("Confirmation cancelled.")
            return

        answer = normalize_utterance(transcript)
        logger.info(f"Confirmation response: raw='{transcript}', norm='{answer}'")
        if answer in self.YES_ANSWERS:
            self._execute_command(command)
        elif answer in self.NO_ANSWERS:
            self._say("Cancelled.")
        else:
            self._route_utterance(transcript)  # a new command instead of an answer

    def _handle_explorer_nav_state(self) -> None:
        """Handles voice navigation inside File Explorer."""
        if self.explorer_nav.is_inactive():
            logger.info("Explorer nav mode timed out due to inactivity.")
            self.speaker.speak("Exiting File Explorer.")
            self._leave_explorer_nav()
            return

        transcript, _ = self.stt.recognize_stream(self.audio_manager, silence_timeout_sec=3.0)
        if transcript and not self.explorer_nav.handle_utterance(transcript):
            self._leave_explorer_nav()

    def _leave_explorer_nav(self) -> None:
        self._use_command_grammar()
        self.state = self.STATE_IDLE


def _log_thread_exception(args) -> None:
    """Background threads (hotkey listener) otherwise fail without a log entry."""
    if args.exc_type is not SystemExit:
        logger.critical(
            f"Unhandled error in thread {args.thread.name if args.thread else '?'}",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )


def main():
    threading.excepthook = _log_thread_exception
    try:
        CedricAssistant().start()
    except Exception:
        # settings.yaml itself may be broken, in which case logging is not set up yet
        if not logging.getLogger().handlers:
            setup_logging({})
        logger.critical("Cedric crashed", exc_info=True)
        sys.exit(1)
