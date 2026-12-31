"""The gallery's tool that measures on photos with a cube in them: distances, heights and angles
between places that another photo shows too, or that lie in the plane of a side of a cube. What is
being measured is kept in measuring.py; here it is shown and clicked."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional, Tuple

from gi.repository import GLib, Gtk

from .beside import Beside
from .gallery import Canvas, Tool, mode
from .i18n import _
from .marks import Mark, Marks, Sheet, covers
from .measuring import NEEDED, Held, Measuring, Taken
from .placing import Spot
from .projects import Project, Size
from .room import Rooms, Side
from .shapes import Line, Point
from .takenlist import KINDS, TakenList, Told, line as told
from .waiting import Waiting
from .widgets import toast
from .zero import Surface, Zero, inside

READING = 1.5  # pixels on the screen: how exactly a person points

STEPS = {"cubes": _("Looking for the cube in the photos"), "details": _("Looking for details that the photos share"),
         "cameras": _("Working out where each photo was taken from")}
OPPOSITE = str.maketrans("+-", "-+")


class PhotoMeasure(Tool):
    alone = True

    def __init__(self, project: Project, rooms: Rooms, zero: Zero, on_write: Callable[[List[Size]], None], listing: TakenList, models=None, begin: Optional[int] = None):
        """`zero` knows whether a photo shows a cube. `on_write` goes to the message being written, with the
        measurements. `listing` is the list of them, which this tool answers for while it is there. `models` is
        the tool with the models over the photos, so that one can measure to them: its `touch`, `seen` and
        `moved`. `begin` is the measurement to show first: its place among those kept in the project."""
        super().__init__(mode("cubit-ruler-symbolic", _("Measure"), _("Distances, heights, angles and areas on the photos (M)")))
        self.project, self._on_write, self._unsaved = project, on_write, 0
        self._zero = zero
        zero.changed.append(lambda: self.page and self.page.touched())
        self.models = models
        if models:
            models.moved.append(self._follow)
        self.it = Measuring(rooms, self.refresh)
        read = self.it.read(project.measurements(), project.path)
        self._begin: Optional[Taken] = read[begin] if begin is not None and begin < len(read) else None
        self.marks, self.surface, self.waiting = Marks(), Surface(), Waiting()
        self.beside = Beside(self._click_beside, lambda step: self.it.turn(self.page.photo, step), self.refresh)
        self.list = listing
        listing.driver = self
        self._photo: Optional[Path] = None
        self._pointed: Optional[Taken] = None  # its row is under the pointer
        self._under: Optional[Side] = None  # the side of a cube under the pointer
        self._aside = None  # a label under the pointer, out of the way: where it was, and its mark
        self._touched: Optional[Spot] = None  # the point of a model that a click would take, in the photo

        self.kinds = {}
        kinds = Gtk.Box(css_classes=["linked"])
        for kind, label in KINDS.items():
            button = self.kinds[kind] = Gtk.ToggleButton(label=label, active=kind == "distance", group=self.kinds.get("distance"), focus_on_click=False)
            button.connect("toggled", lambda b, k=kind: b.get_active() and self.it.measure(k))
            kinds.append(button)
        self.free = Gtk.ToggleButton(label=_("Anywhere"), active=True, focus_on_click=False, tooltip_text=_("Any places that two photos show"))
        self.flat = Gtk.ToggleButton(label=_("On surface"), group=self.free, focus_on_click=False, tooltip_text=_("Places in the plane of a side of a cube, for which one photo is enough"))
        self.flat.connect("toggled", lambda b: self.it.where(b.get_active()))
        places = Gtk.Box(css_classes=["linked"])
        places.append(self.free)
        places.append(self.flat)
        for box in (kinds, places):
            box.set_valign(Gtk.Align.CENTER)
            box.set_halign(Gtk.Align.START)

        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        self.said = Gtk.Label(xalign=0, wrap=True, css_classes=["heading"])
        self.more = Gtk.Label(xalign=0, wrap=True, css_classes=["caption", "dim-label"])
        words.append(self.said)
        words.append(self.more)
        self.agree = Gtk.Button(label=_("It is here"), css_classes=["suggested-action"], valign=Gtk.Align.CENTER, focus_on_click=False)
        self.agree.connect("clicked", lambda *_a: self.it.agree(self._there))
        self.skip = Gtk.Button(label=_("Not seen there"), valign=Gtk.Align.CENTER, focus_on_click=False)
        self.skip.connect("clicked", self._skip)
        line = Gtk.Box(spacing=10, hexpand=True)
        for widget in (words, self.skip, self.agree):
            line.append(widget)
        for widget in (kinds, places, line):
            self.row.append(widget)

    def close(self) -> None:
        super().close()
        self._save()
        self.it.close()

    # --- the pointer
    def _reading(self, canvas: Canvas, photo: Path) -> float:
        return READING * self.it.of(photo).sizes[photo][0] / canvas.frame()[2]

    def _side_at(self, x: float, y: float) -> Optional[Side]:
        photo, frame = self.page.photo, self.page.canvas.frame()
        if not self.it.on_surface or not frame or not self.it.ready(photo):
            return None
        place = self.it.onto(photo, frame)
        return next(((name, side) for name, cube in self.it.of(photo).cubes.get(photo, {}).items() for side in cube.front
                     if inside([place(corner)[:2] for corner in cube.corners[side]], x, y)), None)

    def _on_model(self, x: float, y: float) -> Optional[Tuple[Held, Spot, float]]:
        """The point of a model there: where in the photo it is, and how far from the camera."""
        photo = self.page.photo
        touched = self.models.touch(x, y) if self.models and self.it.ready(photo) else None
        where = touched and self.models.seen(*touched, photo)
        return (Held(*touched), *where) if where and all(0 <= p < 1 for p in where[0]) else None

    def _follow(self) -> None:
        self.it.follow(lambda held, photo: self.models.seen(*held, photo))

    def hover(self, x: float, y: float) -> None:
        photo, canvas = self.page.photo, self.page.canvas
        model = self._on_model(x, y)
        under = self._side_at(x, y) if not self.it.ends and not model else None
        aside = self._aside if self._aside and covers(self._aside[0], x, y) else self.marks.label_at(x, y)
        touched = model and model[1]
        if under != self._under or aside != self._aside or bool(touched) != bool(self._touched):
            self._under, self._aside, self._touched = under, aside, touched
            self.refresh()
        elif touched != self._touched:
            self._touched = touched
            self.marks.show(Sheet(), self._shown(photo, canvas, False), None)
        if self.it.ready(photo) and canvas.frame():
            self.it.hover(photo, model[1] if model else canvas.spot(x, y), self._reading(canvas, photo), *(model[::2] if model else ()))

    def leave(self) -> None:
        self._under = self._aside = self._touched = None
        self.it.hover(self.page.photo, None, 0.)
        self.refresh()

    def click(self, x: float, y: float) -> None:
        photo, canvas = self.page.photo, self.page.canvas
        model = self._on_model(x, y)
        if model:
            self.it.click(photo, model[1], self._reading(canvas, photo), model[0], model[2])
            return
        side = self._side_at(x, y)
        if side and not self.it.ends:
            self.it.choose_surface(photo, (side[0], side[1].translate(OPPOSITE)) if side == self.it.of(photo).surface else side)
            return
        spot = canvas.spot(x, y)
        if spot and self.it.ready(photo):
            self.it.click(photo, spot, self._reading(canvas, photo))

    def _click_beside(self, at: Spot) -> None:
        photo = self.beside.photo
        if photo and self.it.ready(photo):
            self.it.click_beside(photo, at, self._reading(self.beside.canvas, photo))

    @property
    def _there(self) -> Optional[Path]:
        """The photo in which the place is being looked for: the one beside, unless the user went on to another one."""
        end = self.it.pending
        return self.page.photo if end and self.beside.photo == end.first else self.beside.photo

    def _skip(self, *_args) -> None:
        there, first = self._there, self.it.pending.first
        self.it.skip(there)
        if there == self.page.photo:
            self.page.go_to(first)

    # --- the keyboard
    def lacking(self) -> str:
        photo, room = self.page.photo, self.it.room
        return _("There is no cube in this photo") if self._zero.cubeless(photo) and not (room and photo in room.sizes) else ""

    def key(self, name: str) -> bool:
        if name == "m":
            self.press(self.button)
        elif name in ("BackSpace", "Delete") and self.active:
            self.it.back()
        elif name in ("Return", "KP_Enter") and self.active and self.it.finish():
            pass  # an outline is closed
        elif name in ("Return", "KP_Enter") and self.active and self.agree.get_visible():
            self.it.agree(self._there)
        else:
            return False
        return True

    def cancel(self) -> bool:
        if not self.it.cancel():
            self.button.set_active(False)
        return True

    # --- undo
    def state(self):
        return self.it.state()

    def restore(self, state) -> None:
        self.it.restore(state)
        self.button.set_active(True)

    @property
    def unfinished(self) -> bool:
        return self.active and self.it.unfinished

    def step_back(self) -> None:
        self.it.back()

    # --- from one time to the next
    def _keep(self) -> None:
        if not self._unsaved:
            self._unsaved = GLib.timeout_add(700, self._save)

    def _save(self) -> bool:
        if self._unsaved:
            GLib.source_remove(self._unsaved)
            self._unsaved = 0
        self.project.keep_measurements(self.it.write(self.project.path))
        return False

    # --- what the list asks for, see takenlist.Driver
    def _sizes(self, taken: Optional[Taken]) -> List[Size]:
        """As they are told to others: that one, or all."""
        return [size for size in self.it.sizes(self.project.path) if taken is None or self.it.done[size.number - 1] is taken]

    def copy(self, taken: Optional[Taken] = None) -> None:
        if self.page:
            self.list.get_clipboard().set("\n".join(map(told, self._sizes(taken))))
            toast(self.page, _("The measurements are copied") if taken is None else _("The measurement is copied"))

    def send(self, taken: Optional[Taken] = None) -> None:
        if self.page:
            self._on_write(self._sizes(taken))

    def hide(self, taken: Taken, hidden: bool) -> None:
        if self.page:
            self.it.hide(taken, hidden)

    def rename(self, taken: Taken, name: str) -> None:
        if self.page:
            self.it.rename(taken, name)

    def remove(self, taken: Taken) -> None:
        if self.page:
            self.it.remove(taken)

    @property
    def coming(self) -> bool:
        room = self.it.of(self.page.photo)
        return any(not taken.hidden for taken in self.it.done) and (not room or room.known is None or
                   any(not taken.known and not taken.hidden for taken in self.it.done) and bool(self.it.room.known))

    def draw_on(self, snapshot: Gtk.Snapshot, width: float, height: float, scale: float) -> None:
        marks = Marks()
        marks.show(Sheet(), self.it.marks(self.page.photo, (0., 0., width / scale, height / scale), None), None)
        snapshot.save()
        snapshot.scale(scale, scale)
        marks.draw(snapshot, width / scale, height / scale)
        snapshot.restore()

    def point(self, taken: Optional[Taken]) -> None:
        if self.page:
            self._pointed = taken
            self.refresh()

    def locate(self, taken: Taken) -> None:
        """Highlights it, in a photo that shows it; once more and it is like the others again."""
        if not self.page or taken not in self.it.done:
            return
        if not self.active:
            self.button.set_active(True)
        elif taken is self.it.chosen:
            self.it.choose(None)
            return
        self.it.choose(taken)
        if not all(self.page.photo in end.spots for end in taken.ends):
            self.page.go_to(taken.ends[0].first)

    def clear(self) -> None:
        if self.page:
            self.it.forget()
            self.refresh()

    def _show_list(self) -> None:
        if self.list.driver is self:
            self.list.show([Told(taken, taken.name, taken.text, taken.kind, taken.hidden, taken.told, self._means(taken)) for taken in self.it.done],
                           self._highlighted if self.active else None)

    @staticmethod
    def _means(taken: Taken) -> str:
        if not taken.assumed:
            return ""
        return _("Right if the marks are on the same things in both photos") if any(end.guessed for end in taken.ends) else _("Right if its places lie on the surface")

    # --- showing it
    def refresh(self) -> None:
        if not self.page:
            return
        if self.marks.get_parent() is None:
            self.page.add_layer(self.surface)
            self.page.add_layer(self.marks)
            self.page.add_layer(self.waiting)
            self.page.beside(self.beside)
            self.flat.set_active(len(self.page.photos) < 2)
        if self._begin:
            begin, self._begin = self._begin, None
            self.locate(begin)
        self.page.touched()
        photo, canvas = self.page.photo, self.page.canvas
        if self._photo != photo:
            self._photo, self._under, self._aside, self._touched = photo, None, None, None
            self.it.went()
        if self.active or any(not taken.hidden for taken in self.it.done):
            self.it.open(self.page.photos)
        self._keep()
        self._show_list()
        if not self.active:
            self.beside.set_visible(False)
            self.surface.show(None)
            self.waiting.show("")
            self.marks.show(Sheet(), self.it.marks(photo, canvas.frame(), self._highlighted) if self.it.room else (), None)
            return
        other = self.it.other(photo)
        if other:
            self.beside.show(other, _("Photo {number}").format(number=self.page.photos.index(other) + 1), self.it.around(other), len(self.it.others(photo)) > 1)
            self.beside.marks.show(Sheet(), self._shown(other, self.beside.canvas, True), None)
        else:
            self.beside.photo = None
        self.beside.set_visible(bool(other))
        self.beside.searching.show(bool(self.it.pending) and not self.it.pending.searched)
        self._show_waiting(photo)
        self._show_surface(photo, canvas)
        self.marks.show(Sheet(), self._shown(photo, canvas, False), None)
        pending = self.it.pending
        self.agree.set_visible(self.it.can_agree(self._there))
        self.skip.set_visible(bool(pending) and self._there in pending.lines and self._there not in pending.skipped)
        said, more = self._advice(photo, other)
        self.said.set_label(said)
        self.more.set_label(more)
        self.more.set_visible(bool(more))

    @property
    def _highlighted(self) -> Optional[Taken]:
        return self._pointed if self._pointed in self.it.done else self.it.chosen

    def _shown(self, photo: Path, canvas: Canvas, helping: bool) -> List[Mark]:
        marks = [*self.it.helps(photo, canvas.frame(), helping), *self.it.marks(photo, canvas.frame(), self._highlighted), *self.it.next_ones(photo, canvas.frame())]
        if self._aside and not helping:
            marks = [mark._replace(text="") if mark.owner is self._aside[1].owner else mark for mark in marks]
        if self._touched and not helping and canvas.frame():
            x, y, w, h = canvas.frame()
            marks.append(Mark((Point((x + self._touched[0] * w, y + self._touched[1] * h, 0.)),), (), "", None, True))
        if self.it.on_surface and not helping and not self.it.ends and canvas.frame() and self.it.ready(photo):
            place = self.it.onto(photo, canvas.frame())
            for name, cube in self.it.of(photo).cubes.get(photo, {}).items():
                for side in cube.front:
                    corners = [place(corner) for corner in cube.corners[side]]
                    marks.insert(0, Mark(tuple(Line(a, b) for a, b in zip(corners, (*corners[1:], corners[0]))), (), "", None, (name, side) == self._under or None, quiet=True))
        return marks

    def _show_surface(self, photo: Path, canvas: Canvas) -> None:
        frame, room = canvas.frame(), self.it.of(photo)
        if not self.it.on_surface or not frame or not self.it.ready(photo) or not room.surface:
            self.surface.show(None)
            return
        place, (name, side) = self.it.onto(photo, frame), room.surface
        cube = room.cubes.get(photo, {}).get(name)
        self.surface.show(Sheet(), [tuple(map(place, line)) for line in room.grid(photo, self.refresh)],
                          tuple(map(place, cube.corners[side])) if cube and side in cube.corners else ())

    def _show_waiting(self, photo: Path) -> None:
        room = self.it.of(photo)
        if room.known is not None:
            self.waiting.show("")
            return
        step, share = room.step
        if len(room.photos) > 1:
            self.waiting.show(_("Comparing the photos"), STEPS.get(step, ""), share, _("It takes up to a minute or two, and only the first time.") if step else "")
        else:
            self.waiting.show(_("Looking for the cube"))

    def _advice(self, photo: Path, other: Optional[Path]) -> Tuple[str, str]:
        it, room = self.it, self.it.of(photo)
        alone = _("One photo is not enough"), _("With a photo from another side, anything that both show can be measured. On surface works with one.")
        if it.room.known is None:
            return _("Comparing the photos"), ""
        if room.known is None:
            return _("Looking for the cube"), ""
        if not room.known:
            return _("The photos could not be compared"), ""
        if photo not in room.sizes:
            return _("There is no cube in this photo"), _("It is the cube that gives the scale.")
        if not it.on_surface and not it.pairs(photo):
            return (_("The cube stood elsewhere in this photo"), _("Photos can be used together while the cube stays where it is. On surface works with one.")) if photo in it.room.moved else alone
        if it.missed:
            return _("That cannot be the same place"), _("In the other photo it has to be on the line.")
        if it.outside:
            return (_("Nothing right above can be there"), _("The line shows what is above the lower end.")) if it.ends and it.kind == "height" else \
                (_("This place is not on the surface"), _("It is measured in the plane of the highlighted side, up to 3 m from the cube. For anything else choose Anywhere."))
        if it.nowhere:
            return _("No other photo shows this place"), _("One more photo from another side would help.")
        if it.pending:
            if not it.pending.searched:
                return self._next() if it.to_come else _("Looking for it in the other photos"), _("Looking for the last place in the other photos.") if it.to_come else ""
            if self._there == photo:
                return _("Click the same place here"), _("It has to be on the line.")
            return _("Click the same place in the other photo"), _("It has to be on the line.")
        about = self._highlighted or (it.done[-1] if it.done and not it.ends else None)
        elsewhere = _("One place is not on the surface"), _("Other photos show it elsewhere. Click it in the other photo, or choose Anywhere.")
        if any(end.apart for end in it.ends):
            return elsewhere
        if about and about.wrong:
            return {"apart": elsewhere,
                    "beside": (_("The top is not above the lower end"), _("A height goes straight up. For anything slanted measure a distance.")),
                    "unsure": (_("This cannot be told from these photos"), _("Zoom in on the places, or add a photo from another side."))}[about.wrong]
        if about and it.can_agree(other):
            return _("Is the mark on the same thing in the other photo?"), _("If not, click the right place there. No photo confirms yet that it lies on the surface.") if it.last.on else _("If not, click the right place there. The app is not sure of it.")
        return self._next(), self._hint(photo, other, about)

    def _next(self) -> str:
        """What to click now."""
        if self.it.kind == "area":
            count = self.it.clicked
            return _("Click the first corner") if not count else _("Now the next corner") if count < NEEDED["area"] else _("The next corner, or the first one again to close it")
        count = NEEDED[self.it.kind] - self.it.to_come
        if self.it.kind == "height":
            return _("Now what is right above it") if count else _("Click the lower end")
        if self.it.kind == "angle":
            return (_("Click one arm of the angle"), _("Now its corner"), _("Now the other arm"))[count]
        return _("Now the other end") if count else _("Click one end")

    def _hint(self, photo: Path, other: Optional[Path], about: Optional[Taken]) -> str:
        it = self.it
        if it.ends and it.can_agree(other):
            return _("In the other photo the mark has to be on the same thing. If it is not, click the right place there.")
        if self._touched:
            return _("On a model the place is its corner or edge when one is close, or else the point on its face. It goes with the model.")
        if it.kind == "area" and it.ends:
            return _("Click the corners one after another: the area they close in, and the length around it. Enter closes it too.")
        if it.on_surface:
            if photo in it.of(photo).doubtful:
                return _("The cube is hard to read in this photo, so take the numbers as rough.")
            return _("Places have to lie in the plane with the grid. Click a side of a cube to choose it, once more for the side behind it.")
        if about and about.rough:
            return _("Zoom in on the places, in both photos, for a more exact number.")
        if it.kind == "height" and it.ends:
            return _("The line shows what is above the lower end.")
        return _("Should the other photo show another place, click the right one there.") if it.last and it.last.searched else _("Anything that two photos show can be measured.")
