"""Asks scene.py, which knows where all the photos of a project were taken from, about places in
them. It runs as long as someone measures; what it worked out is kept with the project."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

from gi.repository import GLib

from .host import host_cmd
from .paths import toolbox_dir, venv_python
from .placing import Shot, Spot, shots_of
from .session import run_lines

log = logging.getLogger("cubit")

Side = Tuple[str, str]  # a cube and the name of one of its sides
Seen = Tuple[float, float, float]  # a place in a photo, and how exactly it is known (pixels)


class Sides(NamedTuple):
    """Of a cube in a photo."""
    corners: Dict[str, List[Spot]]
    front: List[str]  # those that are seen


class Room:
    def __init__(self, photos: List[Path], keep: Optional[Path], on_known: Callable[[], None]):
        self.photos = list(photos)
        self.known: Optional[bool] = None  # None while it is being worked out, False when that failed
        self.step: Tuple[str, float] = ("", 0.)  # what it does before that, and what part of the work is done
        self.sizes: Dict[Path, Tuple[float, float]] = {}  # of the photos that can be used
        self.moved: List[Path] = []  # those where the cubes stood elsewhere; they may go together in a room of their own
        self.doubtful: List[Path] = []  # those where the cube is hard to read, with no other photo to help
        self.cubes: Dict[Path, Dict[str, Sides]] = {}
        self.surface: Optional[Side] = None  # what is measured on; at first what the lowest cube stands on
        self._grids: Dict[Tuple[Path, Side], Optional[List[List[Spot]]]] = {}
        self.shots: Dict[Path, Shot] = {}  # of those that share more than the cube
        self._told, self._waiting = [on_known], []
        script = toolbox_dir() / "measuring-cube" / "scripts" / "scene.py"
        few = {"OMP_NUM_THREADS": "4", "OPENBLAS_NUM_THREADS": "4"}
        self._process = run_lines(host_cmd([str(venv_python()), str(script), *map(str, self.photos), *(("--keep", str(keep)) if keep else ())], few), self._line, self._ended, talk=True)

    def _on_known(self) -> None:
        for told in list(self._told):
            told()

    def share(self, on_known: Callable[[], None]) -> None:
        self._told.append(on_known)
        if self.known is not None:
            GLib.idle_add(lambda: on_known() and False)

    @property
    def usable(self) -> bool:
        return bool(self._told) and self.known is not False

    def _line(self, line: str) -> None:
        answer = json.loads(line)
        if self.known is None and "step" in answer:
            self.step = answer["step"], answer["share"]
            self._on_known()
        elif self.known is None:
            self.sizes = {self.photos[i]: (float(size[0]), float(size[1])) for i, size in zip(answer["photos"], answer["sizes"])}
            self.moved = [self.photos[i] for i in answer["moved"]]
            self.doubtful = [self.photos[i] for i in answer["doubtful"]]
            self.cubes = {self.photos[int(i)]: {name: Sides({side: [tuple(p) for p in corners] for side, corners in cube["sides"].items()}, cube["front"])
                                                for name, cube in cubes.items()} for i, cubes in answer["cubes"].items()}
            self.surface = tuple(answer["surface"]) if answer["surface"] else None
            shots = shots_of([list(map(str, group)) for group in answer["together"]], answer["cameras"], answer["stands"], {i: list(cubes) for i, cubes in answer["cubes"].items()}) \
                if answer["surface"] else {}
            self.shots = {self.photos[int(i)]: shot for i, shot in shots.items()}
            self.known = True
            self._on_known()
        elif self._waiting:
            self._waiting.pop(0)(None if "error" in answer else answer)

    def _ended(self, _ok: bool, errors: str) -> None:
        if self.known is None and self._told:
            log.warning("the photos could not be compared: %s", errors)
        self._process = None
        if self.known is None or self.sizes:
            self.known = False
        waiting, self._waiting = self._waiting, []
        for done in waiting:
            done(None)
        self._on_known()

    def _ask(self, question: Dict, done: Callable[[Optional[Dict]], None]) -> None:
        self._waiting.append(done)
        try:
            self._process.get_stdin_pipe().write_all((json.dumps(question) + "\n").encode(), None)
        except (AttributeError, GLib.Error):  # it has ended
            self._waiting.remove(done)
            GLib.idle_add(done, None)

    def find(self, photo: Path, spot: Spot, on: Optional[Side], done: Callable[[Optional[Dict]], None]) -> None:
        """The same place in the other photos: see scene.py."""
        def named(answer: Optional[Dict]) -> None:
            for seen in answer["seen"] if answer else ():
                seen["photo"] = self.photos[seen["photo"]]
            done(answer)
        self._ask({"find": [self.photos.index(photo), *spot], "on": on}, named)

    def measure(self, kind: str, ends: List[Tuple[Dict[Path, Seen], Optional[Side], float]], done: Callable[[Optional[Dict]], None]) -> None:
        """Where the ends are in every photo and, when they are all there, what is between them. An end is
        where it is seen, the side in whose plane it lies, and how far from the camera it is when that is known."""
        def named(answer: Optional[Dict]) -> None:
            if answer:
                answer["spots"] = [{self.photos[int(i)]: tuple(spot) for i, spot in spots.items()} for spots in answer["spots"]]
                answer["guide"] = {self.photos[int(i)]: [tuple(spot) for spot in line] for i, line in answer["guide"].items()}
            done(answer)
        self._ask({"measure": kind, "ends": [{"seen": [[self.photos.index(photo), *place] for photo, place in seen.items()], "on": on, "far": far or None} for seen, on, far in ends]}, named)

    def grid(self, photo: Path, on_there: Callable[[], None]) -> List[List[Spot]]:
        """Lines on the surface; none while they are being worked out."""
        key = photo, self.surface
        if key not in self._grids and self.surface:
            self._grids[key] = None

            def known(answer: Optional[Dict]) -> None:
                self._grids[key] = [[tuple(p) for p in line] for line in answer["lines"]] if answer else []
                on_there()
            self._ask({"grid": [self.photos.index(photo), *self.surface]}, known)
        return self._grids.get(key) or []

    def close(self, on_known: Optional[Callable[[], None]] = None) -> None:
        """Once its input ends, so does it. When it is shared, only for the one who is told by `on_known`."""
        self._told = [told for told in self._told if told != on_known] if on_known else []
        if self._told:
            return
        self._waiting = [lambda _answer: None for _ in self._waiting]
        process, self._process = self._process, None
        if process:
            try:
                process.get_stdin_pipe().close(None)
            except GLib.Error:
                pass
            if self.known is None:
                process.force_exit()  # still working it out, which would take a while


class Rooms:
    """The room of all the photos in the gallery, one for all its tools: working it out takes a while."""

    def __init__(self, keep: Path):
        self._keep = keep
        self._room: Optional[Room] = None

    def open(self, photos: List[Path], on_known: Callable[[], None]) -> Room:
        """The caller closes it with the same `on_known`."""
        if self._room and self._room.usable and self._room.photos == photos:
            self._room.share(on_known)
        else:
            self._room = Room(photos, self._keep, on_known)
        return self._room

    def apart(self, photos: List[Path], on_known: Callable[[], None]) -> Room:
        """Of some that do not go together with the rest; for the caller alone."""
        return Room(photos, self._keep if len(photos) > 1 else None, on_known)
