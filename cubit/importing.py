"""Takes the user's own models into a project. No GTK."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable, List, Optional

from gi.repository import GLib

from . import mesh
from .host import host_cmd
from .i18n import _
from .paths import toolbox_dir, venv_python
from .projects import Project
from .session import run_lines

log = logging.getLogger(__name__)
Done = Callable[[Optional[Path], str], None]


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


def _convert(project: Project, kept: Path, done: Done) -> None:
    shown, said = kept.with_name(kept.name + ".3mf"), []  # type: Path, List[str]

    def ended(ok: bool, stderr: str) -> None:
        if ok and shown.is_file():
            done(shown, "")
            return
        log.warning("model: %s", stderr)
        kept.unlink(missing_ok=True)
        done(None, _("This model has too many details to be shown") if "::large" in said else _("This model cannot be read"))
    argv = ["sh", str(toolbox_dir() / "with-solidcraft.sh"), str(venv_python()), str(toolbox_dir() / "to-3mf.py"), str(kept), str(shown)]
    run_lines(host_cmd(argv, cwd=str(project.path)), said.append, ended)
