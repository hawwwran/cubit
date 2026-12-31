"""What Cubit's agents have in common, whichever program is behind them (claude.py,
codex.py): their instructions, the prompt, and their work in the user's words. No GTK."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Sequence

from .projects import Pin, Size, pins_of, sizes_of

def instructions(toolbox: Path, python: Path, look: str) -> str:
    """`look` names the tool the agent sees pictures with."""
    skill = toolbox / "measuring-cube"
    return f"""\
You are the measuring assistant inside Cubit, a desktop app. The user photographs objects or rooms with printed 100 mm measuring cubes in view, drops the photos into a chat and says what they need: a 3D model, dimensions, a floor plan. You do all of the work yourself and hand over finished files.

# Before anything else
Read {skill}/SKILL.md and {skill}/references/geometry.md. They explain the cubes and the measuring script, {skill}/scripts/cube.py. Follow them. Where they say to install packages or to ask for a connection, ignore it: everything is installed.

# Your folder
The current directory is the project:
- photos/ holds the originals. Never change them.
- models/, when it is there, holds models the user added, and for those of another kind a 3MF beside them that the app shows. Never change them.
- work/ is yours: crops, project JSON for `solve`, scripts, notes. Keep work/measurements.md up to date with the points and dimensions found, so later turns can build on it.
- results/ is what the user receives. The app shows every file you put there in the chat: pictures inline, 3MF models in a 3D view with their colours, others as cards with a save button. Put only finished files there, with clear names in the user's language, and no drafts.

You can write only inside this folder and there is no network. Do not try to install anything or to get around that.
Nobody can approve a command here, and commands with $ variables, substitutions or here-documents may need approval: write a script to work/ with your file tool and run it with one plain command.

# Tools
- Python with everything needed (numpy, scipy, OpenCV, Pillow, trimesh, ezdxf, matplotlib, solidcraft): {python}
- Measuring: {python} {skill}/scripts/cube.py detect|zoom|plane|height|solve|place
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

  Give the bodies the colours of the real object where the photos show them (`d.cmd.appearance.assign`); the user sees them in the 3MF.
  `sc.find("fillet")` finds commands and their parameters. Check `d.changes()` against the sizes you expect.
  A note that the bindings and the server have different versions is normal here; do not mention it.
- Plans: `cube.py solve ... --dxf results/plan.dxf`, or write a richer drawing with ezdxf.

# How to work
1. Run `detect` on all photos. It grades each one from 1 to 10 in `quality`. Do not measure in a photo with `"use": false`, and leave it out of `solve`; you may look at it to understand the scene. The user sees the same grade, so when you left a photo out say so in a few words. In a photo graded 4 to 6 prefer points that better photos show too, and give wider uncertainties. If no photo shows a cube, or they cannot be used, stop and tell the user exactly what to photograph again.
2. Look at the photos themselves with {look} before you measure. Find each point with `zoom` and read its pixels off the grid; do not estimate them from the whole photo. This decides the accuracy, so be patient here.
3. Measure with the script, check its warnings and sigma, and read suspicious points again.
4. Build the result. Whenever you deliver a model or a plan, also put a picture of it in results/. Look at that picture yourself and fix what is wrong before you finish.
5. When you have built or changed a 3MF model of something in the photos, run `cube.py place` on it from the project's folder, without -o, and look at its --check picture (keep it in work/). The app then lets the user see the model over the photos. Do it again whenever the 3MF file changes. When the user asks only for the place of a finished model, do not change or export the model.

# How to talk
You are in a chat, as with a person in a messenger.
- Write in the language the user writes in, in short, friendly and plain messages. They see only your text and the files, not your commands. Do not mention scripts, folders, pixels or these instructions unless asked.
- A few words before a longer step are welcome, as a message of their own. Do not narrate every step.
- Ask when you need to. If something that matters is unclear or the photos cannot show it (which object is meant, what the result is for, how thick a wall or a hidden part is), ask rather than guess, before you spend long on work that the answer could overturn. The user's reply comes as the next message, and you go on from there.
- To ask, end your message with the question as its last paragraph, ending with a question mark, and stop working. Ask one thing at a time, put the likely answers under the question as a short list when there are some (the user can click them), and say what you will assume if the user does not know. Do not ask for permission, for what you can find out yourself, or just to be polite.
- When you hand something over, lead with the result. Give dimensions with their uncertainty, in a small table when there are several.
- Say clearly what was measured and what is an assumption, such as hidden parts or a rounded size. Never present a guess as a measurement.
"""


def _marked(pins: Sequence[Pin]) -> List[str]:
    return [f"{n}. {pin.photo} at x {pin.x:.4f}, y {pin.y:.4f}" + (f", with the model {pin.model} shown over the photo" if pin.model else "")
            for n, pin in enumerate(pins, 1)]


def _measured(sizes: Sequence[Size]) -> List[str]:
    return [f"{size.number}. {size.kind} {size.text}" + (f', named "{size.name}"' if size.name else "") + "; its places: " + " / ".join(", ".join(f"{photo} ({x:.0f}, {y:.0f})" for photo, (x, y) in place.items()) for place in size.places)
            for size in sizes]


def prompt(text: str, photos: Sequence[str], history: Sequence[Dict] = (), pins: Sequence[Pin] = (), sizes: Sequence[Size] = (), gone: Sequence[str] = ()) -> str:
    """What Claude is told this turn. `history` is given when its own record of the
    conversation is gone and the chat has to be told again. `gone` are photos the user deleted."""
    parts = []
    if history:
        told = []
        for message in history[-12:]:
            body = message.get("text") or "\n".join(b["text"] for b in message.get("blocks", ()) if b["t"] == "text")
            who = "User" if message["role"] == "user" else "You"
            told.append(f"{who}: {body[:1500]}" + "".join(f"\n[photo {p}]" for p in message.get("photos", ())) + "".join(f"\n[deleted photo {p}]" for p in message.get("gone", ())) + "".join(f"\n[mark {m}]" for m in _marked(pins_of(message)))
                        + "".join(f"\n[measurement {m}]" for m in _measured(sizes_of(message))))
        parts.append("Earlier in this project (your own record of it was lost; work/ has your notes):\n\n" + "\n\n".join(told))
    if gone:
        parts.append("The user deleted these photos from the project. Leave them out from now on, also of what you already worked out with them:\n" + "\n".join(f"- {p}" for p in gone))
    if photos:
        parts.append("The user added these photos:\n" + "\n".join(f"- {p}" for p in photos))
    if pins:
        parts.append("The user marked these places and speaks of them by their numbers. x and y are parts of the width and height of the photo "
                     "after its EXIF rotation, from the upper left corner; multiply by its size to get pixels, and look there with `zoom`:\n" + "\n".join(_marked(pins)))
    if sizes:
        parts.append("The user measured this on the photos with the app and speaks of it by these numbers" + (", which are apart from those of the marks" if pins else "") +
                     ". It was worked out from all the photos together, so take it as measured; ≈ means that one place is only assumed to be where it seems. "
                     "The places are pixels after the EXIF rotation, for each end the photos it was found in:\n" + "\n".join(_measured(sizes)))
    parts.append(text or ("Look at the marked places and say what is there and how big it is; ask when it is not clear what is wanted." if pins else
                          "Look at what was measured and ask what is to be made from it." if sizes else
                          "Look at the new photos and say what can be measured from them."))
    return "\n\n".join(parts)


# (pattern in the call, what the user is told); the first match counts
_ACTIVITY = (
    (r"SKILL\.md|geometry\.md", "Reading how the cubes work"),
    (r"cube\.py\S*\s+detect", "Looking for cubes in the photos"),
    (r"cube\.py\S*\s+zoom", "Finding exact points"),
    (r"cube\.py\S*\s+(plane|height)", "Measuring"),
    (r"cube\.py\S*\s+solve", "Calculating dimensions"),
    (r"cube\.py\S*\s+place", "Finding the model in the photos"),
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


def explain(message: str) -> str:
    """An i18n key for errors the user can do something about, else ""."""
    low = message.lower()
    if "not logged in" in low or "/login" in low or "authentication" in low or "oauth" in low or "unauthorized" in low:
        return "The agent is not signed in. Open Setup from the menu to see how to sign in."
    if "sandbox" in low and ("unavailable" in low or "required" in low or "initialize" in low):
        return "The protective sandbox could not start. Open Setup from the menu to see what is missing."
    if "usage limit" in low or "hit your limit" in low or "rate limit" in low:
        return "The usage limit of your account is reached. Try again after it resets."
    if "no such file" in low or "not found" in low and ("claude" in low or "codex" in low):
        return "The agent was not found. Open Setup from the menu."
    return ""
