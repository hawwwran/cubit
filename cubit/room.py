"""Asks scene.py, which knows where all the photos of a project were taken from, about places in
them. It runs as long as someone measures; what it worked out is kept with the project."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from gi.repository import GLib

from .host import host_cmd
from .paths import toolbox_dir, venv_python
from .placing import Spot
from .session import run_lines

Seen = Tuple[float, float, float]  # a place in a photo, and how exactly it is known (pixels)


class Room:
    def __init__(self, photos: List[Path], keep: Path, on_known: Callable[[], None]):
        self.photos = list(photos)
        self.known: Optional[bool] = None  # None while it is being worked out, False when that failed
        self.sizes: Dict[Path, Tuple[float, float]] = {}  # of the photos that can be used
        self.moved: List[Path] = []  # those where the cube stood elsewhere
        self._on_known, self._waiting = on_known, []
        script = toolbox_dir() / "measuring-cube" / "scripts" / "scene.py"
        few = {"OMP_NUM_THREADS": "4", "OPENBLAS_NUM_THREADS": "4"}
        self._process = run_lines(host_cmd([str(venv_python()), str(script), *map(str, self.photos), "--keep", str(keep)], few), self._line, self._ended, talk=True)

    def _line(self, line: str) -> None:
        answer = json.loads(line)
        if self.known is None:
            self.sizes = {self.photos[i]: (float(size[0]), float(size[1])) for i, size in zip(answer["photos"], answer["sizes"])}
            self.moved = [self.photos[i] for i in answer["moved"]]
            self.known = True
            self._on_known()
        elif self._waiting:
            self._waiting.pop(0)(None if "error" in answer else answer)

    def _ended(self, _ok: bool, _errors: str) -> None:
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

    def find(self, photo: Path, spot: Spot, done: Callable[[Optional[Dict]], None]) -> None:
        """The same place in the other photos: see scene.py."""
        def named(answer: Optional[Dict]) -> None:
            for seen in answer["seen"] if answer else ():
                seen["photo"] = self.photos[seen["photo"]]
            done(answer)
        self._ask({"find": [self.photos.index(photo), *spot]}, named)

    def ends(self, ends: List[Dict[Path, Seen]], done: Callable[[Optional[Dict]], None]) -> None:
        """Where they are in every photo, and how far apart two of them are."""
        def named(answer: Optional[Dict]) -> None:
            if answer:
                answer["spots"] = [{self.photos[int(i)]: tuple(spot) for i, spot in spots.items()} for spots in answer["spots"]]
            done(answer)
        self._ask({"ends": [[[self.photos.index(photo), *seen] for photo, seen in end.items()] for end in ends]}, named)

    def close(self) -> None:
        """Once its input ends, so does it."""
        self._on_known = lambda: None
        self._waiting = [lambda _answer: None for _ in self._waiting]
        process, self._process = self._process, None
        if process:
            try:
                process.get_stdin_pipe().close(None)
            except GLib.Error:
                pass
            if self.known is None:
                process.force_exit()  # still working it out, which would take a while
