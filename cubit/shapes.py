"""What a person sees in a model of triangles: straight and round edges, flat faces, round
parts, and the outline of a cut. And the sizes of these and the distances between them.
No GTK here."""

from __future__ import annotations

import itertools
import math
import random
import time
from collections import Counter, defaultdict
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple, Union

from .mesh import CREASE, Model

Vector = Tuple[float, float, float]
SMOOTH = math.radians(35)  # an edge that turns less at a corner may be a curve
PARALLEL = math.sin(math.radians(.3))


# --- vectors
def add(a: Vector, b: Vector, times: float = 1.) -> Vector:
    return a[0] + b[0] * times, a[1] + b[1] * times, a[2] + b[2] * times


def dot(a: Vector, b: Vector) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a: Vector, b: Vector) -> Vector:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def unit(a: Vector) -> Vector:
    length = math.hypot(*a) or 1.
    return a[0] / length, a[1] / length, a[2] / length


def across(normal: Vector) -> Tuple[Vector, Vector]:
    """Two directions in a plane, the first one level."""
    right = unit(cross((0., 0., 1.) if abs(normal[2]) < .999 else (0., 1., 0.), normal))
    return right, cross(normal, right)


# --- what can be pointed at. `at` is always a point of the thing, for the label.
class Point(NamedTuple):
    at: Vector


class Line(NamedTuple):
    start: Vector
    end: Vector

    @property
    def at(self) -> Vector:
        return tuple((a + b) / 2 for a, b in zip(self.start, self.end))

    @property
    def points(self) -> Tuple[Vector, ...]:
        return self.start, self.end


class Curve(NamedTuple):
    """An edge that is neither straight nor round."""
    points: Tuple[Vector, ...]

    @property
    def at(self) -> Vector:
        return self.points[len(self.points) // 2]


class Round(NamedTuple):
    """A circle, or a part of one."""
    center: Vector
    axis: Vector
    radius: float
    points: Tuple[Vector, ...]
    whole: bool

    @property
    def at(self) -> Vector:
        return self.points[len(self.points) // 2]


class Flat(NamedTuple):
    at: Vector
    normal: Vector
    area: float
    triangles: Tuple[int, ...] = ()
    outlines: Tuple[Tuple[Vector, ...], ...] = ()  # of a cut, which has no triangles


class Tube(NamedTuple):
    """A round surface with a straight axis: a pin, a hole, a rounded edge."""
    at: Vector
    center: Vector
    axis: Vector
    radius: float
    triangles: Tuple[int, ...]
    whole: bool


Shape = Union[Point, Line, Curve, Round, Flat, Tube]
Edge = Union[Line, Curve, Round]


class Measure(NamedTuple):
    kind: str  # length, diameter, radius, area, distance or angle; "" for nothing to say
    value: float
    ends: Tuple[Vector, ...] = ()  # of the line to draw


# --- edges
def _circle(a: Vector, b: Vector, c: Vector) -> Optional[Tuple[Vector, Vector, float]]:
    """Center, axis and radius of the circle through three points."""
    u, v = add(b, a, -1), add(c, a, -1)
    axis = cross(u, v)
    size = dot(axis, axis)
    if size <= 1e-18 * dot(u, u) * dot(v, v) or not size:
        return None
    to = add(tuple(x * dot(u, u) for x in cross(v, axis)), cross(axis, u), dot(v, v))
    to = tuple(x / (2 * size) for x in to)
    return add(a, to), unit(axis), math.hypot(*to)


def _on(circle: Tuple[Vector, Vector, float], point: Vector, slack: float) -> bool:
    center, axis, radius = circle
    to = add(point, center, -1)
    return abs(math.hypot(*to) - radius) < slack + radius * 5e-4 and abs(dot(to, axis)) < slack + radius * 5e-4


def edges_of(points: Sequence[Vector], closed: bool, size: float) -> List[Edge]:
    """Takes a chain of short segments apart into lines, arcs and curves. `size` is that of the model."""
    slack = size * 1e-5
    chain: List[Vector] = []
    for point in points:
        if not chain or math.dist(point, chain[-1]) > slack:
            chain.append(point)
    if closed and len(chain) > 1 and math.dist(chain[0], chain[-1]) <= slack:
        chain.pop()
    if len(chain) < 2:
        return []

    def turn(a: Vector, b: Vector, c: Vector) -> float:
        u, v = add(b, a, -1), add(c, b, -1)
        return math.atan2(math.hypot(*cross(u, v)), dot(u, v))

    def straight(a: Vector, b: Vector, c: Vector) -> bool:
        u, v = add(b, a, -1), add(c, a, -1)
        along = math.hypot(*v)
        return turn(a, b, c) < .1 and along > 0 and math.hypot(*cross(u, v)) / along < slack

    kept: List[Vector] = []  # without the points in the middle of a line
    for point in chain:
        while len(kept) > 1 and straight(kept[-2], kept[-1], point):
            kept.pop()
        kept.append(point)
    if closed:
        while len(kept) > 3 and straight(kept[-2], kept[-1], kept[0]):
            kept.pop()
        while len(kept) > 3 and straight(kept[-1], kept[0], kept[1]):
            kept.pop(0)
        count = len(kept)
        if count >= 8:
            circle = _circle(kept[0], kept[count // 3], kept[2 * count // 3])
            if circle and all(_on(circle, p, slack) for p in kept) and all(turn(kept[i - 2], kept[i - 1], kept[i]) < SMOOTH for i in range(count)):
                return [Round(*circle, tuple(kept) + (kept[0],), True)]
        longest = max(range(count), key=lambda i: math.dist(kept[i], kept[(i + 1) % count]))
        kept = kept[longest:] + kept[:longest + 1]

    out: List[Edge] = []
    loose: List[Vector] = []  # segments that belong to no line or arc so far

    def settle() -> None:
        run: List[Vector] = []
        for i, point in enumerate(loose):
            if len(run) > 1 and turn(run[-2], run[-1], point) > SMOOTH:
                add_run(run)
                run = [run[-1]]
            run.append(point)
        add_run(run)
        loose.clear()

    def add_run(run: List[Vector]) -> None:
        if len(run) > 4:
            out.append(Curve(tuple(run)))
        else:
            out.extend(Line(a, b) for a, b in zip(run, run[1:]))

    i = 0
    while i < len(kept) - 1:
        circle, last = _circle(*kept[i:i + 3]) if i + 2 < len(kept) else None, i + 2
        if circle and circle[2] < 50 * size and turn(*kept[i:i + 3]) < SMOOTH:
            while last + 1 < len(kept) and _on(circle, kept[last + 1], slack) and turn(*kept[last - 1:last + 2]) < SMOOTH:
                last += 1
            if last - i >= 4:
                settle()
                arc = kept[i:last + 1]
                out.append(Round(*(_circle(arc[0], arc[len(arc) // 2], arc[-1]) or circle), tuple(arc), False))
                i = last
                continue
        if not loose:
            loose.append(kept[i])
        loose.append(kept[i + 1])
        i += 1
    settle()
    return out


def _chains(links: Dict) -> Iterable[Tuple[List, bool]]:
    """Walks a graph {node: [neighbours]} from one crossing or end to the next, then round what is left."""
    used = set()

    def walk(start, following):
        chain = [start, following]
        used.add(frozenset(chain))
        while len(links[chain[-1]]) == 2 and chain[-1] != start:
            following = next((n for n in links[chain[-1]] if frozenset((chain[-1], n)) not in used), None)
            if following is None:
                break
            used.add(frozenset((chain[-1], following)))
            chain.append(following)
        return chain

    for corners in (True, False):
        for node, others in links.items():
            if (len(others) != 2) == corners:
                for other in others:
                    if frozenset((node, other)) not in used:
                        chain = walk(node, other)
                        yield (chain[:-1], True) if len(chain) > 2 and chain[-1] == node else (chain, False)


def _rings(links: Dict) -> Iterable[List]:
    """Closed walks through a graph {node: [where one can go from it]}, none of them through a
    node twice. When as many ways lead into every node as out of it, they are followed in their
    direction; otherwise in any, and then every node has to have an even number of them."""
    into: Counter = Counter(other for others in links.values() for other in others)
    directed = all(len(others) == into[node] for node, others in links.items()) and all(node in links for node in into)
    left = {node: list(others) for node, others in links.items()}
    if not directed:
        for node, others in links.items():
            for other in others:
                left.setdefault(other, []).append(node)
    for start in left:
        while left[start]:
            path, at = [start], {start: 0}
            while path:
                following = left[path[-1]].pop()
                if not directed:
                    left[following].remove(path[-1])
                if following in at:
                    ring = path[at[following]:]
                    yield ring
                    del path[at[following] + 1:]
                    for node in ring[1:]:
                        del at[node]
                    if following == start:
                        break
                else:
                    at[following] = len(path)
                    path.append(following)


# --- faces
def _solve(rows: List[List[float]]) -> Optional[List[float]]:
    """A system of linear equations, each row with its right side at the end."""
    count = len(rows)
    for i in range(count):
        best = max(range(i, count), key=lambda r: abs(rows[r][i]))
        if abs(rows[best][i]) < 1e-13:
            return None
        rows[i], rows[best] = rows[best], rows[i]
        for r in range(count):
            if r != i and rows[r][i]:
                times = rows[r][i] / rows[i][i]
                rows[r] = [x - times * y for x, y in zip(rows[r], rows[i])]
    return [row[-1] / row[i] for i, row in enumerate(rows)]


def _least_squares(rows: Iterable[Sequence[float]]) -> Optional[List[float]]:
    rows = list(rows)
    unknowns = len(rows[0]) - 1
    return _solve([[sum(r[i] * r[j] for r in rows) for j in range(unknowns + 1)] for i in range(unknowns)])


def _some(points: List[Vector], count: int) -> List[Vector]:
    """Not every n-th: the points of a tube often take turns between its two ends."""
    return random.Random(0).sample(points, count) if len(points) > count else points


class _Cylinder(NamedTuple):
    center: Vector
    axis: Vector
    radius: float

    def off(self, point: Vector) -> float:
        """How far the point is from the surface."""
        to = add(point, self.center, -1)
        return math.hypot(*add(to, self.axis, -dot(to, self.axis))) - self.radius


def _cylinder(points: List[Vector], axis: Vector) -> Optional[_Cylinder]:
    """The cylinder closest to the points, which are its true points; `axis` is a first guess."""
    points = _some(points, 40)
    if len(points) < 6:
        return None
    middle = tuple(sum(c) / len(points) for c in zip(*points))
    size = max(math.dist(p, middle) for p in points)
    near = [tuple(x / size for x in add(p, middle, -1)) for p in points]
    right, up = across(axis)
    flat = [(dot(p, right), dot(p, up)) for p in near]
    start = _least_squares((x, y, 1., x * x + y * y) for x, y in flat)
    if not start:
        return None
    x, y = start[0] / 2, start[1] / 2
    center, radius = add(tuple(c * x for c in right), up, y), math.sqrt(max(start[2] + x * x + y * y, 1e-12))
    for _round in range(8):
        right, up = across(axis)
        rows = []
        for p in near:
            to = add(p, center, -1)
            a, b, h = dot(to, right), dot(to, up), dot(to, axis)
            away = math.hypot(a, b) or 1e-12
            rows.append((a / away, b / away, a / away * h, b / away * h, 1., away - radius))
        change = _least_squares(rows)
        if not change or max(map(abs, change[:4])) > 1e3:
            return None
        center = add(add(center, right, change[0]), up, change[1])
        axis = unit(add(add(axis, right, change[2]), up, change[3]))
        radius += change[4]
        if max(map(abs, change)) < 1e-10:
            break
    if not 0 < radius < 1e3:
        return None
    return _Cylinder(add(middle, center, size), axis, radius * size)


class Shapes:
    """The edges of a model, and the flat and round faces its triangles belong to."""

    def __init__(self, model: Model, seconds: float = 6.):
        """Faces not looked at within `seconds` stay unknown: they are found by their points only."""
        self.model = model
        self.size = math.dist(model.low, model.high)
        self._slack = self.size * 4e-6
        self._near = self.size * 1.5e-4
        links: Dict[int, List[int]] = defaultdict(list)
        for a, b in model.creases:
            links[a].append(b)
            links[b].append(a)
        self._chain_at: Dict[int, set] = defaultdict(set)  # vertex: the chains that touch it
        self._chains: List[List[Edge]] = []
        for chain, closed in _chains(links):
            for vertex in chain:
                self._chain_at[vertex].add(len(self._chains))
            self._chains.append(edges_of([model.vertices[v] for v in chain], closed, self.size))
        self.faces: List[Union[Flat, Tube]] = []
        self.face_of = [-1] * len(model.facets)  # the face of each triangle; -1 for none
        self._find(time.monotonic() + seconds)

    def _vertices(self, triangle: int) -> Tuple[int, ...]:
        return tuple(self.model.corners[triangle * 3:triangle * 3 + 3])

    def _area(self, triangle: int) -> float:
        a, b, c = (self.model.vertices[v] for v in self._vertices(triangle))
        return math.hypot(*cross(add(b, a, -1), add(c, a, -1))) / 2

    def _spread(self, start: Iterable[int], belongs, most: int = 0) -> List[int]:
        """The triangles reached from these through neighbours that belong, nearest first."""
        found = list(start)
        known = set(found)
        for now in found:
            for other in self.model.beside[now * 3:now * 3 + 3]:
                if other >= 0 and other not in known and belongs(other):
                    known.add(other)
                    found.append(other)
                    if len(found) == most:
                        return found
        return found

    def _find(self, end: float) -> None:
        tried = set()
        for triangle in range(len(self.face_of)):
            if self.face_of[triangle] >= 0 or triangle in tried:
                continue
            if time.monotonic() > end:
                return
            face, sure = self._flat(triangle)
            if not sure:
                around, tube = self._tube(triangle)
                tried.update(around)  # a neighbour would hardly do better, and may still join another face
                tried.update(face.triangles)
                # Many triangles in one plane are no accident; a few are a facet of some curved surface.
                face = tube or (face if len(face.triangles) > 12 else None)
            if face:
                for member in face.triangles:
                    self.face_of[member] = len(self.faces)
                self.faces.append(face)

    def _flat(self, triangle: int) -> Tuple[Flat, bool]:
        """The triangles in one plane with this one, and whether they are surely a face of their own."""
        model, facets = self.model, self.model.facets
        normal = facets[triangle]
        patch = self._spread([triangle], lambda other: self.face_of[other] < 0 and dot(facets[other], normal) > .99999)
        inside = set(patch)
        smooth = {other for t in patch for other in model.beside[t * 3:t * 3 + 3]
                  if other >= 0 and other not in inside and dot(facets[other], normal) > CREASE}
        area = sum(map(self._area, patch))
        sure = not smooth or area > 4 * sum(map(self._area, smooth)) / len(smooth) * len(patch)
        return Flat(model.vertices[self._vertices(triangle)[0]], normal, area, tuple(patch)), sure

    def _fit(self, triangles: Iterable[int], axis: Vector) -> Optional[_Cylinder]:
        """The cylinder these triangles lie on. Where two faces meet, a program that makes models
        leaves some points a little off, so most of them have to fit exactly and the rest nearly."""
        vertices = self.model.vertices
        points = [vertices[v] for v in sorted({v for t in triangles for v in self._vertices(t)})]
        points = _some(points, 120)
        tube = _cylinder(points, axis)
        for _again in range(2):
            if not tube or tube.radius > 20 * self.size:
                return None
            off = sorted(abs(tube.off(p)) for p in points)
            exact = self._slack + 2e-5 * tube.radius
            if off[len(off) * 2 // 3] < exact:
                return tube if off[-1] < self._near else None
            limit = off[len(off) * 2 // 3]
            tube = _cylinder([p for p in points if abs(tube.off(p)) <= limit], tube.axis)
        return None

    def _tube(self, triangle: int) -> Tuple[List[int], Optional[Tube]]:
        """Starts with a few triangles and grows as long as they lie on one cylinder. Also returns the first few."""
        facets, vertices, normal = self.model.facets, self.model.vertices, self.model.facets[triangle]
        first = members = self._spread([triangle], lambda other: self.face_of[other] < 0 and dot(facets[other], normal) > .5, 24)
        turns = [cross(normal, facets[t]) for t in members]
        guess = max(turns, key=lambda c: dot(c, c))
        if math.hypot(*guess) < .02:
            return first, None
        tube = self._fit(members, unit(tuple(map(sum, zip(*(c if dot(c, guess) > 0 else tuple(-x for x in c) for c in turns))))))
        if not tube:
            return first, None
        while True:
            on: Dict[int, bool] = {}

            def belongs(other: int) -> bool:
                if self.face_of[other] >= 0 or abs(dot(facets[other], tube.axis)) > .2:
                    return False
                for vertex in self._vertices(other):
                    if vertex not in on:
                        on[vertex] = abs(tube.off(vertices[vertex])) < self._near
                    if not on[vertex]:
                        return False
                return True
            grown = self._spread([t for t in members if belongs(t)] or [triangle], belongs, 5 * len(members))
            better = self._fit(grown, tube.axis) if len(grown) > len(members) else None
            if not better:
                break
            members, tube = grown, better
        right, up = across(tube.axis)
        directions = sorted(math.atan2(dot(facets[t], up), dot(facets[t], right)) for t in members)
        gap = max([b - a for a, b in zip(directions, directions[1:])] + [directions[0] + 2 * math.pi - directions[-1]])
        if 2 * math.pi - gap < math.radians(20):
            return first, None  # too little of it to be sure
        return first, Tube(tube.center, tube.center, tube.axis, tube.radius, tuple(members), gap < math.pi)

    def surface(self, triangle: int, at: Vector) -> Tuple[Shape, List[Edge]]:
        """What the triangle is part of, pointed at in `at`, and the edges around it."""
        face = self.faces[self.face_of[triangle]] if self.face_of[triangle] >= 0 else None
        chains = {c for t in (face.triangles if face else (triangle,)) for v in self._vertices(t) for c in self._chain_at.get(v, ())}
        return face._replace(at=at) if face else Point(at), [edge for c in sorted(chains) for edge in self._chains[c]]


# --- a cut
class Region(NamedTuple):
    """One piece of the cut surface: its outer outline, then those of the holes in it."""
    outlines: Tuple[Tuple[Vector, ...], ...]
    edges: Tuple[Edge, ...]
    area: float
    color: Tuple[int, ...]


def _inside(x: float, y: float, loop: Sequence[Tuple[float, float]]) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(loop, (*loop[1:], loop[0])):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) / (y2 - y1) * (x2 - x1):
            inside = not inside
    return inside


class Cut:
    """Where the plane normal · p = depth goes through the bodies that have an inside."""

    def __init__(self, shapes: Shapes, normal: Vector, depth: float):
        model = shapes.model
        self.shapes, self.normal = shapes, normal
        # Next to a face that lies in the plane, not in it, where every rounding error would show.
        self.depth = depth = depth - math.dist(model.low, model.high) * 2e-6
        self.right, self.up = across(normal)
        self.regions: List[Region] = []
        a, b, c = normal
        height = [x * a + y * b + z * c - depth for x, y, z in model.vertices]
        above = [h > 0 for h in height]
        for body in model.bodies:
            if body.closed:
                self._body(model, body, height, above)

    def _body(self, model: Model, body, height: List[float], above: List[bool]) -> None:
        links: Dict[Tuple[int, int], List] = defaultdict(list)
        through: Dict[frozenset, int] = {}  # the triangle each piece of the outline goes through
        numbers = iter(model.corners[body.first * 3:(body.first + body.count) * 3])
        for triangle, (a, b, c) in itertools.chain(enumerate(zip(numbers, numbers, numbers), body.first), ((-1, s) for s in body.slivers)):
            if above[a] != above[b] or above[b] != above[c]:
                if above[a] == above[b]:
                    a, b, c = c, a, b
                elif above[a] == above[c]:
                    a, b, c = b, c, a
                one, two = (a, b) if a < b else (b, a), (a, c) if a < c else (c, a)
                # In the direction that has the inside always on the same side, so that outlines
                # that touch never cross.
                links[one if above[a] else two].append(two if above[a] else one)
                through[frozenset((one, two))] = triangle

        def place(key: Tuple[int, int]) -> Vector:
            p, q = model.vertices[key[0]], model.vertices[key[1]]
            share = height[key[0]] / (height[key[0]] - height[key[1]])
            return add(p, add(q, p, -1), share)

        size = math.dist(model.low, model.high)
        loops = []
        for chain in _rings(links):
            points = [place(key) for key in chain]
            if len(points) > 2:
                seen = [(dot(p, self.right), dot(p, self.up)) for p in points]
                area = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(seen, (*seen[1:], seen[0])))) / 2
                if area > size * size * 1e-10:
                    ways = [through[frozenset(pair)] for pair in zip(chain, (*chain[1:], chain[0]))]
                    ways = [way if way >= 0 else ways[i - 1] for i, way in enumerate(ways)]  # over a sliver as before it
                    faces = [self.shapes.face_of[way] if way >= 0 else -1 for way in ways]
                    loops.append((area, seen, points, faces))
        loops.sort(key=lambda loop: -loop[0])
        outer: List[List] = []  # [loops]: an outline and its holes
        for i, loop in enumerate(loops):
            (x1, y1), (x2, y2) = loop[1][:2]  # between two points, as in a point the loops may touch
            around = [other for other in loops[:i] if _inside((x1 + x2) / 2, (y1 + y2) / 2, other[1])]
            if len(around) % 2 and (owner := next((o for o in outer if o[0] is around[-1]), None)):
                owner.append(loop)
            else:
                outer.append([loop])
        for group in outer:
            edges = [edge for loop in group for edge in self._edges(loop[2], loop[3])]
            self.regions.append(Region(tuple(tuple(loop[2]) for loop in group), tuple(edges), group[0][0] - sum(loop[0] for loop in group[1:]), body.color))

    def _edges(self, points: List[Vector], faces: List[int]) -> List[Edge]:
        """The outline in pieces, one for each face it goes through. The face knows better than the
        points whether the piece is straight or round: a triangle cuts a little off every curve."""
        count = len(points)
        start = next((i for i in range(count) if faces[i] != faces[i - 1]), 0)
        points, faces = points[start:] + points[:start + 1], faces[start:] + faces[:start]
        out: List[Edge] = []
        i = 0
        while i < count:
            end = i + 1
            while end < count and faces[end] == faces[i]:
                end += 1
            piece, face = tuple(points[i:end + 1]), self.shapes.faces[faces[i]] if faces[i] >= 0 else None
            lean = abs(dot(face.axis, self.normal)) if isinstance(face, Tube) else 0.
            if lean > .99999:
                center = add(face.center, face.axis, (self.depth - dot(face.center, self.normal)) / dot(face.axis, self.normal))
                out.append(Round(center, self.normal, face.radius, piece, end - i == count))
            elif face and lean < 1e-4 and math.dist(piece[0], piece[-1]) > 0:
                out.append(self._along(face, piece) if isinstance(face, Tube) else Line(piece[0], piece[-1]))
            else:
                out.append(Curve(piece))
            i = end
        if len(out) > 1 and all(isinstance(e, Round) and math.dist(e.center, out[0].center) < self.shapes.size * 1e-5
                                and abs(e.radius - out[0].radius) < self.shapes.size * 1e-5 for e in out):
            return [out[0]._replace(points=tuple(points), whole=True)]  # a tube made of several strips
        return [edge for edge in out if isinstance(edge, Round) or math.dist(*edge.points[:2]) > self.shapes.size * 1e-5 or len(edge.points) > 2]

    def _along(self, tube: Tube, piece: Sequence[Vector]) -> Line:
        """The line a plane along the axis cuts out of a round part, which is a little outside its triangles."""
        beside = self.depth - dot(tube.center, self.normal)
        side = unit(cross(tube.axis, self.normal))
        out = math.sqrt(max(tube.radius ** 2 - beside ** 2, 0.))
        if dot(add(piece[0], tube.center, -1), side) < 0:
            out = -out
        foot = add(add(tube.center, self.normal, beside), side, out)
        return Line(*(add(foot, tube.axis, dot(add(p, foot, -1), tube.axis)) for p in (piece[0], piece[-1])))

    @property
    def area(self) -> float:
        return sum(region.area for region in self.regions)

    def region(self, point: Vector) -> Optional[Region]:
        x, y = dot(point, self.right), dot(point, self.up)
        for region in self.regions:
            outline, *holes = ([(dot(p, self.right), dot(p, self.up)) for p in loop] for loop in region.outlines)
            if _inside(x, y, outline) and not any(_inside(x, y, hole) for hole in holes):
                return region
        return None

    def surface(self, region: Region, at: Vector) -> Shape:
        """A round cut is best known by its diameter."""
        if len(region.edges) == 1 and isinstance(region.edges[0], Round):
            return region.edges[0]
        return Flat(at, self.normal, region.area, (), region.outlines)


# --- sizes
def size_of(shape: Shape) -> Measure:
    if isinstance(shape, Line):
        return Measure("length", math.dist(*shape.points))
    if isinstance(shape, Curve):
        return Measure("length", sum(map(math.dist, shape.points, shape.points[1:])))
    if isinstance(shape, (Round, Tube)):
        return Measure("diameter", 2 * shape.radius) if shape.whole else Measure("radius", shape.radius)
    if isinstance(shape, Flat):
        return Measure("area", shape.area)
    return Measure("", 0.)


def _angle(a: Vector, b: Vector) -> float:
    """Between two directions, at most 90°."""
    return math.degrees(math.atan2(math.hypot(*cross(a, b)), abs(dot(a, b))))


def between(one: Shape, two: Shape) -> Measure:
    """The distance of two things at a right angle, or the angle when they are not parallel."""
    round_ones = [s for s in (one, two) if isinstance(s, (Round, Tube))]
    if len(round_ones) == 2:
        a, b = round_ones
        if math.hypot(*cross(a.axis, b.axis)) < PARALLEL:
            to = add(b.center, a.center, -1)
            along = dot(to, a.axis)
            aside = add(to, a.axis, -along)
            if math.hypot(*aside) < 1e-3 * max(a.radius, b.radius):  # one inside or behind the other
                if abs(a.radius - b.radius) > 1e-3 * a.radius and (abs(along) < 1e-3 * a.radius or isinstance(a, Tube) or isinstance(b, Tube)):
                    out = unit(add(add(b.at, b.center, -1), a.axis, -dot(add(b.at, b.center, -1), a.axis)))
                    base = add(b.at, out, -dot(add(b.at, b.center, -1), out))
                    return Measure("distance", abs(a.radius - b.radius), (add(base, out, a.radius), add(base, out, b.radius)))
            elif isinstance(a, Tube) or isinstance(b, Tube):
                return Measure("distance", math.hypot(*aside), (a.center, add(a.center, aside)))
    if isinstance(two, (Line, Tube, Flat)) and not isinstance(one, (Line, Tube, Flat)):
        turned = between(two, one)
        return turned._replace(ends=turned.ends[::-1])

    def direction(s: Shape) -> Vector:
        return unit(add(s.end, s.start, -1)) if isinstance(s, Line) else s.axis if isinstance(s, Tube) else s.normal

    def anchor(s: Shape) -> Vector:
        return s.center if isinstance(s, (Round, Tube)) else s.at

    if isinstance(one, Flat):
        if isinstance(two, Flat):
            if math.hypot(*cross(one.normal, two.normal)) > PARALLEL:
                return Measure("angle", _angle(one.normal, two.normal), (one.at, two.at))
        elif isinstance(two, (Line, Tube)):
            if abs(dot(one.normal, direction(two))) > PARALLEL:
                return Measure("angle", 90 - _angle(one.normal, direction(two)), (one.at, two.at))
        end = anchor(two)
        away = dot(add(end, one.at, -1), one.normal)
        return Measure("distance", abs(away), (add(end, one.normal, -away), end))
    if isinstance(one, (Line, Tube)):
        along, start = direction(one), one.start if isinstance(one, Line) else one.center
        if isinstance(two, Flat):
            turned = between(two, one)
            return turned._replace(ends=turned.ends[::-1])
        if isinstance(two, (Line, Tube)) and math.hypot(*cross(along, direction(two))) > PARALLEL:
            return Measure("angle", _angle(along, direction(two)), (one.at, two.at))
        end = anchor(two)
        foot = add(start, along, dot(add(end, start, -1), along))
        return Measure("distance", math.dist(foot, end), (foot, end))
    return Measure("distance", math.dist(anchor(one), anchor(two)), (anchor(one), anchor(two)))
