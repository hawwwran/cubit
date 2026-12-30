"""Draws what a model is moved and turned by: the arrows with their squares, and the rings."""

from __future__ import annotations

import math
from typing import Optional, Sequence

from gi.repository import Graphene, Gsk, Gtk

from .marks import HALO, rgba
from .moving import CIRCLE, MIDDLE, Arrows, Handle
from .scene import Look
from .shapes import Vector
from .turning import Ring, Twist, in_front

COLORS = (.91, .26, .21), (.30, .69, .22), (.16, .50, .96)  # of the three axes
ACROSS = {(0, 1): (.95, .78, .20), (1, 2): (.20, .70, .85), (0, 2): (.80, .35, .85)}


class _Drawn(Gtk.Widget):
    def __init__(self):
        super().__init__(can_target=False, overflow=Gtk.Overflow.HIDDEN)
        self.look: Optional[Look] = None

    def _line(self, snapshot: Gtk.Snapshot, lines: Sequence[Sequence[Vector]], width: float, color, alpha: float = 1.) -> None:
        path, last = Gsk.PathBuilder(), None
        for line in lines:
            for part in self.look.line(line):
                if last is None or math.dist(last, part[0]) > .01:
                    path.move_to(*part[0])
                for place in part[1:]:
                    path.line_to(*place)
                last = part[-1]
        path = path.to_path()
        for extra, shade in ((2., (*HALO[:3], HALO[3] * alpha)), (0., (*color, alpha))):
            self._stroke(snapshot, path, width + extra, shade)

    @staticmethod
    def _stroke(snapshot: Gtk.Snapshot, path: Gsk.Path, width: float, shade) -> None:
        stroke = Gsk.Stroke.new(width)
        stroke.set_line_cap(Gsk.LineCap.ROUND)
        stroke.set_line_join(Gsk.LineJoin.ROUND)
        snapshot.append_stroke(path, stroke, rgba(shade))

    @staticmethod
    def _circle(place, radius: float) -> Gsk.Path:
        path = Gsk.PathBuilder()
        path.add_circle(Graphene.Point().init(*place), radius)
        return path.to_path()


class ArrowsDrawn(_Drawn):
    def __init__(self):
        super().__init__()
        self.arrows: Optional[Arrows] = None
        self.hot, self.held = None, False

    def show(self, look: Optional[Look], arrows: Optional[Arrows] = None, hot: Optional[Handle] = None, held: bool = False) -> None:
        """`held`: the hot one is being pulled, and the others are out of the way."""
        self.look, self.arrows, self.hot, self.held = look, arrows, hot, held
        self.queue_draw()

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        if not self.look:
            return
        for handle in [self.hot] if self.held else self.arrows.shown(self.look):
            hot = handle == self.hot
            if len(handle) == 2:
                self._square(snapshot, handle, hot)
            elif handle:
                self._arrow(snapshot, handle[0], hot)
        if not self.held or self.hot == MIDDLE:
            circle = self._circle(self.look.project(self.arrows.center), CIRCLE)
            for width, shade in ((4.5, (0., 0., 0., .45)), (3. if self.hot == MIDDLE else 2., (1., 1., 1., 1.))):
                self._stroke(snapshot, circle, width, shade)

    def _arrow(self, snapshot: Gtk.Snapshot, axis: int, hot: bool) -> None:
        self._line(snapshot, [[self.arrows.center, self.arrows.tip((axis,))]], 4.5 if hot else 2.5, COLORS[axis])
        (x0, y0), (x, y) = self.look.project(self.arrows.center), self.look.project(self.arrows.tip((axis,)))
        away = math.dist((x0, y0), (x, y)) or 1.
        dx, dy, size = (x - x0) / away, (y - y0) / away, 8. if hot else 6.5
        head = Gsk.PathBuilder()
        head.move_to(x + dx * 2 * size, y + dy * 2 * size)
        head.line_to(x - dy * size, y + dx * size)
        head.line_to(x + dy * size, y - dx * size)
        head.close()
        self._fill(snapshot, head.to_path(), (*COLORS[axis], 1.), 2.)

    def _square(self, snapshot: Gtk.Snapshot, handle: Handle, hot: bool) -> None:
        path = Gsk.PathBuilder()
        corners = [self.look.project(corner) for corner in self.arrows.square(handle)]
        path.move_to(*corners[0])
        for corner in corners[1:]:
            path.line_to(*corner)
        path.close()
        self._fill(snapshot, path.to_path(), (*ACROSS[handle], 1. if hot else .8), 3. if hot else 1.5)

    def _fill(self, snapshot: Gtk.Snapshot, path: Gsk.Path, shade, halo: float) -> None:
        self._stroke(snapshot, path, halo, HALO)
        snapshot.append_fill(path, Gsk.FillRule.WINDING, rgba(shade))


class RingsDrawn(_Drawn):
    def __init__(self):
        super().__init__()
        self.center, self.rings, self.hot, self.twist = (0., 0., 0.), (), None, None

    def show(self, look: Optional[Look], center: Vector = (0., 0., 0.), rings: Sequence[Ring] = (), hot: Optional[int] = None,
             twist: Optional[Twist] = None) -> None:
        self.look, self.center, self.rings, self.hot, self.twist = look, center, rings, hot, twist
        self.queue_draw()

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        if not self.look:
            return
        if self.twist:
            self._ring(snapshot, self.twist.number, self.twist.ring, True)
            for end, width in ((self.twist.held, 1.5), (self.twist.holds, 2.5)):
                self._line(snapshot, [[self.center, end]], width, COLORS[self.twist.number])
            if self.look.ahead(self.twist.holds):
                self._knob(snapshot, self.look.project(self.twist.holds), COLORS[self.twist.number])
            return
        for number, ring in enumerate(self.rings):
            self._ring(snapshot, number, ring, number == self.hot)

    def _ring(self, snapshot: Gtk.Snapshot, number: int, ring: Ring, hot: bool) -> None:
        halves = {True: [], False: []}
        for a, b in zip(ring, ring[1:]):
            halves[in_front(self.look, self.center, a)].append([a, b])
        self._line(snapshot, halves[False], 1.5 if not hot else 2.5, COLORS[number], .45)
        self._line(snapshot, halves[True], 2.5 if not hot else 4.5, COLORS[number])

    def _knob(self, snapshot: Gtk.Snapshot, place, color) -> None:
        for radius, shade in ((8, HALO), (6, (*color, 1.))):
            snapshot.append_fill(self._circle(place, radius), Gsk.FillRule.WINDING, rgba(shade))
