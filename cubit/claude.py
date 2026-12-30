"""Claude Code as the app uses it: its command line, its limits, its output. No GTK.

What it may do was decided by the user: work without asking for permission, but only inside
the project's folder. So its shell commands run in Claude Code's own sandbox (bubblewrap),
which lets them write to the project folder only and gives them no network; its file
tools edit files there and nowhere else; anything beyond that is refused, not asked
about.

On some computers the system does not let that sandbox start. toolbox/run-claude.sh finds out at
every start and then has each command go through toolbox/confine.py, which holds it to the
same limits. If neither works, Claude Code does not start.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, List

from .agent import activity, describe, instructions

NAME = "Claude Code"
MODELS = (("", "Default"), ("fable", "Fable"), ("opus", "Opus"), ("sonnet", "Sonnet"), ("haiku", "Haiku"))

OWN_SANDBOX = {
    "sandbox": {
        "enabled": True,
        "autoAllowBashIfSandboxed": True,
        "allowUnsandboxedCommands": False,
        "failIfUnavailable": True,
        "network": {"allowedDomains": [], "strictAllowlist": True},
    },
}

CONFINED = {"sandbox": {"enabled": False}}  # only for run-claude.sh, together with confine.py

TOOLS = "Bash,Read,Write,Edit,Glob,Grep"


def argv(claude: str, toolbox: Path, python: Path, model: str = "", session: str = "") -> List[str]:
    """The command line. The prompt goes in on stdin, so text starting with "-" is no flag.

    No settings sources and no MCP servers: the user's own rules could allow more than
    this app promises, and their hooks and servers run outside the sandbox."""
    out = ["sh", str(toolbox / "run-claude.sh"), str(python), json.dumps(OWN_SANDBOX), json.dumps(CONFINED), claude,
           "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
           "--setting-sources", "", "--strict-mcp-config",
           "--permission-mode", "acceptEdits", "--permission-prompts", "none",
           "--tools", TOOLS,
           "--append-system-prompt", instructions(toolbox, python, "Read")]
    if model:
        out += ["--model", model]
    if session:
        out += ["--resume", session]
    return out


class Parser:
    """Claude Code's stream-json, reduced to the events agents.py lists."""

    def __init__(self, cwd: str = ""):
        self.cwd = cwd
        self._streamed: set = set()
        self._message = ""

    def feed(self, line: str) -> List[tuple]:
        try:
            event = json.loads(line)
        except ValueError:
            return []
        if not isinstance(event, dict) or event.get("parent_tool_use_id"):
            return []
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init" and event.get("session_id"):
            return [("session", event["session_id"])]
        if kind == "stream_event":
            inner = event.get("event") or {}
            if inner.get("type") == "message_start":
                self._message = (inner.get("message") or {}).get("id", "")
            if inner.get("type") == "content_block_start" and (inner.get("content_block") or {}).get("type") == "text":
                return [("text_start",)]
            delta = inner.get("delta") or {}
            if inner.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                self._streamed.add(self._message)
                return [("text", delta.get("text", ""))]
            return []
        if kind == "assistant":
            message = event.get("message") or {}
            if message.get("model") == "<synthetic>":
                return []  # an error in the shape of an answer; "result" repeats it
            out: List[tuple] = []
            for block in message.get("content") or []:
                if block.get("type") == "text" and message.get("id") not in self._streamed:
                    out += [("text_start",), ("text", block.get("text", ""))]
                elif block.get("type") == "tool_use":
                    args = block.get("input") or {}
                    out.append(("tool", activity(block.get("name", ""), args), describe(block.get("name", ""), args, self.cwd)))
            return out
        if kind == "result":
            out = []
            if event.get("is_error"):
                errors = event.get("errors")
                out.append(("error", str(event.get("result") or (errors and "\n".join(map(str, errors))) or "Claude reported an error")))
            return out + [("done", (event.get("duration_ms") or 0) / 1000)]
        return []


def lost_session(message: str) -> bool:
    return "No conversation found" in message


def environment(config_dir: str) -> Dict[str, str]:
    return {"CLAUDE_CONFIG_DIR": os.path.expanduser(config_dir)} if config_dir else {}


def run_environment(_project: Path) -> Dict[str, str]:
    return {}
