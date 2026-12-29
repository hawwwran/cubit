"""Where things live. Everything the app keeps is under one data folder:

    $XDG_DATA_HOME/cubit/
      projects/<folder>/   one folder per project (see projects.py)
      toolbox/             the measuring skill and scripts, copied out of the app
      venv/                Python packages the scripts need

In the Flatpak that is ~/.var/app/com.hawwwran.cubit/data/cubit. The host sees the same
path, which is what lets Claude Code work in a project folder.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_ID = "com.hawwwran.cubit"


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "cubit"


def config_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "cubit" / "settings.json"


def projects_dir() -> Path:
    return data_dir() / "projects"


def toolbox_dir() -> Path:
    return data_dir() / "toolbox"


def venv_python() -> Path:
    return data_dir() / "venv" / "bin" / "python"


def shipped(name: str) -> Path:
    """A folder the app ships: next to the package in a checkout, in share/cubit when installed."""
    root = Path(__file__).resolve().parent.parent
    for base in (root, root / "data", Path(sys.prefix) / "share" / "cubit", Path("/app/share/cubit"),
                 *(Path(d) / "cubit" for d in os.environ.get("XDG_DATA_DIRS", "").split(":") if d)):
        if (base / name).is_dir():
            return base / name
    raise FileNotFoundError(f"Cubit is not installed completely: {name} is missing")
