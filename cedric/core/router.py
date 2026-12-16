"""Matches spoken text to commands: normalization, built-in commands and fuzzy matching."""

import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from rapidfuzz import fuzz, process

from cedric.core.registry import CommandEntry, CommandRegistry

SYNONYMS = re.compile(r"\b(launch|start|open up|pull up|bring up|run)\b")
FILLER_WORDS = re.compile(r"\b(please|can you|could you|would you|the|an?|for me|hey cedrick?|cedrick?)\b")


def normalize_utterance(text: str) -> str:
    """Lowercases, maps "launch", "start" etc. to "open", and strips filler words and punctuation."""
    t = SYNONYMS.sub("open", text.lower())
    t = re.sub(r"\bopen up\b", "open", t)  # "start up" became "open up"
    t = FILLER_WORDS.sub(" ", t)
    return " ".join(re.sub(r"[^\w\s]", " ", t).split())


@dataclass
class RoutingResult:
    status: str  # "matched", "clarification", "meta" or "no_match"
    command: Optional[CommandEntry] = None
    meta_action: Optional[str] = None
    confidence: float = 0.0
    matched_phrase: Optional[str] = None


class RuleRouter:
    """Fuzzy matcher using RapidFuzz."""

    META_COMMANDS = {
        "cancel": ["cancel", "never mind", "nevermind", "abort", "dismiss", "cancel that", "stop"],
        "repeat_that": ["repeat that", "what did you say", "repeat", "say that again", "say that"],
        "stop_listening": ["stop listening", "go to sleep", "sleep", "pause listening", "mute"],
        "quit": ["quit", "exit", "goodbye", "shut down", "quit cedric", "close cedric"],
        "what_can_you_do": ["what can you do", "help", "help me", "list commands", "show commands", "what are your commands"],
    }
    META_THRESHOLD = 85.0

    def __init__(self, registry: CommandRegistry, high_confidence: float = 85.0, low_confidence: float = 65.0):
        self.high_confidence = high_confidence
        self.low_confidence = low_confidence

        self._meta_targets: Dict[str, str] = {
            normalize_utterance(p): meta_id for meta_id, phrases in self.META_COMMANDS.items() for p in phrases
        }
        self._command_targets: Dict[str, CommandEntry] = {}
        for cmd in registry.all_commands():
            for name in (cmd.name, *cmd.aliases):
                self._command_targets[normalize_utterance(name)] = cmd

    def route(self, text: str) -> RoutingResult:
        normalized = normalize_utterance(text)
        if normalized in ("", "open"):  # nothing said, or no target named
            return RoutingResult("no_match")

        # fuzz.ratio compares whole phrases. token_set_ratio must not be used for the
        # built-in commands: any shared word scores 100, so "go" matched "go to sleep".
        meta = process.extractOne(
            normalized, self._meta_targets.keys(), scorer=fuzz.ratio, score_cutoff=self.META_THRESHOLD
        )
        if meta:
            phrase, score, _ = meta
            return RoutingResult("meta", meta_action=self._meta_targets[phrase], confidence=score, matched_phrase=phrase)

        # Compare names without "open", which would otherwise dominate the score of short ones
        # and turn "open dog" into "Did you mean OpenCode?". A name may itself start with
        # "open" ("open code"), so the whole phrase counts too, but only if it is a clear match.
        phrase, score = self._best_command(normalized.removeprefix("open "))
        if normalized.startswith("open "):
            whole_phrase, whole_score = self._best_command(normalized)
            if whole_score >= self.high_confidence and whole_score > score:
                phrase, score = whole_phrase, whole_score
        if score < self.low_confidence:
            return RoutingResult("no_match", confidence=score, matched_phrase=phrase)
        status = "matched" if score >= self.high_confidence else "clarification"
        return RoutingResult(status, command=self._command_targets[phrase], confidence=score, matched_phrase=phrase)

    def _best_command(self, text: str) -> Tuple[str, float]:
        return process.extractOne(text, self._command_targets.keys(), scorer=fuzz.ratio)[:2]
