"""The agents Cubit can work with, and which one it uses. No GTK.

Each is a module with the same interface:
    NAME
    argv(program, toolbox, python, model, session)  its command line, limits included
    Parser(cwd).feed(line)         its output as ("session", id), ("text_start",),
                                   ("text", piece), ("tool", activity, line), ("activity", key), ("error", text)
    lost_session(message)          whether it no longer knows the conversation
    environment(config_dir)        variables that choose its profile
    run_environment(project)       variables for a run in a project
Its settings are "<id>_path", "<id>_config" and "<id>_model".
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

from . import claude, codex
from .toolbox import Status

AGENTS = {"claude": claude, "codex": codex}


def current(settings: Dict, status: Optional[Status]) -> str:
    """The one the user chose; before they choose, the one setup.sh found, Claude Code first."""
    if settings["agent"] in AGENTS:
        return settings["agent"]
    return status.agent if status and status.agent in AGENTS else "claude"


def program(settings: Dict, status: Optional[Status]) -> Tuple[str, str]:
    """(id, path of the program). The bare name when Setup has not found it yet."""
    chosen = current(settings, status)
    found = status.path if status and status.agent == chosen else ""
    return chosen, settings[f"{chosen}_path"] or found or chosen


def environment(settings: Dict) -> Dict[str, str]:
    """The profiles of all agents, for the scripts that look for them."""
    out: Dict[str, str] = {}
    for name, module in AGENTS.items():
        out.update(module.environment(settings[f"{name}_config"]))
    return out
