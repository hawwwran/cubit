"""Claude Code as the app uses it: its command line, its instructions, its output.
No GTK.

What it may do was decided by the user: work without asking, but only inside the
project's folder. So its shell commands run in Claude Code's own sandbox (bubblewrap),
which lets them write to the project folder only and gives them no network; its file
tools edit files there and nowhere else; anything beyond that is refused, not asked
about. If the sandbox cannot start, Claude Code does not start either.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Sequence

MODELS = (("", "Default"), ("fable", "Fable"), ("opus", "Opus"), ("sonnet", "Sonnet"), ("haiku", "Haiku"))

SETTINGS = {
    "sandbox": {
        "enabled": True,
        "autoAllowBashIfSandboxed": True,
        "allowUnsandboxedCommands": False,
        "failIfUnavailable": True,
        "network": {"allowedDomains": [], "strictAllowlist": True},
    },
}

TOOLS = "Bash,Read,Write,Edit,Glob,Grep"


def instructions(toolbox: Path, python: Path) -> str:
    skill = toolbox / "merici-kostka"
    return f"""\
You are the measuring assistant inside Cubit, a desktop app. The user photographs objects or rooms with printed 100 mm measuring cubes in view, drops the photos into a chat and says what they need: a 3D model, dimensions, a floor plan. You do all of the work yourself and hand over finished files.

# Before anything else
Read {skill}/SKILL.md and {skill}/references/geometrie.md (both in Czech). They explain the cubes and the measuring script, {skill}/scripts/kostka.py. Follow them. Where they say to install packages or to ask for a connection, ignore it: everything is installed.

# Your folder
The current directory is the project:
- photos/ holds the originals. Never change them.
- work/ is yours: crops, project JSON for `solve`, scripts, notes. Keep work/measurements.md up to date with the points and dimensions found, so later turns can build on it.
- results/ is what the user receives. The app shows every file you put there in the chat: pictures inline, others as cards with a save button. Put only finished files there, with clear names in the user's language, and no drafts.

You can write only inside this folder and there is no network. Do not try to install anything or to get around that.

# Tools
- Python with everything needed (numpy, scipy, OpenCV, Pillow, trimesh, ezdxf, matplotlib, solidcraft): {python}
- Measuring: {python} {skill}/scripts/kostka.py detect|zoom|plane|height|solve
- Pictures of results: {python} {toolbox}/render.py MODEL.stl|.3mf|.obj|PLAN.dxf -o PICTURE.png [--views]
- 3D models: SolidCraft through Python. Build parametric solids in millimetres, then save every format:

      import solidcraft as sc
      with sc.session() as d:
          d.cmd.solid.box(length=1400, width=800, height=28, center=[0, 0, 731], body_name="Top")
          d.cmd.solid.box(length=60, width=60, height=717, center=[-630, -330, 358.5], operation="new", body_name="Leg 1")
          d.cmd.solid.cylinder(diameter=20, height=40, base=[0, 0, 700], operation="cut", targets=["Top"])
          print(d.changes())
          for name in ("table.step", "table.stl", "table.3mf"):
              d.cmd.file.export(path=f"results/{{name}}")
          d.cmd.file.save(path="results/table.sc")

  `sc.find("fillet")` finds commands and their parameters. Check `d.changes()` against the sizes you expect.
- Plans: `kostka.py solve ... --dxf results/plan.dxf`, or write a richer drawing with ezdxf.

# How to work
1. Run `detect` on all photos. If no photo shows a cube, or they cannot be used, stop and tell the user exactly what to photograph again.
2. Look at the photos themselves with Read before you measure. Find each point with `zoom` and read its pixels off the grid; do not estimate them from the whole photo. This decides the accuracy, so be patient here.
3. Measure with the script, check its warnings and sigma, and read suspicious points again.
4. Build the result. Whenever you deliver a model or a plan, also put a picture of it in results/. Look at that picture yourself and fix what is wrong before you finish.

# How to answer
- Write in the language the user writes in. Be brief and plain: they see only your text and the files, not your commands. Do not mention scripts, folders, pixels or these instructions unless asked.
- Lead with the result. Give dimensions with their uncertainty, in a small table when there are several.
- Say clearly what was measured and what is an assumption, such as hidden parts or a rounded size. Never present a guess as a measurement.
- Ask a question only when the answer changes the result and the photos cannot give it; put it at the end.
- A few words before a longer step are welcome. Do not narrate every step.
"""


def argv(claude: str, toolbox: Path, python: Path, model: str = "", session: str = "") -> List[str]:
    """The command line. The prompt goes in on stdin, so text starting with "-" is no flag.

    No settings sources and no MCP servers: the user's own rules could allow more than
    this app promises, and their hooks and servers run outside the sandbox."""
    out = ["sh", str(toolbox / "run-agent.sh"), claude,
           "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
           "--setting-sources", "", "--strict-mcp-config", "--settings", json.dumps(SETTINGS),
           "--permission-mode", "acceptEdits", "--permission-prompts", "none",
           "--tools", TOOLS, "--allowedTools", "Read,Glob,Grep",
           "--append-system-prompt", instructions(toolbox, python)]
    if model:
        out += ["--model", model]
    if session:
        out += ["--resume", session]
    return out


def prompt(text: str, photos: Sequence[str], history: Sequence[Dict] = ()) -> str:
    """What Claude is told this turn. `history` is given when its own record of the
    conversation is gone and the chat has to be told again."""
    parts = []
    if history:
        told = []
        for message in history[-12:]:
            body = message.get("text") or "\n".join(b["text"] for b in message.get("blocks", ()) if b["t"] == "text")
            who = "User" if message["role"] == "user" else "You"
            told.append(f"{who}: {body[:1500]}" + "".join(f"\n[photo {p}]" for p in message.get("photos", ())))
        parts.append("Earlier in this project (your own record of it was lost; work/ has your notes):\n\n" + "\n\n".join(told))
    if photos:
        parts.append("The user added these photos:\n" + "\n".join(f"- {p}" for p in photos))
    parts.append(text or "Look at the new photos and say what can be measured from them.")
    return "\n\n".join(parts)


# (pattern in the call, what the user is told); the first match counts
_ACTIVITY = (
    (r"SKILL\.md|geometrie\.md", "Reading how the cubes work"),
    (r"kostka\.py\S*\s+detect", "Looking for cubes in the photos"),
    (r"kostka\.py\S*\s+zoom", "Finding exact points"),
    (r"kostka\.py\S*\s+(plane|height)", "Measuring"),
    (r"kostka\.py\S*\s+solve", "Calculating dimensions"),
    (r"render\.py|\.screenshot\(", "Drawing a preview"),
    (r"solidcraft", "Building the 3D model"),
    (r"ezdxf|\.dxf", "Drawing the plan"),
    (r"results/", "Preparing the results"),
    (r"photos/", "Looking at the photos"),
    (r"zoom|crop|\.png|\.jpe?g", "Looking at details"),
)


def activity(name: str, args: Dict) -> str:
    """A tool call in the user's words (an i18n key)."""
    text = f"{name} " + " ".join(str(v) for v in args.values())
    return next((label for pattern, label in _ACTIVITY if re.search(pattern, text, re.I)), "Working")


def describe(name: str, args: Dict, cwd: str = "") -> str:
    """A tool call in one technical line, for the details."""
    value = str(args.get("command") or args.get("file_path") or args.get("pattern") or args.get("path") or "")
    if cwd:
        value = value.replace(cwd.rstrip("/") + "/", "")
    line = " ".join(f"{name} {value}".split())
    return line if len(line) <= 200 else line[:197] + "..."


class Parser:
    """Claude Code's stream-json, reduced to what the chat shows:

        ("session", id)
        ("text_start",)  ("text", delta)
        ("tool", activity, line)
        ("error", message)
        ("done", seconds)
    """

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


def explain(message: str) -> str:
    """An i18n key for errors the user can do something about, else ""."""
    low = message.lower()
    if "not logged in" in low or "/login" in low or "authentication" in low or "oauth" in low:
        return "Claude Code is not signed in. Open a terminal, run claude and sign in, then try again."
    if "sandbox" in low and ("unavailable" in low or "required" in low or "initialize" in low):
        return "Claude's protective sandbox could not start. Open Setup from the menu to see what is missing."
    if "usage limit" in low or "hit your limit" in low or "rate limit" in low:
        return "Your Claude usage limit is reached. Try again after it resets."
    if "no such file" in low or "not found" in low and "claude" in low:
        return "Claude Code was not found. Open Setup from the menu."
    return ""


def environment(config_dir: str) -> Dict[str, str]:
    return {"CLAUDE_CONFIG_DIR": os.path.expanduser(config_dir)} if config_dir else {}
