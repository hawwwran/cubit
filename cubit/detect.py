"""Looks for cubes in photos as they are added, one photo at a time, so the user learns
right away that a photo cannot be measured. Results are kept for the run of the app."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .host import host_cmd
from .paths import toolbox_dir, venv_python
from .session import run_lines

Done = Callable[[Optional[List[str]]], None]
_known: Dict[str, Optional[List[str]]] = {}
_queue: List[tuple] = []
_busy = False


def parse(output: str) -> Optional[List[str]]:
    try:
        return sorted(json.loads(output)[0]["kostky"])
    except (ValueError, LookupError, TypeError):
        return None


def cubes_in(path: Path, done: Done) -> None:
    key = str(path)
    if key in _known:
        done(_known[key])
        return
    _queue.append((key, done))
    _next()


def forget_unknown() -> None:
    """After setup: photos that could not be examined before are worth another look."""
    for key in [k for k, v in _known.items() if v is None]:
        del _known[key]


def _next() -> None:
    global _busy
    if _busy or not _queue:
        return
    key, done = _queue.pop(0)
    if key in _known or not venv_python().exists():
        done(_known.get(key))
        _next()
        return
    _busy = True
    lines: List[str] = []

    def ended(ok, _stderr):
        global _busy
        _busy = False
        _known[key] = parse("\n".join(lines)) if ok else None
        done(_known[key])
        _next()
    script = toolbox_dir() / "merici-kostka" / "scripts" / "kostka.py"
    run_lines(host_cmd([str(venv_python()), str(script), "detect", key]), lines.append, ended)
