"""Reads a 3MF model into plain arrays of coloured triangles. No GTK here.

Covers what CAD programs and trimesh write: units, build items and components with their
transforms (also in other parts of the package), base materials and colour groups. Textures
and the colours slicers paint in their own metadata are left out; such parts get DEFAULT_COLOR.
"""

from __future__ import annotations

import posixpath
import zipfile
import zlib
from array import array
from collections import Counter
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple
from xml.parsers import expat

DEFAULT_COLOR = (165, 172, 184)  # what SolidCraft draws in the thumbnail of a model without colours
UNITS = {"micron": .001, "millimeter": 1, "centimeter": 10, "inch": 25.4, "foot": 304.8, "meter": 1000}
CREASE = .87  # cosine of the angle (30°) from which two faces meet in an edge instead of a curve
IDENTITY = (1., 0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 0.)
DAMAGED = (OSError, KeyError, EOFError, RuntimeError, zlib.error, zipfile.BadZipFile, expat.ExpatError)  # RuntimeError: encrypted, or a loop
Matrix = Tuple[float, ...]  # twelve numbers as 3MF writes them: rows of a 4 × 3 matrix, for row vectors


class Unreadable(Exception):
    """The file is not a 3MF model, or there is nothing to show in it."""


class Body(NamedTuple):
    first: int  # triangle
    count: int
    color: Tuple[int, ...]  # the one most of it has
    closed: bool  # it has an inside
    slivers: Tuple[Tuple[int, int, int], ...]  # triangles without area, not among the others: they only close gaps


class Model:
    """Millimetres. For drawing: three corners per triangle, two ends per edge. For measuring:
    the same triangles by the numbers of their vertices, and what lies beside them."""

    def __init__(self):
        self.points, self.normals, self.colors, self.edges = array("f"), array("f"), array("B"), array("f")
        self.vertices: List[Tuple[float, float, float]] = []
        self.corners = array("i")  # three vertices per triangle
        self.beside = array("i")  # the triangle over each of its sides (1-2, 2-3, 3-1); -1 for none, or several
        self.facets: List[Tuple[float, float, float]] = []  # the normal of each triangle
        self.creases: List[Tuple[int, int]] = []  # the edges by their vertices
        self.bodies: List[Body] = []
        self.low: List[float] = []
        self.high: List[float] = []

    @property
    def size(self) -> Tuple[float, ...]:
        return tuple(b - a for a, b in zip(self.low, self.high))


class _Object:
    def __init__(self, attributes: Dict[str, str]):
        self.pid, self.pindex = attributes.get("pid"), int(attributes.get("pindex", 0))
        self.vertices: List[Tuple[float, float, float]] = []
        self.triangles: List[Tuple] = []  # corners, then the property group and an index for each corner
        self.components: List[Tuple[str, str, Matrix]] = []


class _Part:
    """One .model file of the package."""

    def __init__(self, name: str, stream):
        self.name, self.scale = name, 1.
        self.objects: Dict[str, _Object] = {}
        self.colors: Dict[str, List[Tuple[int, ...]]] = {}
        self.items: List[Tuple[str, str, Matrix]] = []
        self._object: Optional[_Object] = None
        self._group: List = []
        parser = expat.ParserCreate()
        parser.StartElementHandler = self._start
        parser.ParseFile(stream)

    def _start(self, name: str, a: Dict[str, str]) -> None:
        name = name.rpartition(":")[2]
        if name == "vertex":
            self._object.vertices.append((float(a["x"]), float(a["y"]), float(a["z"])))
        elif name == "triangle":
            corners = int(a["v1"]), int(a["v2"]), int(a["v3"])
            pid, first = a.get("pid", self._object.pid), a.get("p1")
            first = self._object.pindex if first is None else int(first)
            self._object.triangles.append((*corners, pid, first, int(a.get("p2", first)), int(a.get("p3", first))))
        elif name in ("component", "item"):
            path = next((v for k, v in a.items() if k.rpartition(":")[2] == "path"), self.name)
            matrix = tuple(map(float, a["transform"].split())) if "transform" in a else IDENTITY
            if len(matrix) != 12:
                raise ValueError("a transform needs twelve numbers")
            (self.items if name == "item" else self._object.components).append((path.lstrip("/"), a["objectid"], matrix))
        elif name == "object":
            self._object = self.objects[a["id"]] = _Object(a)
        elif name in ("basematerials", "colorgroup"):
            self._group = self.colors[a["id"]] = []
        elif name in ("base", "color"):
            text = a.get("displaycolor" if name == "base" else "color", "").lstrip("#")
            self._group.append(tuple(bytes.fromhex(text[:6])) if len(text) >= 6 else DEFAULT_COLOR)
        elif name == "model":
            self.scale = UNITS[a.get("unit", "millimeter")]


def _related(package: zipfile.ZipFile, kind: str) -> Optional[str]:
    """The name of the part the package itself points to as its model or thumbnail."""
    found: List[str] = []

    def start(_name, a):
        if a.get("Type", "").endswith(kind):
            found.append(posixpath.normpath(a["Target"]).lstrip("/"))
    parser = expat.ParserCreate()
    parser.StartElementHandler = start
    parser.Parse(package.read("_rels/.rels"), True)
    return found[0] if found else None


def thumbnail(path: Path) -> Optional[bytes]:
    """The picture (PNG or JPEG) the program that wrote the model put in it."""
    try:
        with zipfile.ZipFile(path) as package:
            name = _related(package, "/thumbnail")
            return package.read(name) if name else None
    except DAMAGED:
        return None


def load(path: Path) -> Model:
    try:
        with zipfile.ZipFile(path) as package:
            return _assemble(package)
    except (*DAMAGED, IndexError, ValueError, AttributeError, TypeError) as error:
        raise Unreadable(f"{type(error).__name__}: {error}") from error


def _assemble(package: zipfile.ZipFile) -> Model:
    parts: Dict[str, _Part] = {}

    def part(name: str) -> _Part:
        if name not in parts:
            with package.open(name) as stream:
                parts[name] = _Part(name, stream)
        return parts[name]

    model = Model()

    def place(where: str, number: str, matrix: Matrix) -> None:
        thing = part(where).objects[number]
        if thing.triangles:
            _add(model, thing, part(where).colors, matrix)
        for inner_path, inner, own in thing.components:
            place(inner_path, inner, _product(own, matrix))

    root = part(_related(package, "/3dmodel") or "3D/3dmodel.model")
    scale = root.scale
    for where, number, matrix in root.items:
        place(where, number, tuple(v * scale for v in matrix))
    if not model.points:
        raise ValueError("no triangles")
    model.low = [min(model.points[axis::3]) for axis in range(3)]
    model.high = [max(model.points[axis::3]) for axis in range(3)]
    return model


def _product(first: Matrix, then: Matrix) -> Matrix:
    out = []
    for row in range(4):
        x, y, z = first[row * 3:row * 3 + 3]
        out += [x * then[c] + y * then[3 + c] + z * then[6 + c] + (then[9 + c] if row == 3 else 0) for c in range(3)]
    return tuple(out)


def _add(model: Model, thing: _Object, groups: Dict[str, List[Tuple[int, ...]]], matrix: Matrix) -> None:
    a, b, c, d, e, f, g, h, i, j, k, l = matrix  # noqa: E741
    same: Dict[Tuple, int] = {}  # some programs write each corner anew: one place, one vertex
    number = [same.setdefault(v, len(same)) for v in thing.vertices]
    points = [(x * a + y * d + z * g + j, x * b + y * e + z * h + k, x * c + y * f + z * i + l) for x, y, z in same]

    # A face's normal as long as its area is large, so that big faces weigh more in a shared one.
    faces, slivers, around, sides = [], [], [[] for _ in points], {}
    for v1, v2, v3, pid, *indexes in thing.triangles:
        if min(v1, v2, v3) < 0:
            raise ValueError("a negative vertex")
        v1, v2, v3 = number[v1], number[v2], number[v3]
        (x, y, z), (x2, y2, z2), (x3, y3, z3) = points[v1], points[v2], points[v3]
        x2, y2, z2, x3, y3, z3 = x2 - x, y2 - y, z2 - z, x3 - x, y3 - y, z3 - z
        nx, ny, nz = y2 * z3 - z2 * y3, z2 * x3 - x2 * z3, x2 * y3 - y2 * x3
        length = (nx * nx + ny * ny + nz * nz) ** .5
        if not length:
            if len({v1, v2, v3}) == 3:
                slivers.append((v1, v2, v3))
            continue
        face = len(faces)
        normal = (nx / length, ny / length, nz / length)
        faces.append((v1, v2, v3, normal, pid, indexes))
        for corner in (v1, v2, v3):
            for group in around[corner]:
                if group[0][0] * normal[0] + group[0][1] * normal[1] + group[0][2] * normal[2] > CREASE:
                    break
            else:
                group = [normal, 0., 0., 0., set()]
                around[corner].append(group)
            group[1] += nx
            group[2] += ny
            group[3] += nz
            group[4].add(face)
        for side in ((v1, v2) if v1 < v2 else (v2, v1), (v2, v3) if v2 < v3 else (v3, v2), (v1, v3) if v1 < v3 else (v3, v1)):
            sides.setdefault(side, []).append(face)

    if not faces:
        return
    first, start = len(model.facets), len(model.vertices)
    model.vertices.extend(points)
    painted: Counter = Counter()
    for face, (v1, v2, v3, normal, pid, indexes) in enumerate(faces):
        colors = groups.get(pid)
        painted[tuple(colors[indexes[0]]) if colors else DEFAULT_COLOR] += 1
        model.facets.append(normal)
        model.corners.extend((start + v1, start + v2, start + v3))
        for side in ((v1, v2) if v1 < v2 else (v2, v1), (v2, v3) if v2 < v3 else (v3, v2), (v1, v3) if v1 < v3 else (v3, v1)):
            two = sides[side]
            model.beside.append(first + two[two[0] == face] if len(two) == 2 else -1)
        for corner, index in zip((v1, v2, v3), indexes):
            group = next(g for g in around[corner] if face in g[4])
            model.points.extend(points[corner])
            model.normals.extend(group[1:4])
            model.colors.extend(colors[index] if colors else DEFAULT_COLOR)
    for (v1, v2), two in sides.items():
        n, m = faces[two[0]][3], faces[two[-1]][3]
        if len(two) != 2 or n[0] * m[0] + n[1] * m[1] + n[2] * m[2] < CREASE:
            model.edges.extend(points[v1])
            model.edges.extend(points[v2])
            model.creases.append((start + v1, start + v2))
    open_sides = {side for side, two in sides.items() if len(two) % 2}
    for v1, v2, v3 in slivers:
        open_sides ^= {(min(side), max(side)) for side in ((v1, v2), (v2, v3), (v3, v1))}
    model.bodies.append(Body(first, len(faces), painted.most_common(1)[0][0], not open_sides,
                             tuple((start + v1, start + v2, start + v3) for v1, v2, v3 in slivers)))
