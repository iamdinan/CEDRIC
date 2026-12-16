"""Configuration files, and the local files next to them.

settings.yaml can be accompanied by settings.local.yaml, whose values win. Git ignores the
local files, so they are the place for everything that belongs to one machine or user.
"""

from pathlib import Path
from typing import Any, Dict

import yaml


def local_file(path: Path) -> Path:
    return path.with_suffix(".local.yaml")


def _read(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_config(path: Path) -> Dict[str, Any]:
    """Reads a file together with its local one. Sections are merged, not replaced."""
    config = _read(path)
    for key, value in _read(local_file(path)).items():
        if isinstance(value, dict) and isinstance(config.get(key), dict):
            config[key] = {**config[key], **value}
        else:
            config[key] = value
    return config


def save_local(path: Path, section: str, values: Dict[str, Any]) -> None:
    """Adds values to a section of the local file. Keeps its other values, but not its comments."""
    target = local_file(path)
    config = _read(target)
    config[section] = {**(config.get(section) or {}), **values}
    with open(target, "w", encoding="utf-8") as f:
        yaml.safe_dump(config, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
