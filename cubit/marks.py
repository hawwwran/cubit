"""Draws over the model: what is pointed at, the measurements with their numbers, and the
handle that moves the cut."""

from __future__ import annotations

import math
from typing import List, NamedTuple, Optional, Sequence, Tuple, Union

from gi.repository import Gdk, Graphene, Gsk, Gtk

from .scene import Look
from .shapes import Curve, Line, Point, Round, Shape, Tube, Vector, across, add, cross, dot, unit

COLOR, HALO, DARK = (.85, .29, .05, 1.), (1., 1., 1., .85), (.10, .13, .14, .92)
QUIET = (1., 1., 1., .95), (.10, .13, .14, .45)
HANDLE = 15  # pixels, the radius


class Mark(NamedTuple):
    shapes: Tuple[Shape, ...]
    ends: Tuple[Vector, ...]  # of a dimension line
    text: str
    at: Optional[Vector]  # of the text; None for the middle of the line
    strong: Optional[bool] = True  # None for a thin line
    quiet: bool = False  # something else to choose, not what is chosen
    owner: object = None  # what it shows, for whoever finds its label


def rgba(color: Tuple[float, ...]) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    rgba.red, rgba.green, rgba.blue, rgba.alpha = color
    return rgba


def _ring(center: Vector, axis: Vector, radius: float) -> List[Vector]:
    right, up = across(axis)
    return [add(add(center, right, radius * math.cos(a)), up, radius * math.sin(a)) for a in (math.tau * i / 72 for i in range(73))]


def radius_ends(shape: Shape, look: Look) -> Tuple[Vector, ...]:
    """The line that shows a diameter or a radius."""
    center = _level(shape)
    if not shape.whole:
        return center, shape.at
    # Level with the screen, where the circle looks widest.
    side = cross(shape.axis, look.toward)
    side = unit(side) if math.hypot(*side) > .05 else unit(add(look.right, shape.axis, -dot(look.right, shape.axis)))
    return add(center, side, -shape.radius), add(center, side, shape.radius)


def _level(shape: Shape) -> Vector:
    """The point of the axis beside the place pointed at."""
    if isinstance(shape, Tube):
        return add(shape.center, shape.axis, dot(add(shape.at, shape.center, -1), shape.axis))
    return shape.center


def covers(box: Tuple[float, float, float, float], x: float, y: float) -> bool:
    return box[0] <= x <= box[0] + box[2] and box[1] <= y <= box[1] + box[3]


class Sheet:
    """Stands in for a Look when the places are already where they are drawn: (x, y, 0) in pixels of the widget."""
    @staticmethod
    def ahead(_place: Vector) -> bool:
        return True

    @staticmethod
    def project(place: Vector) -> Tuple[float, float]:
        return place[0], place[1]

    @staticmethod
    def line(places: Sequence[Vector]) -> List[List[Tuple[float, float]]]:
        return [[place[:2] for place in places]]


class Marks(Gtk.Widget):
    def __init__(self):
        super().__init__(can_target=False, overflow=Gtk.Overflow.HIDDEN)
        self.look: Union[Look, Sheet, None] = None
        self.marks: Sequence[Mark] = ()
        self._labels: List[Tuple[Tuple[float, float, float, float], Mark]] = []  # where they were drawn
        self.handle: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None  # its place and the direction it moves in

    def show(self, look: Union[Look, Sheet], marks: Sequence[Mark], handle) -> None:
        self.look, self.marks, self.handle = look, marks, handle
        self.queue_draw()

    def label_at(self, x: float, y: float) -> Optional[Tuple[Tuple[float, float, float, float], Mark]]:
        """The label drawn there: x, y, width, height, and its mark."""
        return next((label for label in self._labels if covers(label[0], x, y)), None)

    def labelled(self, x: float, y: float) -> Optional[Mark]:
        label = self.label_at(x, y)
        return label and label[1]

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        self.draw(snapshot, self.get_width(), self.get_height())

    def draw(self, snapshot: Gtk.Snapshot, width: float, height: float) -> None:
        if not self.look:
            return
        for mark in self.marks:
            for shape in mark.shapes:
                self._shape(snapshot, shape, 1.2 if mark.strong is None else 3. if mark.strong else 2., QUIET if mark.quiet else (COLOR, HALO))
            if len(mark.ends) == 2:
                self._line(snapshot, mark.ends, 1.5)
                for end in filter(self.look.ahead, mark.ends):
                    self._dot(snapshot, self.look.project(end), 3)
        if self.handle:
            self._handle(snapshot, *self.handle)
        taken = self._labels = []
        for mark in reversed(self.marks):  # the newest one keeps its place
            if mark.text and any(map(self.look.ahead, mark.ends if mark.at is None else (mark.at,))):
                if mark.at is None:
                    (x1, y1), (x2, y2) = map(self.look.project, mark.ends)
                    place = (x1 + x2) / 2, (y1 + y2) / 2
                else:
                    place = self.look.project(mark.at)
                self._label(snapshot, mark, place, taken, width, height)

    def _shape(self, snapshot: Gtk.Snapshot, shape: Shape, width: float, colors=(COLOR, HALO)) -> None:
        if isinstance(shape, (Line, Curve)):
            self._line(snapshot, shape.points, width, colors)
        elif isinstance(shape, Round):
            self._line(snapshot, _ring(shape.center, shape.axis, shape.radius) if shape.whole else shape.points, width)
        elif isinstance(shape, Tube) and shape.whole:
            self._line(snapshot, _ring(_level(shape), shape.axis, shape.radius), width)
        elif isinstance(shape, Point) and self.look.ahead(shape.at):
            self._dot(snapshot, self.look.project(shape.at), 5, colors)

    def _line(self, snapshot: Gtk.Snapshot, points: Sequence[Vector], width: float, colors=(COLOR, HALO)) -> None:
        path = Gsk.PathBuilder()
        for part in self.look.line(points):
            path.move_to(*part[0])
            for place in part[1:]:
                path.line_to(*place)
        path = path.to_path()
        for extra, color in ((2.5, colors[1]), (0, colors[0])):
            stroke = Gsk.Stroke.new(width + extra)
            stroke.set_line_cap(Gsk.LineCap.ROUND)
            stroke.set_line_join(Gsk.LineJoin.ROUND)
            snapshot.append_stroke(path, stroke, rgba(color))

    def _dot(self, snapshot: Gtk.Snapshot, place: Tuple[float, float], radius: float, colors=(COLOR, HALO)) -> None:
        for size, color in ((radius + 1.5, colors[1]), (radius, colors[0])):
            path = Gsk.PathBuilder()
            path.add_circle(Graphene.Point().init(*place), size)
            snapshot.append_fill(path.to_path(), Gsk.FillRule.WINDING, rgba(color))

    def _label(self, snapshot: Gtk.Snapshot, mark: Mark, place: Tuple[float, float], taken: List, room: float, down: float) -> None:
        """`room` and `down`: how wide and high it is there."""
        layout = self.create_pango_layout(None)
        layout.set_markup(f"<b>{mark.text}</b>")
        width, height = layout.get_pixel_size()
        wide, high = width + 18, height + 8
        x = max(4, min(room - wide - 4, place[0] - wide / 2))
        y = max(4, min(down - high - 4, place[1] - high - 12))
        while any(x < tx + tw and tx < x + wide and y < ty + th and ty < y + high for (tx, ty, tw, th), _mark in taken) and y < down:
            y += high + 3
        taken.append(((x, y, wide, high), mark))
        box = Gsk.RoundedRect()
        box.init_from_rect(Graphene.Rect().init(x, y, wide, high), high / 2)
        snapshot.push_rounded_clip(box)
        snapshot.append_color(rgba(DARK), box.bounds)
        snapshot.pop()
        snapshot.save()
        snapshot.translate(Graphene.Point().init(x + 9, y + 4))
        snapshot.append_layout(layout, rgba((1, 1, 1, 1)))
        snapshot.restore()

    def _handle(self, snapshot: Gtk.Snapshot, place: Tuple[float, float], direction: Tuple[float, float]) -> None:
        """A knob with two arrows."""
        for radius, color in ((HANDLE + 2, HALO), (HANDLE, (.06, .48, .45, 1.))):
            path = Gsk.PathBuilder()
            path.add_circle(Graphene.Point().init(*place), radius)
            snapshot.append_fill(path.to_path(), Gsk.FillRule.WINDING, rgba(color))
        dx, dy = direction
        path = Gsk.PathBuilder()
        path.move_to(place[0] - dx * 9, place[1] - dy * 9)
        path.line_to(place[0] + dx * 9, place[1] + dy * 9)
        for way in (1, -1):
            tip = place[0] + way * dx * 10, place[1] + way * dy * 10
            path.move_to(tip[0] - way * dx * 5 - dy * 5, tip[1] - way * dy * 5 + dx * 5)
            path.line_to(*tip)
            path.line_to(tip[0] - way * dx * 5 + dy * 5, tip[1] - way * dy * 5 - dx * 5)
        stroke = Gsk.Stroke.new(2.2)
        stroke.set_line_cap(Gsk.LineCap.ROUND)
        snapshot.append_stroke(path.to_path(), stroke, rgba((1, 1, 1, 1)))
