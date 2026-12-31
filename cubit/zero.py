"""Height 0 in a photo: the bottom of one of its cubes. The gallery's tools share the choice and
the way it is shown. The grid on that surface lets a person see where a model stands."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from gi.repository import Gsk, Gtk

from . import detect
from .marks import COLOR, Mark, Marks, rgba
from .placing import Shot
from .projects import Project
from .room import Room, Rooms
from .scene import Look
from .shapes import Line, Vector


class Zero:
    def __init__(self, project: Project, rooms: Rooms):
        self.project, self._rooms = project, rooms
        self.joined: List[Callable[[], None]] = []  # who wants to know that the photos are known together
        self._room: Optional[Room] = None
        self._photos: List[Path] = []  # of the room
        self._together: Dict[Path, Shot] = {}
        self.changed: List[Callable[[], None]] = []  # who wants to know
        self._shots: Dict[Path, Optional[Shot]] = {}
        self._asked: set = set()
        self._examined: set = set()

    def _name(self, photo: Path) -> str:
        return str(photo.relative_to(self.project.path)) if self.project.path in photo.parents else ""

    # --- the photo
    def ask(self, photo: Path) -> None:
        if photo in self._asked:
            return
        self._asked.add(photo)

        def found(shot: Optional[Shot]) -> None:
            self._shots[photo] = shot
            self._tell()
        detect.camera_of(photo, found)

    def known(self, photo: Path) -> bool:
        return bool(self.shot(photo)) or photo in self._shots

    def cubeless(self, photo: Path) -> bool:
        """The photo is known to show no cube, so nothing stands in it and nothing is measured. While that
        is not known it has the photo examined, and tells `changed` what came of it."""
        cubes = detect.cubes_of(photo)
        if cubes is None and photo not in self._examined:
            self._examined.add(photo)
            detect.examine(photo, lambda found: found and self._tell())  # never at once: only what is not known is asked
        return cubes == []

    def shot(self, photo: Path) -> Optional[Shot]:
        return self._together.get(photo) or self.alone(photo)

    def alone(self, photo: Path) -> Optional[Shot]:
        """As the photo itself tells, less exactly than with the others."""
        return self._shots.get(photo)

    # --- the photos together
    def join(self, photos: List[Path]) -> None:
        if photos == self._photos:
            return
        self.close()
        self._photos = list(photos)
        self._room = self._rooms.open(self._photos, self._joined)

    @property
    def together(self) -> bool:
        return bool(self._together)

    @property
    def joining(self) -> bool:
        return bool(self._room)

    def _joined(self) -> None:
        if not self._room or self._room.known is None:
            return
        self._together = self._room.shots
        self.close()
        for told in self.joined:
            told()
        self._tell()

    def close(self) -> None:
        room, self._room = self._room, None
        if room:
            room.close(self._joined)

    # --- the cube
    def cube(self, photo: Path) -> str:
        """The name of the one with 0; "" while the photo is not known or has none."""
        shot = self.shot(photo)
        if not shot or not shot.cubes:
            return ""
        chosen = self.project.zero(self._name(photo))
        if chosen in shot.cubes:
            return chosen
        # Models put there before there was a choice stand on what the clearest cube stands on.
        return next(iter(shot.cubes)) if self.project.has_stand(self._name(photo)) else shot.lowest()

    def level(self, photo: Path) -> float:
        name = self.cube(photo)
        return self.shot(photo).cubes[name].base[2] if name else 0.

    def choose(self, photo: Path, name: str) -> None:
        self.project.keep_zero(self._name(photo), name)
        self._tell()

    def state(self) -> Tuple[Tuple[str, str], ...]:
        return tuple(sorted(self.project.zeros().items()))

    def restore(self, state: Tuple[Tuple[str, str], ...]) -> None:
        self.project.keep_zeros(dict(state))
        self._tell()

    def _tell(self) -> None:
        for told in self.changed:
            told()

    # --- showing it
    def marks(self, photo: Path) -> List[Mark]:
        shot, chosen, out = self.shot(photo), self.cube(photo), []
        for name, cube in shot.cubes.items() if shot else ():
            bottom, top = cube.corners(0.), cube.corners(cube.edge)
            edges = [*_round(top), *(Line(a, b) for a, b in zip(bottom, top))]
            if name == chosen:
                out.append(Mark(tuple(edges), (), "", None, None))
                out.append(Mark(tuple(_round(bottom)), (), "0", cube.top))
            else:
                out.append(Mark((*edges, *_round(bottom)), (), name, cube.top, None, quiet=True))
        return out

    def at(self, photo: Path, look: Look, x: float, y: float) -> str:
        """The name of the cube seen there, the nearest first."""
        shot, hit = self.shot(photo), []
        for name, cube in shot.cubes.items() if shot else ():
            corners = [*cube.corners(0.), *cube.corners(cube.edge)]
            if not all(map(look.ahead, corners)):
                continue
            if inside([look.project(corner) for corner in corners], x, y):
                hit.append((math.dist(cube.base, look.eye), name))
        return min(hit)[1] if hit else ""


def labelled(marks: Marks, x: float, y: float) -> str:
    """The name of the cube that can be chosen by its label there."""
    mark = marks.labelled(x, y)
    return mark.text if mark and mark.quiet else ""


def _round(corners: Sequence[Vector]) -> List[Line]:
    return [Line(a, b) for a, b in zip(corners, (*corners[1:], corners[0]))]


def inside(places: Sequence[Tuple[float, float]], x: float, y: float) -> bool:
    """Whether the hull of the places holds the point: then they lie all around it."""
    ways = sorted(math.atan2(py - y, px - x) for px, py in places)
    return max(b - a for a, b in zip(ways, (*ways[1:], ways[0] + math.tau))) <= math.pi


class Surface(Gtk.Widget):
    """A grid, and in it what the model covers."""

    def __init__(self):
        super().__init__(can_target=False, overflow=Gtk.Overflow.HIDDEN)
        self.look: Optional[Look] = None
        self.lines: Sequence[Tuple[Vector, Vector]] = ()
        self.footprint: Sequence[Vector] = ()

    def show(self, look: Optional[Look], lines: Sequence[Tuple[Vector, Vector]] = (), footprint: Sequence[Vector] = ()) -> None:
        self.look, self.lines, self.footprint = look, lines, footprint
        self.queue_draw()

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        if not self.look:
            return
        grid = self._path(self.lines)
        for width, color in ((2.5, (0., 0., 0., .22)), (1., (1., 1., 1., .75))):
            snapshot.append_stroke(grid, Gsk.Stroke.new(width), rgba(color))
        if self.footprint and all(map(self.look.ahead, self.footprint)):
            base = self._path([(*self.footprint, self.footprint[0])])
            snapshot.append_fill(base, Gsk.FillRule.WINDING, rgba((*COLOR[:3], .3)))
            snapshot.append_stroke(base, Gsk.Stroke.new(2), rgba(COLOR))

    def _path(self, lines: Sequence[Sequence[Vector]]) -> Gsk.Path:
        path = Gsk.PathBuilder()
        for line in lines:
            for part in self.look.line(line):
                path.move_to(*part[0])
                for place in part[1:]:
                    path.line_to(*place)
        return path.to_path()
