"""Where a photo was taken from, and where a model stands in it: what cube.py found, and the
arithmetic of one photo. No GTK here.

The world is that of cube.py: Z up, and Z = 0 is the floor or table the cube stands on."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

from .scene import Look
from .shapes import Vector, add, dot

Rows = Tuple[Vector, Vector, Vector]
Spot = Tuple[float, float]
Rect = Tuple[float, float, float, float]  # x, y, width, height
UPRIGHT: Rows = ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))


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

    @property
    def eye(self) -> Vector:
        return tuple(-dot(column, self.shift) for column in zip(*self.turn))


class View:
    """What a camera sees, for a widget in which the photo lies in some rectangle.
    Stands in for scene.Camera."""

    def __init__(self, camera: Camera, frame: Rect, low: Vector, high: Vector):
        self.camera, self.frame, self.bend = camera, frame, camera.bend
        depths = [dot(camera.turn[2], (x, y, z)) + camera.shift[2] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]
        self.far = max(max(depths) * 1.1, 2.)
        self.near = max(min(depths) * .9, self.far / 2000)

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
