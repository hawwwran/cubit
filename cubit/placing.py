"""Where a photo was taken from, and where a model stands in it: what cube.py found, and the
arithmetic of one photo. No GTK here.

The world is that of cube.py: Z up, and Z = 0 is the floor or table the cube stands on."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from .scene import Look, bent, unbent
from .shapes import Vector, add, dot, unit

Rows = Tuple[Vector, Vector, Vector]
Spot = Tuple[float, float]
Rect = Tuple[float, float, float, float]  # x, y, width, height
UPRIGHT: Rows = (1., 0., 0.), (0., 1., 0.), (0., 0., 1.)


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


def product(a: Rows, b: Rows) -> Rows:
    return tuple(tuple(dot(row, column) for column in zip(*b)) for row in a)


class Body(NamedTuple):
    """The shape of a model as far as it matters for how it stands."""
    low: Vector
    high: Vector
    feet: Tuple[Vector, ...]  # places far out in every direction, of which some touch the floor

    @classmethod
    def box(cls, low: Vector, high: Vector) -> Body:
        return cls(tuple(low), tuple(high), tuple((x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])))

    @classmethod
    def of(cls, model) -> Body:
        """From a mesh.Model. The furthest vertex each way is enough, and quick to turn when there are many."""
        middle, far = [(a + b) / 2 for a, b in zip(model.low, model.high)], {}
        for vertex in model.vertices:
            x, y, z = vertex[0] - middle[0], vertex[1] - middle[1], vertex[2] - middle[2]
            away = x * x + y * y + z * z
            most = max(abs(x), abs(y), abs(z)) or 1.
            way = round(8 * x / most), round(8 * y / most), round(8 * z / most)
            if away >= far.get(way, (0.,))[0]:
                far[way] = away, tuple(vertex)
        return cls(tuple(model.low), tuple(model.high), tuple(vertex for _away, vertex in far.values()))

    @property
    def middle(self) -> Vector:
        return tuple((a + b) / 2 for a, b in zip(self.low, self.high))


class Stand(NamedTuple):
    """Where a person put a model: its middle, its turn in degrees, and how high its lowest point is."""
    x: float = 0.
    y: float = 0.
    turn: float = 0.
    lift: float = 0.
    tilt: Rows = UPRIGHT  # before the turn

    @classmethod
    def read(cls, values) -> Optional[Stand]:
        try:
            return cls(*_numbers(values, 4))
        except (ValueError, TypeError):
            return None

    def place(self, body: Body) -> Place:
        c, s = math.cos(math.radians(self.turn)), math.sin(math.radians(self.turn))
        turn = product(((c, -s, 0.), (s, c, 0.), (0., 0., 1.)), self.tilt)
        middle, up = body.middle, turn[2]
        return Place(turn, (self.x - dot(turn[0], middle), self.y - dot(turn[1], middle), self.lift - min(dot(up, foot) for foot in body.feet)))

    def footprint(self, body: Body, level: float) -> List[Vector]:
        """Around what the model covers, at this height."""
        place = self.place(body)
        return [(x, y, level) for x, y in _around([place.out(foot)[:2] for foot in body.feet])]


def _around(points: Sequence[Spot]) -> List[Spot]:
    """The corners of the hull, one way around."""
    points, out = sorted(set(points)), []
    for way in (points, points[::-1]):
        side: List[Spot] = []
        for p in way:
            while len(side) > 1 and (side[-1][0] - side[-2][0]) * (p[1] - side[-2][1]) <= (side[-1][1] - side[-2][1]) * (p[0] - side[-2][0]):
                side.pop()
            side.append(p)
        out += side[:-1]
    return out


class Camera(NamedTuple):
    """A point p of the world is at q = turn · p + shift for the camera, which looks along z with
    y down, and at focus · q / z from `center`."""
    size: Tuple[float, float]
    focus: float
    bend: float  # of the lens: m · (1 + bend · |m|²)
    turn: Rows
    shift: Vector
    middle: Spot = (0., 0.)  # how far its axis is from the middle of the photo

    @classmethod
    def read(cls, data: Dict) -> Camera:
        camera = cls(_numbers(data["size"], 2), float(data["f"]), float(data["k1"]), _rows(data["R"]), _numbers(data["t"], 3), _numbers(data.get("middle", (0, 0)), 2))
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
    def center(self) -> Spot:
        return (self.size[0] - 1) / 2 + self.middle[0], (self.size[1] - 1) / 2 + self.middle[1]

    @property
    def eye(self) -> Vector:
        return tuple(-dot(column, self.shift) for column in zip(*self.turn))

    # --- places in the photo, in its pixels
    def _ray(self, spot: Spot) -> Vector:
        x, y = unbent(*((p - center) / self.focus for p, center in zip(spot, self.center)), self.bend)
        return unit(tuple(dot((x, y, 1.), column) for column in zip(*self.turn)))

    def spot(self, point: Vector) -> Spot:
        x, y, z = add(tuple(dot(row, point) for row in self.turn), self.shift)
        x, y = bent(x / z, y / z, self.bend)
        return self.focus * x + self.center[0], self.focus * y + self.center[1]

    def ground(self, spot: Spot, level: float = 0.) -> Optional[Vector]:
        """The place on the floor (or table) seen there, or this high above it; None at the horizon and above it."""
        ray, eye = self._ray(spot), self.eye
        if eye[2] <= level or ray[2] > -.01:
            return None
        return add(eye, ray, (level - eye[2]) / ray[2])


class Cube(NamedTuple):
    base: Vector  # the middle of its bottom
    turn: float  # degrees
    edge: float
    doubtful: bool
    levels: Tuple[float, ...]  # where its bottom may as well be, for each of Shot.others
    down: str = ""  # the side it stands on; `turn` can be compared only between photos where that is the same

    @classmethod
    def read(cls, data: Dict) -> Cube:
        levels = data.get("levels", ())
        return cls(_numbers(data["base"], 3), float(data["turn"]), float(data["edge"]), bool(data.get("doubtful")), _numbers(levels, len(levels)), str(data["down"]))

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
    unseen: Dict[str, Cube] = {}  # known from other photos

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


class Anchor(NamedTuple):
    """Where a model stands beside a cube: the same in every photo of the place."""
    cube: str
    down: str
    stand: Stand  # from the middle of the bottom of the cube, along its sides

    @classmethod
    def at(cls, stand: Stand, name: str, cube: Cube) -> Anchor:
        """The lift is above the bottom of this cube."""
        x, y = _turned(stand.x - cube.base[0], stand.y - cube.base[1], -cube.turn)
        return cls(name, cube.down, stand._replace(x=x, y=y, turn=stand.turn - cube.turn))

    def within(self, shot: Shot, level: float) -> Optional[Stand]:
        """In that photo, the lift above `level`; None when the cube is not there, or was turned over."""
        cube = shot.cubes.get(self.cube) or shot.unseen.get(self.cube)
        if not cube or cube.down != self.down:
            return None
        x, y = _turned(self.stand.x, self.stand.y, cube.turn)
        return self.stand._replace(x=x + cube.base[0], y=y + cube.base[1], turn=(self.stand.turn + cube.turn + 180) % 360 - 180,
                                   lift=self.stand.lift + cube.base[2] - level)

    @classmethod
    def read(cls, data) -> Optional[Anchor]:
        try:
            stand = Stand(*_numbers(data["at"], 4), _rows(data["tilt"]))
            return cls(str(data["cube"]), str(data["down"]), stand)
        except (ValueError, TypeError, LookupError):
            return None

    def write(self) -> Dict:
        return {"cube": self.cube, "down": self.down, "at": [round(v, 4) for v in self.stand[:4]], "tilt": [[round(v, 12) for v in row] for row in self.stand.tilt]}


def _turned(x: float, y: float, angle: float) -> Spot:
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return c * x - s * y, s * x + c * y


def seen_the_same(stand: Stand, old: Camera, level: float, new: Camera, new_level: float) -> Optional[Stand]:
    """Where it must stand for a better known camera to look as it did for the old one."""
    c, s = math.cos(math.radians(stand.turn)), math.sin(math.radians(stand.turn))
    spots = (old.spot((stand.x + a * c, stand.y + a * s, level + stand.lift)) for a in (0., 50.))
    one, two = (new.ground(spot, new_level + stand.lift) for spot in spots)
    return stand._replace(x=one[0], y=one[1], turn=math.degrees(math.atan2(two[1] - one[1], two[0] - one[0]))) if one and two else None


def shots_of(together: List[List[str]], cameras: Dict[str, Dict], stands: Dict[str, Dict], shown: Dict[str, List[str]]) -> Dict[str, Shot]:
    """What scene.py says of the photos that hang together; it knows their cameras better than one photo does."""
    cubes = {name: Cube.read(cube) for name, cube in stands.items()}
    return {photo: Shot(Camera.read(cameras[photo]), cubes={name: cubes[name] for name in shown[photo]},
                        unseen={name: cube for name, cube in cubes.items() if name not in shown[photo]})
            for group in together if len(group) > 1 for photo in group}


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

    @property
    def _center(self) -> Spot:
        x, y, w, h = self.frame
        return x + w / 2 + self.camera.middle[0] * self.scale, y + h / 2 + self.camera.middle[1] * self.scale

    def look(self, _width: int = 0, _height: int = 0) -> Look:
        right, down, ahead = self.camera.turn
        return Look(self.camera.eye, right, tuple(-c for c in down), tuple(-c for c in ahead), self._center, self.camera.focus * self.scale, self.near, self.bend)

    def matrices(self, width: float, height: float):
        """View and projection, column by column, for a widget of this size."""
        rows = self.camera.turn[0], tuple(-c for c in self.camera.turn[1]), tuple(-c for c in self.camera.turn[2])
        shift = self.camera.shift[0], -self.camera.shift[1], -self.camera.shift[2]
        view = [c for column in range(3) for c in (*(row[column] for row in rows), 0.)] + [*shift, 1.]
        x, y = self._center
        long, near, far = 2 * self.camera.focus * self.scale, self.near, self.far
        return view, [long / width, 0, 0, 0, 0, long / height, 0, 0, 1 - 2 * x / width, 2 * y / height - 1,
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
