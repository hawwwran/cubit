"""Takes the user's own models into a project, and makes a model of another kind into a 3MF that can be shown. No GTK."""

from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional

from gi.repository import GLib

from . import mesh
from .host import host_cmd
from .i18n import _
from .paths import toolbox_dir, venv_python
from .projects import Project
from .session import run_lines

log = logging.getLogger(__name__)
Done = Callable[[Optional[Path], str], None]
_making: Dict[Path, List[Done]] = {}  # previews on their way, and who waits for each


def add_model(project: Project, source: Path, done: Done) -> None:
    """done(the model that can be shown, "") or done(None, what is wrong), on the main thread."""
    if source.suffix.lower() != ".3mf" and not venv_python().exists():
        done(None, _("Finish the setup of Cubit first; it is needed for this kind of model"))
        return

    def copy():
        try:
            kept = project.add_model(source)
        except OSError as error:
            GLib.idle_add(done, None, error.strerror or str(error))
            return
        if kept.suffix.lower() != ".3mf":
            GLib.idle_add(_convert, project, kept, done)
            return
        try:
            mesh.load(kept)
        except mesh.Unreadable as error:
            log.warning("model: %s", error)
            kept.unlink(missing_ok=True)
            GLib.idle_add(done, None, _("This model cannot be read"))
        else:
            GLib.idle_add(done, kept, "")
    threading.Thread(target=copy, daemon=True).start()


def preview(project: Project, source: Path, done: Done) -> None:
    """done(a 3MF of a model of another kind, to look at, "") or done(None, what is wrong), on the main thread.
    It is kept with the project, out of its results, and made again once the model is another."""
    try:
        about = source.stat()
        folder = project.preview_folder(str(source.relative_to(project.path)))
    except (OSError, ValueError):
        done(None, _("This model cannot be read"))
        return
    shown = folder / f"{about.st_mtime_ns}-{about.st_size}.3mf"
    if shown in _making:  # asked for twice, by the list for a picture and by a click: the second would delete what the first writes
        _making[shown].append(done)
    elif shown.is_file():
        done(shown, "")
    elif not venv_python().exists():
        done(None, _("Finish the setup of Cubit first; it is needed for this kind of model"))
    else:
        shutil.rmtree(folder, ignore_errors=True)  # of the model as it was before
        folder.mkdir(parents=True, exist_ok=True)
        _making[shown] = [done]

        def made(*found) -> None:
            for told in _making.pop(shown):
                told(*found)
        _to_3mf(project, source, shown, made)


def _convert(project: Project, kept: Path, done: Done) -> None:
    def made(shown: Optional[Path], trouble: str) -> None:
        if not shown:
            kept.unlink(missing_ok=True)
        done(shown, trouble)
    _to_3mf(project, kept, kept.with_name(kept.name + ".3mf"), made)


def _to_3mf(project: Project, source: Path, shown: Path, done: Done) -> None:
    said: List[str] = []

    def ended(ok: bool, stderr: str) -> None:
        if ok and shown.is_file():
            done(shown, "")
            return
        log.warning("model: %s", stderr)
        done(None, _("This model has too many details to be shown") if "::large" in said else _("This model cannot be read"))
    argv = ["sh", str(toolbox_dir() / "with-solidcraft.sh"), str(venv_python()), str(toolbox_dir() / "to-3mf.py"), str(source), str(shown)]
    run_lines(host_cmd(argv, cwd=str(project.path)), said.append, ended)
