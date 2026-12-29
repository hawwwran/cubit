"""The skill and scripts the agent works with. No GTK.

The app's own files are not visible to the host from a Flatpak, so they are copied to the
data folder, again whenever they change with an update. setup.sh, one of them, checks the
machine and installs the Python packages; skill.sh looks after the copy of the skill that
the agent uses outside Cubit. Their output is parsed here."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .paths import data_dir, shipped, toolbox_dir


def _digest(folder: Path) -> str:
    total = hashlib.sha256()
    for item in sorted(folder.rglob("*")):
        if item.is_file() and "__pycache__" not in item.parts:
            total.update(str(item.relative_to(folder)).encode() + b"\0" + item.read_bytes())
    return total.hexdigest()


def sync(cubes: Dict, source: Optional[Path] = None, target: Optional[Path] = None) -> Path:
    """Copies the toolbox out when it differs, writes the measured cube sizes into it."""
    source, target = source or shipped("toolbox"), target or toolbox_dir()
    stamp, digest = target / ".digest", _digest(source)
    if not stamp.is_file() or stamp.read_text() != digest:
        fresh = target.with_name(target.name + ".new")
        shutil.rmtree(fresh, ignore_errors=True)
        shutil.copytree(source, fresh, ignore=shutil.ignore_patterns("__pycache__", "sizes.json"))
        (fresh / ".digest").write_text(digest)
        shutil.rmtree(target, ignore_errors=True)
        fresh.rename(target)
    sizes = target / "measuring-cube" / "scripts" / "sizes.json"
    if cubes:
        sizes.write_text(json.dumps(cubes))
    else:
        sizes.unlink(missing_ok=True)
    return target


@dataclass
class Status:
    """What setup.sh said: a line per check, which agent it looked at and where that is."""
    agent: str = ""
    path: str = ""
    checks: Dict[str, bool] = field(default_factory=dict)
    details: Dict[str, str] = field(default_factory=dict)
    log: List[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    def feed(self, line: str) -> Optional[str]:
        """Takes a line of output; returns the text of a "::step" line."""
        word, _, rest = line.rstrip("\n").partition(" ")
        if word in ("::ok", "::fail"):
            name, _, detail = rest.partition(" ")
            self.checks[name] = word == "::ok"
            self.details[name] = detail
            if name == "agent" and word == "::ok":
                self.path = detail
        elif word == "::agent":
            self.agent = rest
        elif word == "::step":
            return rest
        else:
            self.log.append(line.rstrip("\n"))
        return None


@dataclass
class SkillStatus:
    """What skill.sh said about the agent's own copy of the skill."""
    state: str = ""       # current, outdated, missing; "" when the check itself failed
    account: bool = False  # the Claude account brings a different copy

    def feed(self, line: str) -> None:
        word, _, rest = line.strip().partition(" ")
        if word == "::skill":
            self.state = rest
        elif word == "::account":
            self.account = True


def skill_argv(action: str, agent: str) -> List[str]:
    return ["sh", str(toolbox_dir() / "skill.sh"), action, agent]


def setup_argv(action: str, settings: Dict) -> List[str]:
    return ["sh", str(toolbox_dir() / "setup.sh"), action, str(data_dir()), settings["agent"], settings["claude_path"], settings["codex_path"]]
