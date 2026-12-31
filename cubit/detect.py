"""Has cube.py look at one photo at a time: for its cubes as it is added, so the user learns
right away that a photo cannot be measured, and for the place of the camera when a tool needs
it. Results are kept for the run of the app."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

from .host import host_cmd
from .paths import toolbox_dir, venv_python
from .placing import Shot
from .quality import Quality
from .session import run_lines

_known: Dict[Tuple[str, str], object] = {}  # by the command and the photo; None when it could not be examined
_queue: List[Tuple[Tuple[str, str], Callable]] = []
_busy = False


class Found(NamedTuple):
    """What is known of a photo as it is added."""
    cubes: List[str]
    quality: Optional[Quality]
    eyes: Dict[str, Tuple[float, ...]]  # where the camera was, from each cube: millimetres along the cube's own axes


def parse(output: str) -> Optional[Found]:
    try:
        about = json.loads(output)[0]
        eyes = {name: tuple(map(float, cube["eye"])) for name, cube in about["cubes"].items() if len(cube.get("eye", ())) == 3}
        return Found(sorted(about["cubes"]), Quality.read(about.get("quality")), eyes)
    except (ValueError, LookupError, TypeError):
        return None


_READ = {"detect": parse, "camera": Shot.read}


def cubes_of(path: Path) -> Optional[List[str]]:
    """Those a photo shows, None while that is not known. It asks nothing."""
    found = _known.get(("detect", str(path)))
    return found.cubes if found else None


def examine(path: Path, done: Callable[[Optional[Found]], None]) -> None:
    _ask("detect", path, done)


def examine_all(paths: Sequence[Path], done: Callable[[List[Optional[Found]]], None]) -> None:
    """done(what was found in each, in their order), once that is known of all of them."""
    found: Dict[int, Optional[Found]] = {}

    def tell(place: int, one: Optional[Found]) -> None:
        found[place] = one
        if len(found) == len(paths):
            done([found[n] for n in range(len(paths))])
    if not paths:
        done([])
    for place, path in enumerate(paths):
        examine(path, lambda one, place=place: tell(place, one))


def camera_of(path: Path, done: Callable[[Optional[Shot]], None]) -> None:
    """Goes before the photos that wait to be examined: someone is looking at this one."""
    _ask("camera", path, done, first=True)


def _ask(command: str, path: Path, done: Callable, first: bool = False) -> None:
    key = command, str(path)
    if key in _known:
        done(_known[key])
        return
    _queue.insert(0 if first else len(_queue), (key, done))
    _next()


def forget_unknown() -> None:
    """After setup: photos that could not be examined before are worth another look."""
    for key in [k for k, v in _known.items() if v is None]:
        del _known[key]


def forget_cameras() -> None:
    """They depend on the sizes of the cubes."""
    for key in [k for k in _known if k[0] == "camera"]:
        del _known[key]


def _next() -> None:
    global _busy
    if _busy or not _queue:
        return
    key, done = _queue.pop(0)
    if key in _known or not venv_python().exists():
        done(_known.get(key))
        _next()
        return
    _busy = True
    lines: List[str] = []

    def ended(ok, _stderr):
        global _busy
        _busy = False
        _known[key] = _READ[key[0]]("\n".join(lines)) if ok else None
        done(_known[key])
        _next()
    script = toolbox_dir() / "measuring-cube" / "scripts" / "cube.py"
    run_lines(host_cmd([str(venv_python()), str(script), *key]), lines.append, ended)
