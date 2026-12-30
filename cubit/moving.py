"""Moving a model by arrows and squares in its middle: where they are, which one is under the
pointer, and how far it was pulled. No GTK here.

An arrow moves the model along one axis, a square along two, and the circle in the middle keeps it
as far from the viewer as it was."""

from __future__ import annotations

import math
from typing import List, NamedTuple, Optional, Tuple

from .placing import Rows, Stand
from .scene import Look
from .shapes import Vector, add, dot, unit
from .turning import axes, from_line

Handle = Tuple[int, ...]  # the axes it moves the model along
ARROWS: Tuple[Handle, ...] = (0,), (1,), (2,)
SQUARES: Tuple[Handle, ...] = (0, 1), (1, 2), (0, 2)
MIDDLE: Handle = ()
CIRCLE = 9  # pixels, the radius


class Arrows(NamedTuple):
    center: Vector
    ways: Rows
    length: float

    @classmethod
    def of(cls, stand: Stand, center: Vector, length: float) -> Arrows:
        """Along the sides of the model while it is not tilted."""
        return cls(center, axes(stand), length)

    def at(self, *along: float) -> Vector:
        place = self.center
        for way, share in zip(self.ways, along):
            place = add(place, way, share * self.length)
        return place

    def tip(self, handle: Handle) -> Vector:
        return add(self.center, self.ways[handle[0]], self.length)

    def square(self, handle: Handle) -> List[Vector]:
        return [self.at(*(dict(zip(handle, corner)).get(way, 0.) for way in range(3))) for corner in ((.42, .42), (.64, .42), (.64, .64), (.42, .64))]

    def shown(self, look: Look) -> List[Handle]:
        """Without those that point at the viewer or are seen from their edge: they could not be pulled."""
        toward = unit(add(look.eye, self.center, -1))
        arrows = [h for h in ARROWS if abs(dot(self.ways[h[0]], toward)) < .96 and look.ahead(self.tip(h))]
        squares = [h for h in SQUARES if abs(dot(self.ways[3 - sum(h)], toward)) > .16 and all(map(look.ahead, self.square(h)))]
        return [*squares, *arrows, MIDDLE]

    def under(self, look: Look, x: float, y: float, reach: float = 8.) -> Optional[Handle]:
        middle = look.project(self.center)
        if math.dist(middle, (x, y)) <= CIRCLE + 2:
            return MIDDLE
        shown, away = self.shown(look), []
        for handle in shown:
            if len(handle) == 2:
                corners = [look.project(corner) for corner in self.square(handle)]
                if _within(corners, x, y):
                    return handle
            elif handle:
                away.append((from_line((x, y), middle, look.project(self.tip(handle))), handle))
        return min(away)[1] if away and min(away)[0] <= reach else None


def _within(corners, x: float, y: float) -> bool:
    sides = [(b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]) for a, b in zip(corners, (*corners[1:], corners[0]))]
    return all(side >= 0 for side in sides) or all(side <= 0 for side in sides)


class Slide:
    """An arrow, a square or the circle being pulled."""

    def __init__(self, look: Look, arrows: Arrows, handle: Handle, stand: Stand, x: float, y: float):
        self.look, self.arrows, self.handle, self.stand = look, arrows, handle, stand
        toward = unit(add(look.eye, arrows.center, -1))
        if len(handle) == 1:  # the plane through the arrow that faces the viewer most
            way = arrows.ways[handle[0]]
            self._normal = unit(add(toward, way, -dot(toward, way)))
        else:
            self._normal = arrows.ways[3 - sum(handle)] if handle else look.toward
        self._from = look.onto(x, y, self._normal, arrows.center)
        self.moved = (0.,) * len(handle)  # along each axis, whole millimetres
        self._last = stand

    def pull(self, x: float, y: float) -> Stand:
        there = self.look.onto(x, y, self._normal, self.arrows.center)
        eye = self.look.eye
        if not self.look.ahead(there) or math.dist(there, eye) > 20 * math.dist(self.arrows.center, eye):
            return self._last  # at the horizon of the plane, or beyond
        way = add(there, self._from, -1)
        if self.handle:
            self.moved = tuple(float(round(dot(way, self.arrows.ways[axis]))) for axis in self.handle)
            way = (0., 0., 0.)
            for axis, by in zip(self.handle, self.moved):
                way = add(way, self.arrows.ways[axis], by)
        self._last = self.stand._replace(x=self.stand.x + way[0], y=self.stand.y + way[1], lift=self.stand.lift + way[2])
        return self._last
