"""Codex as the app uses it, under the same limits as Claude Code (claude.py). No GTK.

Codex runs commands and applies patches in a sandbox of its own: writing only in the project's
folder, no network, and nothing is asked, so what the sandbox refuses stays refused. setup.sh
tries that sandbox out before Codex is given any work.
"""

from __future__ import annotations

import json
import os
import shlex
from pathlib import Path
from typing import Dict, List

from .agent import activity, describe, instructions

NAME = "Codex"

LIMITS = {
    "sandbox_mode": "workspace-write",
    "approval_policy": "never",
    "sandbox_workspace_write.network_access": False,
    "sandbox_workspace_write.writable_roots": [],
    "sandbox_workspace_write.exclude_slash_tmp": True,  # else /tmp is writable as well
    "sandbox_workspace_write.exclude_tmpdir_env_var": True,
    "web_search": "disabled",
    # The user's own setup stays out: --ignore-user-config covers config.toml with its MCP
    # servers, but neither skills nor AGENTS.md.
    "skills.include_instructions": False,
    "project_doc_max_bytes": 0,
    "agents.enabled": False,  # sub-agents; features.multi_agent alone leaves them on
    **{f"features.{name}": False for name in (
        "apps", "plugins", "hooks", "memories", "goals", "browser_use", "computer_use", "image_generation",
        "multi_agent", "tool_suggest", "skill_mcp_dependency_install")},
}


def argv(codex: str, toolbox: Path, python: Path, model: str = "", session: str = "") -> List[str]:
    """The command line. The prompt goes in on stdin."""
    out = ["sh", str(toolbox / "run-agent.sh"), codex, "exec", "--json", "--color", "never",
           "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check"]
    # The values are TOML, which JSON's strings, booleans and lists are too, once not escaped to surrogates.
    for key, value in {**LIMITS, "developer_instructions": instructions(toolbox, python, "view_image")}.items():
        out += ["-c", f"{key}={json.dumps(value, ensure_ascii=False)}"]
    if model:
        out += ["--model", model]
    return out + (["resume", session, "-"] if session else ["-"])


class Parser:
    """The events of `codex exec --json`, reduced to the events agents.py lists. Text comes in
    whole messages. An "error" event may be a retry that works out; "turn.failed" is the end."""

    def __init__(self, cwd: str = ""):
        self.cwd = cwd

    def feed(self, line: str) -> List[tuple]:
        try:
            event = json.loads(line)
        except ValueError:
            return []
        if not isinstance(event, dict):
            return []
        kind, item = event.get("type"), event.get("item") or {}
        if kind == "thread.started" and event.get("thread_id"):
            return [("session", event["thread_id"])]
        if kind == "turn.failed":
            return [("error", str((event.get("error") or {}).get("message") or "Codex reported an error"))]
        if kind == "item.completed" and item.get("type") == "agent_message":
            return [("text_start",), ("text", item.get("text", "")), ("activity", "Thinking")]
        if kind == "item.started" and item.get("type") == "command_execution":
            return [self._tool("Bash", {"command": _unwrapped(item.get("command", ""))})]
        if kind == "item.completed" and item.get("type") == "file_change":
            return [self._tool("Edit", {"file_path": change.get("path", "")}) for change in item.get("changes") or []]
        return []

    def _tool(self, name: str, args: Dict) -> tuple:
        return "tool", activity(name, args), describe(name, args, self.cwd)


def _unwrapped(command: str) -> str:
    """The command itself, out of the /bin/bash -lc '...' it is reported in."""
    try:
        parts = shlex.split(command)
    except ValueError:
        return command
    return parts[2] if len(parts) == 3 and parts[1] in ("-lc", "-c") else command


def lost_session(message: str) -> bool:
    return "no rollout found" in message


def environment(config_dir: str) -> Dict[str, str]:
    return {"CODEX_HOME": os.path.expanduser(config_dir)} if config_dir else {}


def run_environment(project: Path) -> Dict[str, str]:
    """With /tmp closed, programs need another place for temporary files."""
    folder = project / "work" / ".tmp"
    folder.mkdir(parents=True, exist_ok=True)
    return {"TMPDIR": str(folder)}
