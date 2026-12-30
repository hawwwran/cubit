"""Turning a model by three rings around it: where they are, which one is under the pointer, and
how far it was pulled. No GTK here.

One ring lies level and turns the model on the floor, the other two stand upright and tilt it."""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from .placing import Rows, Stand, product
from .scene import Look
from .shapes import Vector, add, cross, dot

Ring = List[Vector]
COUNT = 72


def axes(stand: Stand) -> Rows:
    """The two tilting ones go around with the model."""
    c, s = math.cos(math.radians(stand.turn)), math.sin(math.radians(stand.turn))
    return (c, s, 0.), (-s, c, 0.), (0., 0., 1.)


def rings(center: Vector, radius: float, stand: Stand) -> List[Ring]:
    ways = axes(stand)
    return [[add(add(center, ways[(n + 1) % 3], radius * math.cos(a)), ways[(n + 2) % 3], radius * math.sin(a))
             for a in (math.tau * i / COUNT for i in range(COUNT + 1))] for n in range(3)]


def in_front(look: Look, center: Vector, point: Vector) -> bool:
    return dot(add(point, center, -1), add(look.eye, center, -1)) >= 0


def ring_at(look: Look, center: Vector, all_: Sequence[Ring], x: float, y: float, reach: float = 7.) -> Optional[int]:
    """The number of the ring seen there, rather its near half than the far half of another."""
    best = []
    for number, ring in enumerate(all_):
        for a, b in zip(ring, ring[1:]):
            if look.ahead(a) and look.ahead(b):
                away = from_line((x, y), look.project(a), look.project(b))
                if away <= reach:
                    best.append((away + (0 if in_front(look, center, a) else reach / 2), number))
    return min(best)[1] if best else None


def from_line(p: Tuple[float, float], a: Tuple[float, float], b: Tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    along = max(0., min(1., ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / max(dx * dx + dy * dy, 1e-9)))
    return math.hypot(p[0] - a[0] - along * dx, p[1] - a[1] - along * dy)


def snapped(angle: float) -> float:
    """Degrees, whole ones, drawn to the multiples of 15 and most to the right angles."""
    near = 15. * round(angle / 15)
    return near if abs(angle - near) <= (6. if near % 90 == 0 else 4.5 if near % 45 == 0 else 3.) else float(round(angle))


def tilted(tilt: Rows, axis: int, angle: float) -> Rows:
    """Turned some degrees more around the first or the second axis."""
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    more = ((1., 0., 0.), (0., c, -s), (0., s, c)) if axis == 0 else ((c, 0., s), (0., 1., 0.), (-s, 0., c))
    return product(more, tilt)


class Twist:
    """A ring being pulled. The rings stay where they were until it ends."""

    def __init__(self, look: Look, center: Vector, ring: Ring, number: int, stand: Stand, straight: float, x: float, y: float):
        """`straight` is the turn of what the model lines up with, the cube."""
        self.look, self.center, self.ring, self.number, self.stand = look, center, ring, number, stand
        self.axis = axes(stand)[number]
        self._start = x, y
        self.held = min((p for p in ring if look.ahead(p)), key=lambda p: math.dist(look.project(p), (x, y)))
        self._side = add(self.held, center, -1)
        self._other = cross(self.axis, self._side)
        self._last, self._turns = 0., 0
        self._offset = self._pulled(x, y)  # it is seldom caught exactly in the middle of its line
        self._from = stand.turn - straight if number == 2 else self._lean()
        self.angle = self._from  # now, in degrees

    def _lean(self) -> float:
        """How the model is tilted around the axis: the angle of the one of its own axes that shows it best."""
        level, up = (1, 2) if self.number == 0 else (0, 2)
        sign = 1 if self.number == 0 else -1
        for own in (level, up, self.number):
            along, high = self.stand.tilt[level][own], sign * self.stand.tilt[up][own]
            if math.hypot(along, high) > .5:
                return math.degrees(math.atan2(high, along))
        return 0.

    def _pulled(self, x: float, y: float) -> float:
        """Degrees since the start."""
        toward = add(self.look.eye, self.center, -1)
        if abs(dot(self.axis, toward)) > .3 * math.hypot(*toward):
            way = add(self.look.onto(x, y, self.axis, self.center), self.center, -1)
            angle = math.degrees(math.atan2(dot(way, self._other), dot(way, self._side)))
        else:  # seen from its edge: by how far the held place would go on the screen
            step = add(self.held, self._other, .01)
            (ax, ay), (bx, by) = self.look.project(self.held), self.look.project(step)
            px, py = (bx - ax) / .01, (by - ay) / .01
            return math.degrees(((x - self._start[0]) * px + (y - self._start[1]) * py) / max(px * px + py * py, 1e-9))
        self._turns += round((self._last - angle) / 360)
        self._last = angle
        return angle + 360 * self._turns

    def pull(self, x: float, y: float, freely: bool = False) -> Stand:
        angle = self._from + self._pulled(x, y) - self._offset
        self.angle = float(round(angle)) if freely else snapped(angle)
        by = self.angle - self._from
        if self.number == 2:
            return self.stand._replace(turn=(self.stand.turn + by + 180) % 360 - 180)
        return self.stand._replace(tilt=tilted(self.stand.tilt, self.number, by))

    @property
    def shown(self) -> float:
        """The angle to tell the user, from -179 to 180."""
        return 180 - (180 - self.angle) % 360

    @property
    def holds(self) -> Vector:
        """Where the held place of the ring has come to."""
        by = math.radians(self.angle - self._from)
        return add(add(self.center, self._side, math.cos(by)), self._other, math.sin(by))
