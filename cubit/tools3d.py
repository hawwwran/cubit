"""The tools of the 3D viewer: measuring and cutting. They stand between the view, which
knows what the pointer does, and the marks drawn over it."""

from __future__ import annotations

import itertools
import math
from typing import List, NamedTuple, Optional, Tuple

from gi.repository import Adw, Gtk

from . import picking
from .i18n import _, number
from .marks import HANDLE, Mark, Marks, radius_ends
from .scene import Hit, Lit, Look
from .shapes import Cut, Flat, Measure, Point, Round, Shape, Shapes, Tube, Vector, add, between, cross, dot, size_of, unit

KINDS = {"length": _("Length"), "diameter": _("Diameter"), "radius": _("Radius"), "area": _("Area"), "distance": _("Distance"), "angle": _("Angle")}
AXES = {"X": (1., 0., 0.), "Y": (0., 1., 0.), "Z": (0., 0., 1.)}


def written(measure: Measure) -> str:
    if measure.kind == "angle":
        return number(measure.value, 1) + "°"
    if measure.kind == "area":
        return number(measure.value / 100) + " cm²" if measure.value >= 1000 else number(measure.value) + " mm²"
    return {"diameter": "Ø ", "radius": "R "}.get(measure.kind, "") + number(measure.value) + " mm"


class Picked(NamedTuple):
    shape: Shape
    on_cut: bool


class Plane:
    """Where the cut goes: a direction, how far along it, and which half stays."""

    def __init__(self, shapes: Shapes, along: Vector, facing: int, at: Optional[Vector] = None):
        self.along, self.facing = along, facing
        corners = list(itertools.product(*zip(shapes.model.low, shapes.model.high)))
        reach = [dot(c, along) for c in corners]
        self.start, self.length = min(reach), max(reach) - min(reach)
        self.position = dot(at, along) - self.start if at else self.length / 2
        self._corners, self._margin = corners, .06 * shapes.size

    def cut(self, shapes: Shapes) -> Cut:
        normal = tuple(c * self.facing for c in self.along)
        return Cut(shapes, normal, (self.start + self.position) * self.facing)

    def frame(self, cut: Cut) -> List[Vector]:
        """Around the whole model, so that it stays where it is while the plane moves."""
        a, b = [dot(c, cut.right) for c in self._corners], [dot(c, cut.up) for c in self._corners]
        sides = (min(a) - self._margin, max(a) + self._margin), (min(b) - self._margin, max(b) + self._margin)
        middle = tuple(c * (self.start + self.position) for c in self.along)
        return [add(add(middle, cut.right, sides[0][i]), cut.up, sides[1][j]) for i, j in ((0, 0), (1, 0), (1, 1), (0, 1))]


class Tools(Gtk.Box):
    """The panel at the bottom of the viewer, and all that the tools remember."""

    def __init__(self, view):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6, visible=False, css_classes=["tools"])
        self.view, self.marks = view, Marks()
        self.shapes: Optional[Shapes] = None
        self.plane: Optional[Plane] = None
        self.sliced: Optional[Cut] = None
        self.picks: List[Picked] = []  # one, or two with a distance between them
        self.done: List[Tuple[Picked, ...]] = []
        self.pointed: Optional[Picked] = None
        self.round: Optional[Tuple[Vector, Vector]] = None  # axis and place of the round part the cut follows
        self._pulled: Optional[Tuple[float, float, float]] = None  # where the handle was taken, and the position then
        self._silent = False
        self.measure = Gtk.ToggleButton(child=Adw.ButtonContent(icon_name="cubit-ruler-symbolic", label=_("Measure")), tooltip_text=_("Reading the shapes"), sensitive=False, focus_on_click=False)
        self.cutting = Gtk.ToggleButton(child=Adw.ButtonContent(icon_name="cubit-cut-symbolic", label=_("Cut")), tooltip_text=_("Reading the shapes"), sensitive=False, focus_on_click=False)
        self.measure.connect("toggled", self._measure_toggled)
        self.cutting.connect("toggled", self._cutting_toggled)
        self.append(self._measure_row())
        self.append(self._cut_row())

    def _measure_row(self) -> Gtk.Widget:
        self.row = Gtk.Box(spacing=8)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        self.said = Gtk.Label(xalign=0, wrap=True, css_classes=["heading"])
        self.more = Gtk.Label(xalign=0, wrap=True, css_classes=["caption", "dim-label"])
        words.append(self.said)
        words.append(self.more)
        self.clear = Gtk.Button(icon_name="edit-clear-all-symbolic", tooltip_text=_("Remove the measurements"), css_classes=["flat"],
                                valign=Gtk.Align.CENTER, focus_on_click=False)
        self.clear.connect("clicked", lambda *_a: self.forget())
        self.row.append(words)
        self.row.append(self.clear)
        return self.row

    def _cut_row(self) -> Gtk.Widget:
        self.cut_row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        top, ways = Gtk.Box(spacing=6), Gtk.Box(css_classes=["linked"], hexpand=True)
        self.ways = {}
        for name, along in AXES.items():
            button = Gtk.ToggleButton(label=name, tooltip_text=_("Cut across {axis}").format(axis=name), focus_on_click=False)
            button.connect("toggled", lambda b, a=along: b.get_active() and not self._silent and self._across(a))
            self.ways[name] = button
        self.by_face = Gtk.ToggleButton(label=_("By a face"), focus_on_click=False)
        self.by_face.connect("toggled", self._by_face_toggled)
        for button in (*self.ways.values(), self.by_face):
            if button is not self.ways["X"]:
                button.set_group(self.ways["X"])
            ways.append(button)
        self.turn = Gtk.Button(icon_name="object-rotate-right-symbolic", tooltip_text=_("Cut lengthwise or across"), focus_on_click=False)
        self.turn.connect("clicked", lambda *_a: self._turn_round())
        self.flip = Gtk.Button(icon_name="object-flip-horizontal-symbolic", tooltip_text=_("Show the other half"), focus_on_click=False)
        self.flip.connect("clicked", lambda *_a: self._flip())
        self.place = Gtk.Adjustment(step_increment=.1, page_increment=1)
        self.place.connect("value-changed", self._placed)
        spin = Gtk.SpinButton(adjustment=self.place, digits=1, climb_rate=.5, width_chars=5, tooltip_text=_("Position of the cut (mm)"))
        slider = Gtk.Scale(adjustment=self.place, draw_value=False, hexpand=True)
        slider.update_property([Gtk.AccessibleProperty.LABEL], [_("Position of the cut (mm)")])
        for widget in (ways, self.turn, self.flip):
            top.append(widget)
        bottom = Gtk.Box(spacing=6)
        bottom.append(slider)
        bottom.append(spin)
        self.pick_hint = Gtk.Label(label=_("Click a flat face to cut along it, or a round part to cut across it"), wrap=True, xalign=0,
                                   css_classes=["caption", "dim-label"])
        for widget in (top, bottom, self.pick_hint):
            self.cut_row.append(widget)
        return self.cut_row

    # --- the life of it
    def ready(self, shapes: Shapes) -> None:
        self.shapes = shapes
        for button, tip in ((self.measure, _("Sizes, distances and angles (M)")), (self.cutting, _("See inside (C)"))):
            button.set_sensitive(True)
            button.set_tooltip_text(tip)

    def close(self) -> None:
        """Lets go of the model, see ModelPage."""
        self.shapes = self.plane = self.sliced = self.pointed = None
        self.picks, self.done, self.marks.marks = [], [], ()
        for button in (self.measure, self.cutting):
            button.set_sensitive(False)

    @property
    def picking(self) -> bool:
        return self.cutting.get_active() and self.by_face.get_active()

    @property
    def pointing(self) -> bool:
        return bool(self.shapes) and (self.measure.get_active() or self.picking)

    def cancel(self) -> bool:
        """Takes one step back; False when there is none."""
        if self.picking:
            self._show_way()
        elif self.picks or self.done:
            self.forget()
        elif self.measure.get_active():
            self.measure.set_active(False)
        elif self.cutting.get_active():
            self.cutting.set_active(False)
        else:
            return False
        self.refresh()
        return True

    def _measure_toggled(self, *_args) -> None:
        if not self.measure.get_active():
            self.picks, self.done, self.pointed = [], [], None
        self.refresh()

    def _cutting_toggled(self, *_args) -> None:
        if not self.shapes:
            return
        if self.cutting.get_active():
            toward = self.view.camera.look(1, 1).toward
            name = max(AXES, key=lambda n: abs(dot(AXES[n], toward)) * (.8 if n == "Z" else 1))  # upright, unless seen from above
            self.ways[name].set_active(False)
            self.ways[name].set_active(True)
        else:
            self.plane = None
            self._slice()

    # --- cutting
    def _across(self, along: Vector, at: Optional[Vector] = None, round_part: Optional[Tuple[Vector, Vector]] = None) -> None:
        facing = 1 if dot(along, self.view.camera.look(1, 1).toward) >= 0 else -1  # what is in front goes away
        self.plane, self.round = Plane(self.shapes, along, facing, at), round_part
        self._silent = True
        self.place.configure(self.plane.position, 0, self.plane.length, .1, max(.1, self.plane.length / 20), 0)
        self._silent = False
        self._show_way()
        self._slice()

    def _by_face_toggled(self, *_args) -> None:
        self.pointed = None
        self.refresh()

    def _follow(self, shape: Shape) -> None:
        """Cuts by the face that was clicked: along a flat one, across a round one."""
        if isinstance(shape, Flat):
            along = shape.normal if max(shape.normal, key=abs) > 0 else tuple(-c for c in shape.normal)
            self._across(along)
        elif isinstance(shape, (Tube, Round)):
            axis = shape.axis if max(shape.axis, key=abs) > 0 else tuple(-c for c in shape.axis)
            place = add(shape.center, axis, dot(add(shape.at, shape.center, -1), axis))
            self._across(axis, place, (axis, place))

    def _show_way(self) -> None:
        """Marks the axis the cut goes across, if it is one of the three, and ends the picking of a face."""
        self._silent = True
        self.by_face.set_active(False)
        for name, button in self.ways.items():
            button.set_active(abs(dot(AXES[name], self.plane.along)) > .99999)
        self._silent = False

    def _turn_round(self) -> None:
        axis, place = self.round
        if abs(dot(axis, self.plane.along)) > .9:
            side = cross(axis, cross(self.view.camera.look(1, 1).toward, axis))
            side = unit(side) if math.hypot(*side) > .05 else unit(cross(axis, (0., 0., 1.) if abs(axis[2]) < .9 else (1., 0., 0.)))
            self._across(side, place, self.round)
        else:
            self._across(axis, place, self.round)

    def _flip(self) -> None:
        self.plane.facing = -self.plane.facing
        self._slice()

    def _placed(self, *_args) -> None:
        if self.plane and not self._silent:
            self.plane.position = self.place.get_value()
            self._slice()

    def step(self, millimetres: float) -> bool:
        if self.plane:
            self.place.set_value(self.place.get_value() + millimetres)
        return bool(self.plane)

    def _slice(self) -> None:
        self.sliced = self.plane.cut(self.shapes) if self.plane else None
        # What was measured on the last cut is not there any more.
        self.done = [picks for picks in self.done if not any(p.on_cut for p in picks)]
        if any(p.on_cut for p in self.picks):
            self.picks = []
        self.pointed = None
        self.view.show_cut(self.sliced, self.plane.frame(self.sliced) if self.sliced else ())
        self.refresh()

    # --- the pointer
    def _under(self, x: float, y: float) -> Optional[Picked]:
        hit: Optional[Hit] = self.view.hit(x, y)
        if not hit:
            return None
        shape = picking.under(self.shapes, self.sliced, self.view.look(), hit, self.picking)
        return Picked(shape, hit.region is not None)

    def point(self, x: float, y: float) -> None:
        if self.pointing:
            self.pointed = self._under(x, y)
            self.refresh()

    def leave(self) -> None:
        if self.pointed:
            self.pointed = None
            self.refresh()

    def click(self, x: float, y: float) -> None:
        if not self.pointing:
            return
        found = self._under(x, y)
        if self.picking:
            if found:
                self._follow(found.shape)
            return
        if len(self.picks) == 2 or not found:
            self._keep()
        if found:
            if self.picks and self._same(self.picks[0].shape, found.shape):
                self._keep()
            else:
                self.picks.append(found)
        self.refresh()

    @staticmethod
    def _same(one: Shape, two: Shape) -> bool:
        if isinstance(one, (Flat, Tube)):  # pointed at in another place, but still the same face
            return type(one) is type(two) and one._replace(at=two.at) == two
        return one == two

    def _keep(self) -> None:
        if len(self.picks) == 2 or self.picks and size_of(self.picks[0].shape).kind:
            self.done.append(tuple(self.picks))
        self.picks = []

    def forget(self) -> None:
        self.picks, self.done = [], []
        self.refresh()

    def undo(self) -> None:
        if self.picks:
            self.picks.pop()
        elif self.done:
            self.done.pop()
        self.refresh()

    # --- the handle
    def _handle(self, look: Look) -> Optional[Tuple[Tuple[float, float], Tuple[float, float], float]]:
        """Its place, the direction it moves in, and pixels per millimetre."""
        if not self.plane:
            return None
        corners = self.plane.frame(self.sliced)
        middle = tuple((a + b) / 2 for a, b in zip(corners[2], corners[3]))
        if not look.ahead(middle):
            return None
        x, y = look.project(middle)
        step = 20 * look.pixel(middle)
        x2, y2 = look.project(add(middle, self.plane.along, step))
        away = math.hypot(x2 - x, y2 - y)
        if away < 5:  # seen from the front: up is away from the viewer
            return (x, y), (0., 1. if dot(self.plane.along, look.toward) > 0 else -1.), 1 / look.pixel(middle)
        return (x, y), ((x2 - x) / away, (y2 - y) / away), away / step

    def over_handle(self, x: float, y: float) -> bool:
        handle = self._handle(self.view.look()) if self.plane else None
        return bool(handle) and math.dist(handle[0], (x, y)) < HANDLE + 6

    def grab(self, x: float, y: float) -> bool:
        if not self.over_handle(x, y):
            return False
        handle = self._handle(self.view.look())
        self._pulled = handle[1][0] / handle[2], handle[1][1] / handle[2], self.plane.position
        return True

    def pull(self, dx: float, dy: float) -> None:
        self.place.set_value(self._pulled[2] + dx * self._pulled[0] + dy * self._pulled[1])

    # --- showing it
    def refresh(self) -> None:
        """After anything changed, the camera included."""
        measuring, cutting = self.measure.get_active(), self.cutting.get_active()
        self.set_visible(measuring or cutting)
        self.row.set_visible(measuring and not self.picking)
        self.cut_row.set_visible(cutting)
        self.pick_hint.set_visible(self.picking)
        self.turn.set_visible(self.round is not None)
        look = self.view.look()
        if not look:
            return
        lit: List[Lit] = []
        marks = [self._mark(picks, look, lit, True) for picks in self.done]
        if self.picks:
            marks.append(self._mark(tuple(self.picks), look, lit, True))
        pointed = self.pointed
        known = [p.shape for p in self.picks] + [picks[0].shape for picks in self.done if len(picks) == 1]
        if pointed and not any(self._same(shape, pointed.shape) for shape in known):
            marks.append(self._mark((pointed,), look, lit, False))
        handle = self._handle(look)
        self.marks.show(look, marks, handle and handle[:2])
        self.view.light(lit)
        if measuring:
            self._tell()

    def _mark(self, picks: Tuple[Picked, ...], look: Look, lit: List[Lit], strong: bool) -> Mark:
        shapes = tuple(p.shape for p in picks)
        for shape in shapes:
            if isinstance(shape, (Flat, Tube)):
                lit.append(Lit(shape.triangles, shape.outlines if isinstance(shape, Flat) else (), (1., .56, .16, .72 if strong else .5)))
        if len(shapes) == 2:
            measure = between(*shapes)
            return Mark(shapes, measure.ends, written(measure), None)
        measure, shape = size_of(shapes[0]), shapes[0]
        if self.picking:
            return Mark(shapes, (), "", None, strong)
        if isinstance(shape, (Round, Tube)):
            ends = radius_ends(shape, look)
            return Mark(shapes, ends, written(measure), None if strong else shape.at, strong)
        return Mark(shapes, (), written(measure) if measure.kind else "", shape.at, strong)

    def _tell(self) -> None:
        self.clear.set_visible(bool(self.picks or self.done))
        shapes = [p.shape for p in self.picks] or ([self.pointed.shape] if self.pointed else [])
        if not shapes:
            self.said.set_label(_("Point at an edge, a face or a round part"))
            self.more.set_label(_("Click it, then another one for the distance between them"))
            return
        measure = between(*shapes) if len(shapes) == 2 else size_of(shapes[0])
        self.said.set_label(f"{KINDS[measure.kind]} {written(measure).lstrip('ØR ')}" if measure.kind else _("Point"))
        if len(shapes) == 2 and measure.kind == "distance" and all(isinstance(s, (Point, Round)) for s in shapes):
            sides = (abs(a - b) for a, b in zip(*measure.ends))
            self.more.set_label("   ".join(f"{name} {number(side)}" for name, side in zip(AXES, sides)))
        elif len(shapes) == 2:
            self.more.set_label("")
        else:
            self.more.set_label(_("Click something else for the distance") if self.picks else _("Click it, then another one for the distance between them"))
