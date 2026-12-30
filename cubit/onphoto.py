"""The gallery's tool that measures on a photo with a cube in it: distances on what the cube
stands on, and heights above it."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

from gi.repository import Gtk

from .gallery import Tool
from .i18n import _, number
from .marks import Mark, Marks
from .placing import Camera, Shot, Spot, View
from .scene import Look
from .shapes import Point, Vector, add
from .zero import Zero, labelled

NEAR = 14  # pixels, to take hold of an end
READING = 1.5  # pixels on the screen: how exactly a person points


class Measured(NamedTuple):
    upright: bool
    spots: Tuple[Spot, ...]  # in pixels of the photo; one while the other end is being chosen
    zero: str  # the cube on whose surface it was measured

    def ends(self, camera: Camera) -> Optional[Tuple[Vector, ...]]:
        """In the world; None when a spot shows nothing of what is measured."""
        first = camera.ground(self.spots[0])
        if first is None or len(self.spots) == 1:
            return first and (first,)
        if self.upright:
            height = camera.height(first, self.spots[1])
            return None if height is None else (first, add(first, (0., 0., height)))
        second = camera.ground(self.spots[1])
        return second and (first, second)

    def size(self, camera: Camera, read: Callable[[Spot], Spot] = lambda spot: spot) -> Optional[float]:
        ends = self._replace(spots=tuple(map(read, self.spots))).ends(camera)
        return math.dist(*ends) if ends and len(ends) == 2 else None


def written(size: float, sure: float) -> str:
    """No more digits than the measurement has."""
    places = 1 if sure < 1 else 0
    return f"{number(size, places)} ± {number(max(sure, .1), places)} mm"


class PhotoMeasure(Tool):
    alone = True

    def __init__(self, zero: Zero):
        super().__init__("cubit-ruler-symbolic", _("Measure"), _("Distances and heights on the photo (M)"))
        self.marks = Marks()
        self.zero = zero
        zero.changed.append(self.refresh)
        self.done: Dict[Path, List[Tuple[Measured, float]]] = {}  # with how exact it is
        self.start: Optional[Spot] = None
        self._over: Optional[Spot] = None
        self._photo: Optional[Path] = None  # the one these belong to
        self._held: Optional[Tuple[int, int, Spot]] = None  # measurement, its end, and where that was

        self.along = Gtk.ToggleButton(label=_("Distance"), active=True, focus_on_click=False)
        self.upright = Gtk.ToggleButton(label=_("Height"), group=self.along, focus_on_click=False)
        self.upright.connect("toggled", self._way_changed)
        ways = Gtk.Box(css_classes=["linked"], valign=Gtk.Align.CENTER)
        ways.append(self.along)
        ways.append(self.upright)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        self.said = Gtk.Label(xalign=0, wrap=True, css_classes=["heading"])
        self.more = Gtk.Label(xalign=0, wrap=True, css_classes=["caption", "dim-label"])
        words.append(self.said)
        words.append(self.more)
        self.clear = Gtk.Button(icon_name="edit-clear-all-symbolic", tooltip_text=_("Remove the measurements"), css_classes=["flat"],
                                valign=Gtk.Align.CENTER, focus_on_click=False)
        self.clear.connect("clicked", lambda *_a: self._forget())
        top = Gtk.Box(spacing=10)
        for widget in (ways, words, self.clear):
            top.append(widget)
        self.row.append(top)

    # --- the photo
    @property
    def shot(self) -> Optional[Shot]:
        return self.zero.shot(self.page.photo) if self.page else None

    @property
    def _here(self) -> List[Tuple[Measured, float]]:
        return self.done.setdefault(self.page.photo, [])

    def _measured(self, *spots: Spot) -> Measured:
        return Measured(self.upright.get_active(), spots, self.zero.cube(self.page.photo))

    def _camera(self, measured: Measured) -> Camera:
        return self.shot.on(measured.zero).camera

    def _spot(self, x: float, y: float) -> Optional[Spot]:
        """The pixel of the photo at a place in the widget."""
        frame = self.page.canvas.frame()
        if not frame or not self.shot or not self.shot.camera:
            return None
        scale = frame[2] / self.shot.camera.size[0]
        spot = (x - frame[0]) / scale - .5, (y - frame[1]) / scale - .5
        return spot if all(-.5 <= p < size - .5 for p, size in zip(spot, self.shot.camera.size)) else None

    # --- the pointer
    def hover(self, x: float, y: float) -> None:
        self._over = self._spot(x, y)
        self.refresh()

    def leave(self) -> None:
        self._over = None
        self.refresh()

    def click(self, x: float, y: float) -> None:
        spot = self._spot(x, y)
        if not spot:
            return
        other = labelled(self.marks, x, y)
        if other:
            self.start = None
            self.zero.choose(self.page.photo, other)
            return
        measured = self._measured(*((self.start, spot) if self.start else (spot,)))
        if not measured.ends(self._camera(measured)):
            return
        if self.start and math.dist(self.start, spot) * self.page.canvas.frame()[2] / self.shot.camera.size[0] < 4:
            return  # the second click of two quick ones
        if self.start:
            self._here.append((measured, self._sure(measured)))
            self.start = None
        else:
            self.start = spot
        self.refresh()

    def grab(self, x: float, y: float) -> bool:
        frame, shot = self.page.canvas.frame(), self.shot
        if not frame or not shot or not shot.camera:
            return False
        scale, near = frame[2] / shot.camera.size[0], []
        for i, (measured, _sure) in enumerate(self._here):
            for end, spot in enumerate(self._drawn(measured)):
                away = math.dist((x, y), (frame[0] + (spot[0] + .5) * scale, frame[1] + (spot[1] + .5) * scale))
                if away <= NEAR:
                    near.append((away, i, end, spot))
        self._held = min(near)[1:] if near else None
        return bool(near)

    def _drawn(self, measured: Measured) -> Tuple[Spot, ...]:
        """Where its ends are seen: the top of a height is over its foot, not where it was clicked."""
        camera = self._camera(measured)
        ends = measured.ends(camera)
        return tuple(camera.spot(end) for end in ends) if ends else measured.spots

    def pull(self, dx: float, dy: float) -> None:
        if not self._held:
            return
        index, end, was = self._held
        scale = self.page.canvas.frame()[2] / self.shot.camera.size[0]
        measured = self._here[index][0]
        spots = list(measured.spots)
        spots[end] = was[0] + dx / scale, was[1] + dy / scale
        measured = measured._replace(spots=tuple(spots))
        if measured.ends(self._camera(measured)):
            self._here[index] = measured, self._sure(measured)
            self.refresh()

    def _sure(self, measured: Measured) -> float:
        scale = self.page.canvas.frame()[2] / self.shot.camera.size[0]
        return self.shot.on(measured.zero).give_or_take(measured.size, READING / scale)

    # --- one step back
    def key(self, name: str) -> bool:
        if name == "m":
            self.button.set_active(not self.active)
        elif name in ("BackSpace", "Delete") and self.active:
            if self.start:
                self.start = None
            elif self._here:
                self._here.pop()
                self._held = None
            self.refresh()
        else:
            return False
        return True

    def cancel(self) -> bool:
        if self.start:
            self.start = None
            self.refresh()
        else:
            self.button.set_active(False)
        return True

    def _way_changed(self, *_args) -> None:
        self.start = None
        self.refresh()

    def _forget(self) -> None:
        self.start = None
        self._here.clear()
        self.refresh()

    # --- showing it
    def refresh(self) -> None:
        if not self.page:
            return
        if self.marks.get_parent() is None:
            self.page.add_layer(self.marks)
        if self._photo != self.page.photo:
            self._photo, self.start, self._over, self._held = self.page.photo, None, None, None
        if self.active:
            self.zero.ask(self.page.photo)
        frame, shot = self.page.canvas.frame(), self.shot
        works = self.active and frame and shot and shot.camera
        self.marks.set_visible(bool(works))
        self._tell(shot)
        if not works:
            return
        marks = self.zero.marks(self.page.photo) if len(shot.cubes) > 1 else []
        for measured, sure in self._here:
            marks.append(self._mark(measured, sure))
        if self.start:
            measured = self._measured(*((self.start, self._over) if self._over else (self.start,)))
            if not measured.ends(self._camera(measured)):
                measured = measured._replace(spots=(self.start,))
            marks.append(self._mark(measured, None))
        elif self._over and (at := shot.camera.ground(self._over, self.zero.level(self.page.photo))):
            marks.append(Mark((Point(at),), (), "", None, False))
        self.marks.show(self._look(), marks, None)

    def _look(self) -> Look:
        return View(self.shot.camera, self.page.canvas.frame(), (0., 0., 0.), (1., 1., 1.)).look()._replace(near=1.)

    def _mark(self, measured: Measured, sure: Optional[float]) -> Mark:
        camera, level = self._camera(measured), self.shot.cubes[measured.zero].base[2]
        ends, size = tuple(add(end, (0., 0., level)) for end in measured.ends(camera)), measured.size(camera)
        text = "" if not size else written(size, sure) if sure is not None else number(size, 0) + " mm"
        return Mark(tuple(map(Point, ends)), ends if len(ends) == 2 else (), text, None)

    def _tell(self, shot: Optional[Shot]) -> None:
        known = self.zero.known(self.page.photo)
        ready = bool(shot and shot.camera)
        self.along.get_parent().set_visible(ready)
        self.clear.set_visible(ready and bool(self.start or self._here))
        if not known:
            said, more = _("Looking for the cube"), ""
        elif not shot:
            said, more = _("This photo could not be examined"), ""
        elif not ready:
            said, more = _("There is no cube in this photo"), _("It is the cube that gives the scale.")
        elif self.upright.get_active():
            said = _("Now what is right above it") if self.start else _("Click where it stands")
            more = _("The height is measured straight up from the surface the cube stands on.")
        else:
            said = _("Now the other end") if self.start else _("Click one end")
            more = _("Both ends have to be on the surface the cube stands on.")
        if ready and len(shot.cubes) > 1:
            more += " " + _("The label above another cube moves 0 to its bottom.")
        if ready and shot.on(self.zero.cube(self.page.photo)).doubtful:
            more = _("The cube is hard to read in this photo, so take the numbers as rough.")
        self.said.set_label(said)
        self.more.set_label(more)
        self.more.set_visible(bool(more))
