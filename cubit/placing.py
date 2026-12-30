"""Where a photo was taken from, and where a model stands in it: what cube.py found, and the
arithmetic of one photo. No GTK here.

The world is that of cube.py: Z up, and Z = 0 is the floor or table the cube stands on."""

from __future__ import annotations

import hashlib
import json
import math
import random
import statistics
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

from .scene import Look
from .shapes import Vector, add, dot, unit

Rows = Tuple[Vector, Vector, Vector]
Spot = Tuple[float, float]
Rect = Tuple[float, float, float, float]  # x, y, width, height


def _numbers(values, count: int) -> Tuple[float, ...]:
    out = tuple(float(v) for v in values)
    if len(out) != count or not all(map(math.isfinite, out)):
        raise ValueError("not numbers")
    return out


def _rows(value) -> Rows:
    return tuple(_numbers(row, 3) for row in value) if len(value) == 3 else _numbers((), 3)


class Place(NamedTuple):
    """Where a model stands in the world: turned, then moved."""
    turn: Rows
    shift: Vector

    def out(self, point: Vector) -> Vector:
        return add(tuple(dot(row, point) for row in self.turn), self.shift)


class Stand(NamedTuple):
    """Where a person put a model: the middle of its base, and its turn in degrees."""
    x: float = 0.
    y: float = 0.
    turn: float = 0.
    lift: float = 0.

    @classmethod
    def read(cls, values) -> Optional[Stand]:
        try:
            return cls(*_numbers(values, 4))
        except (ValueError, TypeError):
            return None

    def place(self, low: Vector, high: Vector) -> Place:
        c, s = math.cos(math.radians(self.turn)), math.sin(math.radians(self.turn))
        turn = (c, -s, 0.), (s, c, 0.), (0., 0., 1.)
        base = (low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]
        return Place(turn, add((self.x, self.y, self.lift), tuple(dot(row, base) for row in turn), -1))

    def footprint(self, low: Vector, high: Vector, level: float) -> List[Vector]:
        """The corners of what the model covers, at this height."""
        place = self.place(low, high)
        return [(*place.out((x, y, low[2]))[:2], level) for x, y in ((low[0], low[1]), (high[0], low[1]), (high[0], high[1]), (low[0], high[1]))]


class Camera(NamedTuple):
    """A point p of the world is at q = turn · p + shift for the camera, which looks along z with
    y down, and at focus · q / z from the middle of the photo."""
    size: Tuple[float, float]
    focus: float
    bend: float  # of the lens: m · (1 + bend · |m|²)
    turn: Rows
    shift: Vector

    @classmethod
    def read(cls, data: Dict) -> Camera:
        camera = cls(_numbers(data["size"], 2), float(data["f"]), float(data["k1"]), _rows(data["R"]), _numbers(data["t"], 3))
        if min(camera.size) <= 0 or not 0 < camera.focus < math.inf or not math.isfinite(camera.bend):
            raise ValueError("not a camera")
        return camera

    def of(self, place: Place) -> Camera:
        """The same camera for points of a model that stands there."""
        columns = tuple(zip(*place.turn))
        return self._replace(turn=tuple(tuple(dot(row, column) for column in columns) for row in self.turn),
                             shift=add(tuple(dot(row, place.shift) for row in self.turn), self.shift))

    def raised(self, level: float) -> Camera:
        """The same camera, with height 0 moved up there."""
        return self._replace(shift=add(self.shift, tuple(level * row[2] for row in self.turn)))

    @property
    def eye(self) -> Vector:
        return tuple(-dot(column, self.shift) for column in zip(*self.turn))

    # --- places in the photo, in its pixels; the bend of the lens is left out
    def _ray(self, spot: Spot) -> Vector:
        x, y = ((p - (size - 1) / 2) / self.focus for p, size in zip(spot, self.size))
        return unit(tuple(dot((x, y, 1.), column) for column in zip(*self.turn)))

    def spot(self, point: Vector) -> Spot:
        x, y, z = add(tuple(dot(row, point) for row in self.turn), self.shift)
        return self.focus * x / z + (self.size[0] - 1) / 2, self.focus * y / z + (self.size[1] - 1) / 2

    def ground(self, spot: Spot, level: float = 0.) -> Optional[Vector]:
        """The place on the floor (or table) seen there, or this high above it; None at the horizon and above it."""
        ray, eye = self._ray(spot), self.eye
        if eye[2] <= level or ray[2] > -.01:
            return None
        return add(eye, ray, (level - eye[2]) / ray[2])

    def height(self, foot: Vector, spot: Spot) -> Optional[float]:
        """How high above the foot the place seen there is, when it is right over it."""
        ray, off = self._ray(spot), add(foot, self.eye, -1)
        away = 1 - ray[2] ** 2
        # A ray along the vertical says nothing; one that has to go back has nothing over the foot.
        if away < 1e-4 or dot(off, ray) - ray[2] * off[2] <= 0:
            return None
        return (ray[2] * dot(off, ray) - off[2]) / away


class Cube(NamedTuple):
    base: Vector  # the middle of its bottom
    turn: float  # degrees
    edge: float
    doubtful: bool
    levels: Tuple[float, ...]  # where its bottom may as well be, for each of Shot.others

    @classmethod
    def read(cls, data: Dict) -> Cube:
        return cls(_numbers(data["base"], 3), float(data["turn"]), float(data["edge"]), bool(data["doubtful"]), _numbers(data["levels"], len(data["levels"])))

    def corners(self, height: float) -> List[Vector]:
        """The four of its square this high above its bottom."""
        away, first = self.edge / math.sqrt(2), math.radians(self.turn + 45)
        return [add(self.base, (away * math.cos(first + a), away * math.sin(first + a), height)) for a in (0, math.pi / 2, math.pi, math.pi * 3 / 2)]

    @property
    def top(self) -> Vector:
        return add(self.base, (0., 0., self.edge))


def beside(cube: Cube, camera: Camera, low: Vector, high: Vector) -> Stand:
    """On the side where there is more of the photo, and no further than its edge."""
    away = 100 + math.hypot(high[0] - low[0], high[1] - low[1]) / 2
    side = unit((camera.turn[0][0], camera.turn[0][1], 0.))
    if camera.spot(cube.base)[0] > camera.size[0] / 2:
        away = -away
    while abs(away) > 1 and not all(.1 * size < p < .9 * size for p, size in zip(camera.spot(add(cube.base, side, away)), camera.size)):
        away *= .7
    return Stand(*add(cube.base, side, away)[:2])


def grid(level: float, *shapes: Sequence[Vector]) -> List[Tuple[Vector, Vector]]:
    """Lines at this height under all the shapes and some way around, a round number of millimetres apart."""
    spans = [(min(p[i] for shape in shapes for p in shape), max(p[i] for shape in shapes for p in shape)) for i in (0, 1)]
    longest = max(high - low for low, high in spans)
    step = next(size for size in (50. * k * 10 ** n for n in range(9) for k in (1, 2, 5)) if longest <= 8 * size)
    (left, right), (near, far) = [(math.floor(low / step - 1) * step, math.ceil(high / step + 1) * step) for low, high in spans]
    return [((left + step * i, near, level), (left + step * i, far, level)) for i in range(round((right - left) / step) + 1)] + \
        [((left, near + step * i, level), (right, near + step * i, level)) for i in range(round((far - near) / step) + 1)]


class Shot(NamedTuple):
    """What `cube.py camera` says about one photo. Height 0 of its cameras is the bottom of the first cube."""
    camera: Optional[Camera]  # None when there is no cube in it
    others: Tuple[Camera, ...] = ()  # where the camera may as well have been
    doubtful: bool = False  # seen from one side only, or tiny: it may even be tilted the other way
    cubes: Dict[str, Cube] = {}  # the clearest first

    @classmethod
    def read(cls, output: str) -> Optional[Shot]:
        try:
            data = json.loads(output)[0]
            if data["camera"] is None:
                return cls(None)
            return cls(Camera.read(data["camera"]), tuple(map(Camera.read, data["shaken"])), bool(data["doubtful"]),
                       {str(name): Cube.read(cube) for name, cube in data["cubes"].items()})
        except (ValueError, LookupError, TypeError, AttributeError):
            return None

    def lowest(self) -> str:
        """The clearest of those that stand lowest, as far as that can be told; a doubtful one only when all are."""
        cubes = {name: cube for name, cube in self.cubes.items() if not cube.doubtful} or self.cubes
        low = min(cubes.values(), key=lambda cube: cube.base[2])
        return next(name for name, cube in cubes.items()
                    if cube.base[2] - low.base[2] <= max(20., 2 * statistics.pstdev((*cube.levels, cube.base[2])), 2 * statistics.pstdev((*low.levels, low.base[2]))))

    def on(self, name: str) -> Shot:
        """With height 0 at the bottom of that cube."""
        cube = self.cubes[name]
        return self._replace(camera=self.camera.raised(cube.base[2]), others=tuple(c.raised(level) for c, level in zip(self.others, cube.levels)),
                             doubtful=self.doubtful or cube.doubtful)

    def give_or_take(self, size: Callable[[Camera, Callable[[Spot], Spot]], Optional[float]], reading: float) -> float:
        """Two standard deviations of a size, with the places in the photo read this exactly (pixels)."""
        chance = random.Random(0)
        sizes = [size(camera, lambda spot: tuple(p + chance.gauss(0, reading) for p in spot)) for camera in self.others]
        sizes = [s for s in sizes if s is not None]
        return 2 * statistics.pstdev(sizes) if len(sizes) > 1 else 0.


class View:
    """What a camera sees, for a widget in which the photo lies in some rectangle.
    Stands in for scene.Camera."""

    def __init__(self, camera: Camera, frame: Rect, low: Vector, high: Vector):
        self.camera, self.frame, self.bend = camera, frame, camera.bend
        self.box = tuple(zip(low, high))
        depths = [dot(camera.turn[2], (x, y, z)) + camera.shift[2] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]
        self.far = max(max(depths) * 1.1, 2.)
        self.near = max(min(depths) * .9, self.far / 2000)

    def covers(self, x: float, y: float) -> bool:
        """Whether the place in the widget is about where the model is."""
        look = self.look()
        places = [look.project((a, b, c)) for a in self.box[0] for b in self.box[1] for c in self.box[2]]
        return all(min(p[i] for p in places) <= v <= max(p[i] for p in places) for i, v in enumerate((x, y)))

    @property
    def scale(self) -> float:
        """Pixels of the widget per pixel of the photo."""
        return self.frame[2] / self.camera.size[0]

    def look(self, _width: int = 0, _height: int = 0) -> Look:
        """Without the bend of the lens, which only a camera out of `solve` has."""
        right, down, ahead = self.camera.turn
        x, y, w, h = self.frame
        return Look(self.camera.eye, right, tuple(-c for c in down), tuple(-c for c in ahead), (x + w / 2, y + h / 2), self.camera.focus * self.scale, self.near)

    def matrices(self, width: float, height: float):
        """View and projection, column by column, for a widget of this size."""
        rows = self.camera.turn[0], tuple(-c for c in self.camera.turn[1]), tuple(-c for c in self.camera.turn[2])
        shift = self.camera.shift[0], -self.camera.shift[1], -self.camera.shift[2]
        view = [c for column in range(3) for c in (*(row[column] for row in rows), 0.)] + [*shift, 1.]
        x, y, w, h = self.frame
        long, near, far = 2 * self.camera.focus * self.scale, self.near, self.far
        return view, [long / width, 0, 0, 0, 0, long / height, 0, 0, 1 - 2 * (x + w / 2) / width, 2 * (y + h / 2) / height - 1,
                      (far + near) / (near - far), -1, 0, 0, 2 * far * near / (near - far), 0]


class Placement(NamedTuple):
    """What `cube.py place` found."""
    place: Place
    cameras: Dict[str, Camera]  # by the photo, relative to the project


def placement_file(project: Path, model: Path) -> Path:
    return project / "work" / f"{model.name}.placed.json"


def placement(project: Path, model: Path) -> Optional[Placement]:
    """None when it is not known, or belongs to another version of the model."""
    try:
        data = json.loads(placement_file(project, model).read_text(encoding="utf-8"))
        if data["model"] != hashlib.sha256(model.read_bytes()).hexdigest():
            return None
        found = Placement(Place(_rows(data["R"]), _numbers(data["t"], 3)), {str(name): Camera.read(camera) for name, camera in data["photos"].items()})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return found if found.cameras else None
