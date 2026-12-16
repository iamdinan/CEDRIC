"""File Explorer voice navigation mode."""

import logging
import os
import re
import time
from typing import AbstractSet, Any, Dict, List, Optional, Set, Tuple

import yaml
from rapidfuzz import fuzz

from cedric.core import explorer_window
from cedric.core.priority import normal_priority

logger = logging.getLogger("cedric.modes.explorer")


def normalize_fs_name(name: str) -> str:
    """Makes a file or folder name match speech: "MyReport_2026.pdf" -> "my report 2026"."""
    name = os.path.splitext(name)[0]
    # Split camelCase
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    name = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", name)
    # Split letters and digits (leave single letter prefixes like v2 intact)
    name = re.sub(r"([a-zA-Z]{2,})([0-9])", r"\1 \2", name)
    name = re.sub(r"([0-9])([a-zA-Z]{2,})", r"\1 \2", name)
    # Separators and punctuation become spaces
    return " ".join(re.sub(r"[\W_]", " ", name).lower().split())


# Opening one of these runs code or changes the system, so always ask first.
RUNNABLE_EXTENSIONS = frozenset({
    ".exe", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse",
    ".wsf", ".wsh", ".hta", ".scr", ".pif", ".cpl", ".msc", ".msi", ".msp", ".msix",
    ".msixbundle", ".appx", ".appxbundle", ".appinstaller", ".application",
    ".appref-ms", ".reg", ".inf", ".lnk", ".url", ".scf", ".jar", ".py", ".pyw",
    ".pyz", ".sh", ".chm", ".xll", ".gadget",
})

# Words too common to identify a file on their own.
WEAK_WORDS = frozenset({"a", "an", "the", "of", "and", "or", "to", "in", "on", "my", "open", "go"})


def strip_words(text: str, words: AbstractSet[str]) -> str:
    """Removes the given words, unless nothing else would be left."""
    return " ".join(w for w in text.split() if w not in words) or text


def is_same_folder(a: str, b: str) -> bool:
    if os.path.normcase(a) == os.path.normcase(b):
        return True
    try:
        return os.path.samefile(a, b)  # the same folder under two names
    except OSError:
        return False


def is_runnable(path: str) -> bool:
    """True if opening the file would execute something rather than show a document."""
    # Windows ignores trailing dots and spaces in file names.
    ext = os.path.splitext(path.rstrip(". "))[1].lower()
    pathext = os.environ.get("PATHEXT", "").lower().split(";")
    return bool(ext) and (ext in RUNNABLE_EXTENSIONS or ext in pathext)


def is_confident_match(query: str, normalized_name: str) -> bool:
    """True if the spoken words clearly identify this name (whole words, not fragments)."""
    norm_query = normalize_fs_name(query)
    words = set(norm_query.split()) - WEAK_WORDS
    if not words:
        return norm_query != "" and norm_query == normalized_name
    return words <= set(normalized_name.split()) or fuzz.ratio(norm_query, normalized_name) >= 85


class ExplorerNavMode:
    """Handles voice commands while File Explorer navigation is active."""

    # Phrases that leave the mode. The keywords also do so inside a longer utterance,
    # unless it names something in the folder ("open done list").
    EXIT_PHRASES = {"stop", "close", "cancel", "close explorer", "never mind", "nevermind"}
    EXIT_KEYWORDS = {"exit", "done", "quit", "cedric"}

    # Ignored in commands, shortcuts and choices: "the downloads folder", "number two please"
    POLITE_WORDS = frozenset({"please", "now", "okay", "ok"})
    SHORTCUT_FILLERS = POLITE_WORDS | {"the", "my", "folder"}
    CHOICE_FILLERS = POLITE_WORDS | {"the", "number", "option", "open"}

    READ_PHRASES = {"read this folder", "read folder", "read the folder"}
    MORE_PHRASES = {"show more", "read more", "more", "next"}

    # Answers to "Open <file>?"
    YES_PHRASES = {"yes", "yeah", "yep", "sure", "correct", "do it", "open it", "yes please"}
    NO_PHRASES = {"no", "nope", "none", "wrong", "cancel", "never mind", "nevermind", "stop"}

    # Other folder shortcuts live in explorer_aliases.yaml
    DRIVES = {"c drive": "C:\\", "d drive": "D:\\"}

    # Added to the grammar on top of VoskSTT.CONTROL_WORDS
    CONTROL_PHRASES = {"go back", "go up", "read this folder", "show more", "none", *DRIVES}

    NUMBERS = ("one", "two", "three", "four", "five")
    READ_BATCH = 10

    # How often to look for changes, and how long Explorer may take to show a folder
    CHECK_INTERVAL_SEC = 1.0
    NAVIGATION_SEC = 3.0

    def __init__(
        self,
        speaker,
        stt_engine,
        start_folder: str = "~",
        show_hidden: bool = False,
        max_entries: int = 500,
        alias_file: Optional[str] = None,
        inactivity_timeout_sec: float = 15.0,
    ):
        self.speaker = speaker
        self.stt_engine = stt_engine
        self.show_hidden = show_hidden
        self.max_entries = max_entries
        self.inactivity_timeout_sec = inactivity_timeout_sec

        self.current_path = os.path.abspath(os.path.expanduser(start_folder))
        self.aliases = self._load_aliases(alias_file)
        self.history: List[str] = []
        self.current_entries: List[Dict[str, Any]] = []
        self.ambiguous_options: List[Dict[str, Any]] = []
        self.pending_file: Optional[str] = None  # waiting for a yes/no before opening
        self.read_index = 0
        self.last_interaction_time = time.monotonic()

        self._known_names: Set[str] = set()  # everything in the folder, also beyond max_entries
        self._navigated_at: Optional[float] = None  # when Cedric last changed the window's folder
        self._last_check = 0.0
        self._update_pending = False

    @staticmethod
    def _load_aliases(alias_file: Optional[str]) -> Dict[str, str]:
        if not alias_file or not os.path.isfile(alias_file):
            return {}
        try:
            with open(alias_file, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            logger.info(f"Loaded {len(data)} explorer aliases from {alias_file}")
            return {k.lower().strip(): os.path.expanduser(v) for k, v in data.items()}
        except Exception as e:
            logger.error(f"Failed to load explorer aliases: {e}")
            return {}

    def _show_in_explorer(self) -> None:
        explorer_window.show_folder(self.current_path)
        self._navigated_at = time.monotonic()

    def _window_folder(self) -> Optional[str]:
        """Returns the folder the user opened in Explorer, or None if it is still the current one."""
        folder = explorer_window.get_open_folder()
        if folder is None:
            return None
        if is_same_folder(folder, self.current_path):
            self._navigated_at = None  # the window has arrived where Cedric sent it
            return None
        if self._navigated_at is not None and time.monotonic() - self._navigated_at < self.NAVIGATION_SEC:
            return None  # still showing the folder before
        return folder

    def _contents_changed(self) -> bool:
        """True if files were added, removed or renamed since the folder was read."""
        try:
            # Do not compare the folder's timestamp instead: a file created right after
            # reading the folder can leave it unchanged
            names = {n for n in os.listdir(self.current_path) if self.show_hidden or not n.startswith(".")}
        except OSError:
            return False
        return names != self._known_names

    def has_changed(self) -> bool:
        """True if the user opened another folder in Explorer or the contents of this one changed.
        Meant to be called all the time while waiting for speech; it only looks once a second."""
        now = time.monotonic()
        if self._update_pending or now - self._last_check < self.CHECK_INTERVAL_SEC:
            return self._update_pending
        self._last_check = now
        self._update_pending = self._window_folder() is not None or self._contents_changed()
        return self._update_pending

    def update(self) -> None:
        """Catches up with the Explorer window and the folder contents, without saying anything."""
        self._update_pending = False
        folder = self._window_folder()
        if folder:
            logger.info(f"Following the Explorer window to: {folder}")
            self.history.append(self.current_path)
            self.current_path = folder
            self.ambiguous_options = []
            self.pending_file = None
            self.refresh_directory_contents()
            self.last_interaction_time = time.monotonic()  # using the mouse is activity too
        elif self._contents_changed():
            logger.info("The folder contents changed. Reading them again.")
            read_index = self.read_index
            self.refresh_directory_contents()
            self.read_index = read_index

    def refresh_directory_contents(self) -> None:
        """Lists current_path and rebuilds the speech grammar from its entry names."""
        self.current_entries = []
        self.read_index = 0
        self._known_names = set()

        try:
            with os.scandir(self.current_path) as it:
                entries = [e for e in it if self.show_hidden or not e.name.startswith(".")]
        except PermissionError:
            logger.warning(f"Permission denied accessing directory: {self.current_path}")
            self.speaker.speak("I can't open that.")
            return
        except OSError as e:
            logger.error(f"Error scanning directory {self.current_path}: {e}")
            return

        self._known_names = {e.name for e in entries}
        for entry in entries[:self.max_entries]:
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                is_dir = False
            self.current_entries.append({
                "name": entry.name,
                "path": entry.path,
                "is_dir": is_dir,
                "normalized": normalize_fs_name(entry.name),
            })

        if len(entries) > self.max_entries:
            logger.info(f"Directory has {len(entries)} entries (> {self.max_entries}). Using open vocabulary.")
            self.stt_engine.set_grammar([], isolated=True)
            return

        phrases = {*self.CONTROL_PHRASES, *self.aliases}
        for name in filter(None, (e["normalized"] for e in self.current_entries)):
            phrases.update((name, f"open {name}", f"go to {name}"))
        self.stt_engine.set_grammar(list(phrases), isolated=True)
        logger.info(f"Explorer grammar updated with {len(phrases)} phrases.")

    def enter(self) -> None:
        """Enters Explorer navigation mode, in the folder that is open in Explorer if there is one."""
        self.history.clear()
        self.ambiguous_options = []
        self.pending_file = None
        self._update_pending = False
        self._navigated_at = None
        open_folder = explorer_window.get_open_folder()
        if open_folder:
            self.current_path = open_folder
        else:
            self._show_in_explorer()
        logger.info(f"Entered Explorer Nav mode at: {self.current_path}")
        self.refresh_directory_contents()
        self.speaker.speak(f"File Explorer ready in {os.path.basename(self.current_path) or 'root'}.")
        self.last_interaction_time = time.monotonic()

    def is_inactive(self) -> bool:
        return time.monotonic() - self.last_interaction_time > self.inactivity_timeout_sec

    def handle_utterance(self, raw_text: str) -> bool:
        """Processes a voice command. Returns False when the user asked to leave the mode."""
        text = raw_text.lower().strip()
        logger.info(f"Explorer Nav handling voice utterance: '{text}'")
        stay = self._handle(text)
        # Set afterwards: time Cedric spent talking must not count as user inactivity
        self.last_interaction_time = time.monotonic()
        return stay

    def _handle(self, text: str) -> bool:
        text = strip_words(text, self.POLITE_WORDS)

        # Answer to "Open <file>?": anything but a clear yes leaves it closed
        pending, self.pending_file = self.pending_file, None
        if pending and text in self.YES_PHRASES:
            self._open_file(pending)
            return True
        if pending and text in self.NO_PHRASES:
            self.speaker.speak("Cancelled.")
            return True

        # Choice between several matches. Anything else is treated as a new command.
        options, self.ambiguous_options = self.ambiguous_options, []
        if options:
            if text in self.NO_PHRASES or text == "neither":
                self.speaker.speak("Cancelled.")
                return True
            choice = strip_words(text, self.CHOICE_FILLERS)
            for number, option in zip(self.NUMBERS, options):
                if choice == number:
                    self._activate_entry(option)
                    return True

        target = re.sub(r"^(go to|open)\s+", "", text)
        if self._wants_to_leave(text, target):
            logger.info("Leaving Explorer Nav mode (user requested)")
            self.speaker.speak("Done.")
            return False

        if text in ("go back", "back"):
            if self.history:
                self._navigate_to(self.history.pop(), add_to_history=False)
            else:
                self.speaker.speak("No previous folder.")
            return True

        if text in ("go up", "up", "parent", "parent folder"):
            parent = os.path.dirname(self.current_path)
            if parent != self.current_path:
                self._navigate_to(parent)
            else:
                self.speaker.speak("Already at top level.")
            return True

        if text in self.READ_PHRASES:
            self.read_index = 0
            self._read_next_entries()
            return True
        if text in self.MORE_PHRASES:
            self._read_next_entries()
            return True

        if not self._open_shortcut(target):
            self._open_by_name(target)
        return True

    def _wants_to_leave(self, text: str, target: str) -> bool:
        if text in self.EXIT_PHRASES or text in self.EXIT_KEYWORDS:
            return True
        if self.EXIT_KEYWORDS.isdisjoint(text.split()):
            return False
        names = [e["normalized"] for e in self.current_entries]
        return not any(is_confident_match(target, name) for name in (*names, *self.aliases))

    def _open_shortcut(self, target: str) -> bool:
        """Jumps to a drive or an entry of explorer_aliases.yaml. Returns False if none is named."""
        if target in self.DRIVES and os.path.isdir(self.DRIVES[target]):
            self._navigate_to(self.DRIVES[target])
            return True

        short_target = strip_words(target, self.SHORTCUT_FILLERS)
        for alias, path in self.aliases.items():
            if strip_words(alias, self.SHORTCUT_FILLERS) == short_target and os.path.exists(path):
                if os.path.isdir(path):
                    self._navigate_to(path)
                else:
                    self._request_open_file(path, confident=True)
                return True
        return False

    def _open_by_name(self, query: str) -> None:
        """Opens the entry matching the query, or asks which one if several are close."""
        matches = self._find_matching_entries(query)
        if not matches:
            self.speaker.speak("No match found.")
            return

        top_entry, top_score = matches[0]
        if len(matches) == 1 or (top_score >= 80 and top_score - matches[1][1] >= 15):
            self._activate_entry(top_entry, is_confident_match(query, top_entry["normalized"]))
            return

        self.ambiguous_options = [entry for entry, _ in matches[:len(self.NUMBERS)]]
        count = self.NUMBERS[len(self.ambiguous_options) - 1].capitalize()
        listing = ". ".join(
            f"{number.capitalize()}, {entry['normalized']}"
            for number, entry in zip(self.NUMBERS, self.ambiguous_options)
        )
        self.speaker.speak(f"{count} matches. {listing}.")

    def _find_matching_entries(self, query: str) -> List[Tuple[Dict[str, Any], float]]:
        """Returns entries scoring at least 65 with RapidFuzz, best first."""
        query = normalize_fs_name(query)
        if not query:
            return []
        scored = [(entry, fuzz.WRatio(query, entry["normalized"])) for entry in self.current_entries]
        return sorted((m for m in scored if m[1] >= 65), key=lambda m: m[1], reverse=True)

    def _activate_entry(self, entry: Dict[str, Any], confident: bool = True) -> None:
        """Opens folder or file based on entry type. Unsure or runnable files are confirmed first."""
        if entry["is_dir"]:
            self._navigate_to(entry["path"])
        else:
            self._request_open_file(entry["path"], confident)

    def _request_open_file(self, file_path: str, confident: bool) -> None:
        """Opens a clearly named document; otherwise asks for a yes/no first."""
        if confident and not is_runnable(file_path):
            self._open_file(file_path)
            return

        self.pending_file = file_path
        name = normalize_fs_name(os.path.basename(file_path))
        if is_runnable(file_path):
            self.speaker.speak(f"{name} is a program or script. Run it? Say yes or no.")
        else:
            self.speaker.speak(f"Open {name}? Say yes or no.")

    def _navigate_to(self, new_path: str, add_to_history: bool = True) -> None:
        new_path = os.path.abspath(new_path)
        if not os.path.isdir(new_path):
            self.speaker.speak("I can't open that.")
            return

        if add_to_history and self.current_path != new_path:
            self.history.append(self.current_path)

        self.current_path = new_path
        self._show_in_explorer()
        self.refresh_directory_contents()
        self.speaker.speak(f"Opened {os.path.basename(new_path) or new_path}.")

    def _open_file(self, file_path: str) -> None:
        """Opens a file with its default Windows application."""
        if not os.path.isfile(file_path):
            self.speaker.speak("I couldn't find that file.")
            return

        try:
            self.speaker.speak(f"Opening {normalize_fs_name(os.path.basename(file_path))}.")
            with normal_priority():
                os.startfile(file_path)
        except Exception as e:
            logger.error(f"Failed to open file {file_path}: {e}")
            self.speaker.speak("I can't open that.")

    def _read_next_entries(self) -> None:
        """Reads the next batch of entries from the current directory."""
        if not self.current_entries:
            self.speaker.speak("Folder is empty.")
            return

        chunk = self.current_entries[self.read_index : self.read_index + self.READ_BATCH]
        if not chunk:
            self.speaker.speak("No more entries.")
            return

        self.read_index += len(chunk)
        self.speaker.speak(", ".join(e["normalized"] for e in chunk) + ".")
