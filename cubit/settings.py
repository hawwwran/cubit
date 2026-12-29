"""App settings, a small dict in settings.json. No GTK. A missing or broken file gives
the defaults; a failed write is ignored, as a lost setting beats a crash."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from .paths import config_file

CUBES = ("K1", "K2", "K3", "K4")

DEFAULTS: Dict[str, Any] = {
    "last_project": "",
    "width": 1080,
    "height": 760,
    "model": "",          # "" leaves the choice to Claude Code
    "claude_path": "",    # "" finds it
    "claude_config": "",  # CLAUDE_CONFIG_DIR, "" for the default profile
    # Measured with a caliper: {"K1": {"edge": 99.9, "marker": 74.9}}
    "cubes": {},
}


def load(path: Optional[Path] = None) -> Dict[str, Any]:
    merged = json.loads(json.dumps(DEFAULTS))
    try:
        stored = json.loads((path or config_file()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return merged
    if isinstance(stored, dict):
        merged.update(stored)
    if not isinstance(merged["cubes"], dict):
        merged["cubes"] = {}
    return merged


def save(settings: Dict[str, Any], path: Optional[Path] = None) -> None:
    target = path or config_file()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        part.write_text(json.dumps(settings, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(part, target)
    except OSError:
        pass
