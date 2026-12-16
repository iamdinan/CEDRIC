"""Command registry: loads commands.yaml."""

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import yaml

logger = logging.getLogger("cedric.registry")


@dataclass
class CommandEntry:
    """One command from commands.yaml. The fields mirror the YAML keys."""

    id: str
    name: str = ""
    description: str = ""  # not read yet; kept for the planned LLM prompt (docs/design.md)
    aliases: List[str] = field(default_factory=list)
    type: str = "exe"
    target: str = ""
    browser: Optional[str] = None
    fallback_exe: Optional[str] = None
    needs_internet: bool = False
    reply: str = ""

    def __post_init__(self):
        self.name = self.name or self.id
        self.aliases = [a.lower().strip() for a in self.aliases]
        self.reply = self.reply or f"Opening {self.name}."

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CommandEntry":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


class CommandRegistry:
    def __init__(self, config_path: str):
        with open(config_path, "r", encoding="utf-8") as f:
            entries = yaml.safe_load(f) or []
        self.commands = {e["id"]: CommandEntry.from_dict(e) for e in entries if e.get("id")}
        logger.info(f"Loaded {len(self.commands)} commands from {config_path}")

    def all_commands(self) -> List[CommandEntry]:
        return list(self.commands.values())

    def get_all_spoken_phrases(self) -> List[str]:
        """Returns all command names and aliases, for the speech recognition grammar."""
        return sorted({p for cmd in self.commands.values() for p in (cmd.name.lower(), *cmd.aliases)})
