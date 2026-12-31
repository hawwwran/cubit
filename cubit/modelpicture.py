"""A picture for a model that brings none: the model as the viewer first shows it, drawn once and kept
with the project's previews. One model at a time: one of another kind is first made into a 3MF, and
that takes a while."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable, List, Optional, Set, Tuple

from gi.repository import GLib

from .importing import preview
from .paths import venv_python
from .projects import Project
from .viewer import draw_picture

Done = Callable[[Optional[Path]], None]
_waiting: List[Tuple[Project, Path, Done]] = []
_busy = False
_failed: Set[Tuple[str, int]] = set()  # models that gave no picture, with their time: not tried again as they are


def picture_for(project: Project, model: Path, done: Done) -> None:
    """done(the picture, or None when the model cannot be drawn), on the main thread and maybe much later."""
    _waiting.append((project, model, done))
    _next()


def _next() -> None:
    global _busy
    if _busy or not _waiting:
        return
    _busy = True
    project, model, done = _waiting.pop(0)

    def ended(picture: Optional[Path], tried: Optional[Tuple[str, int]] = None) -> None:
        global _busy
        _busy = False
        if tried and not picture:
            _failed.add(tried)
        done(picture)
        GLib.idle_add(lambda: _next() and False)  # not from here: a list of models that all have theirs would go ever deeper
    try:
        about = model.stat()
        folder = project.preview_folder(str(model.relative_to(project.path)))
    except (OSError, ValueError):
        ended(None)
        return
    key = str(model), about.st_mtime_ns
    kept = folder / f"{about.st_mtime_ns}-{about.st_size}.png"  # beside the 3MF that importing.preview makes

    def draw(shown: Optional[Path]) -> None:
        if shown:
            draw_picture(shown, kept, lambda ok: ended(kept if ok else None, key))
        else:
            ended(None, key)
    if kept.is_file():
        ended(kept)
    elif key in _failed:
        ended(None)
    elif model.suffix.lower() == ".3mf":
        shutil.rmtree(folder, ignore_errors=True)  # of the model as it was before
        folder.mkdir(parents=True, exist_ok=True)
        draw(model)
    elif venv_python().exists():
        preview(project, model, lambda shown, _trouble: draw(shown))
    else:
        ended(None)  # after the setup it is worth another try
