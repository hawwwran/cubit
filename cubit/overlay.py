"""The gallery's tool for the models over the photos: which are shown, and moving and turning the
one that is chosen. What is known of each model is in standing.py."""

from __future__ import annotations

import math
import threading
from pathlib import Path
from typing import Callable, List, Optional, Tuple, Union

from gi.repository import Gdk, GLib, Gtk

from .gallery import Tool, mode
from .handles import ArrowsDrawn, RingsDrawn
from .i18n import _, number
from .importing import add_model
from .marks import Mark, Marks
from .modellist import Listed, ModelList, formats
from .moving import Arrows, Slide
from .placing import Shot, Spot, View, grid
from .projects import ADDED_TYPES, ModelSet, Project, photo_paths
from .scene import Look
from .shapes import Line, Vector
from .standing import Standing
from .turning import Twist, ring_at, rings
from .widgets import choose_models, choose_photos, toast
from .zero import Surface, Zero, labelled


class ModelTool(Tool):
    always = True  # a click on a model chooses it

    def __init__(self, project: Project, zero: Zero, on_ask: Callable[[Path, str], None], listing: ModelList, path: Optional[Path] = None):
        """`on_ask` has the agent find where the model stands, in one photo when there is a name.
        `listing` is the list of the models, which this tool answers for while it is there. `path` is the model to begin with."""
        super().__init__(mode("cubit-move-symbolic", _("Move"), _("Arrows that move the chosen model (G)")),
                         mode("object-rotate-right-symbolic", _("Rotate"), _("Rings that turn and tilt the chosen model (R). They catch at right angles and every 15°; with Shift they do not.")))
        self.moving, self.turning = self.buttons
        self.project, self.zero, self.on_ask = project, zero, on_ask
        zero.changed.append(self.refresh)
        zero.joined.append(self._joined)
        self.models: List[Standing] = []
        self._sets: List[ModelSet] = []  # all of the project's, also those that cannot be shown
        self.moved: List[Callable[[], None]] = []  # who wants to know that a model may stand elsewhere
        self.chosen: Optional[Standing] = None  # always one that is shown
        self._begin = path
        self._pointed: Optional[Path] = None  # its row is under the pointer
        self._over: Optional[Standing] = None  # in the photo it is under the pointer, and a click would choose it: its edges are lit, as those of the chosen one
        self._fresh: Optional[Path] = None  # was added a moment ago, and is to be put into the photo
        self._adding, self._silent = 0, False
        self._hid: Tuple[List[Path], Optional[Path]] = [], None  # by Space: those that were shown, and the chosen one
        self.surface, self.marks, self.arrows, self.rings = Surface(), Marks(), ArrowsDrawn(), RingsDrawn()
        self.under = Gtk.Overlay(child=self.surface, can_target=False)  # the models are above the surface
        self._order: List[Standing] = []  # of the layers, the furthest first
        self._hot = None  # the ring or the arrow under the pointer
        self._pulled: Union[Twist, Slide, None] = None
        self._held: Optional[Spot] = None  # where the middle of the base was in the photo
        self._began = (0., 0.)
        for widget in (self._words(), self._look_row(), self._stand_row()):
            self.row.append(widget)
        self.list = listing
        listing.driver = self
        self.another = Gtk.Button(icon_name="insert-image-symbolic", tooltip_text=_("Add another photo"), css_classes=["flat"], focus_on_click=False)
        self.another.connect("clicked", lambda *_a: choose_photos(self.page, self.dropped))
        self.extra = [self.another]
        self.offer()
        shown = project.shown()
        for model in self.models:
            model.visible = model.path == path or self._name(model.path) in shown
        self.chosen = self._of(path)

    # --- the row at the top
    def _words(self) -> Gtk.Widget:
        words = Gtk.Box(spacing=8, hexpand=True)
        self.said = Gtk.Label(xalign=0, wrap=True, hexpand=True, valign=Gtk.Align.CENTER)
        self.ask = Gtk.Button(label=_("Find its place"), focus_on_click=False, valign=Gtk.Align.CENTER,
                              tooltip_text=_("The agent works it out from what it measured"))
        self.ask.connect("clicked", lambda *_a: self.on_ask(self.chosen.path, self.page.photo.name if self.chosen.found else ""))
        self.put = Gtk.Button(label=_("Try it here"), focus_on_click=False, valign=Gtk.Align.CENTER, tooltip_text=_("Puts the model on the surface the cube stands on; then drag it"))
        self.put.connect("clicked", lambda *_a: self._put())
        for widget in (self.said, self.put, self.ask):
            words.append(widget)
        return words

    def _look_row(self) -> Gtk.Widget:
        self.outline = Gtk.ToggleButton(label=_("Outline"), tooltip_text=_("Only the edges of the model (O)"), focus_on_click=False, valign=Gtk.Align.CENTER)
        self.outline.connect("toggled", self._set_look)
        self.opacity = self._slider(_("Opacity"), Gtk.Adjustment(value=60, lower=0, upper=100, step_increment=5, page_increment=20))
        self.opacity.connect("value-changed", self._set_look)
        self.look_row = self._line(_("Opacity"), self.opacity, self.outline)
        return self.look_row

    def _stand_row(self) -> Gtk.Widget:
        self.turn = self._slider(_("Turn"), Gtk.Adjustment(lower=-180, upper=180, step_increment=1, page_increment=15))
        self.lift = Gtk.SpinButton(adjustment=Gtk.Adjustment(lower=-9999, upper=9999, step_increment=10, page_increment=100), width_chars=5,
                                   valign=Gtk.Align.CENTER, tooltip_text=_("How high above 0, the bottom of the marked cube (mm)"))
        for widget in (self.turn, self.lift):
            widget.connect("value-changed", self._set)
        self.own = Gtk.CheckButton(label=_("Only here"), focus_on_click=False, valign=Gtk.Align.CENTER,
                                   tooltip_text=_("The model stands elsewhere in this photo than in the others"))
        self.own.connect("toggled", self._set_own)
        self.again = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text=_("Put it back beside the cube, upright"), css_classes=["flat"], focus_on_click=False, valign=Gtk.Align.CENTER)
        self.again.connect("clicked", lambda *_a: self._put())
        self.turn_line, self.lift_line = self._line(_("Turn"), self.turn), self._line(_("Lift"), self.lift)
        self.stand_row = Gtk.Box(spacing=12)
        for widget in (self.turn_line, self.lift_line, self.own, self.again):
            self.stand_row.append(widget)
        return self.stand_row

    @staticmethod
    def _line(name: str, *widgets: Gtk.Widget) -> Gtk.Widget:
        line = Gtk.Box(spacing=8)
        for widget in (Gtk.Label(label=name, css_classes=["dim-label"]), *widgets):
            line.append(widget)
        return line

    @staticmethod
    def _slider(name: str, adjustment: Gtk.Adjustment) -> Gtk.Scale:
        slider = Gtk.Scale(adjustment=adjustment, draw_value=False, css_classes=["short"], focus_on_click=False, tooltip_text=name)
        slider.update_property([Gtk.AccessibleProperty.LABEL], [name])
        return slider

    # --- which models
    def _name(self, path: Path) -> str:
        return str(path.relative_to(self.project.path)) if self.project.path in path.parents else ""

    def _of(self, path: Optional[Path]) -> Optional[Standing]:
        return next((model for model in self.models if model.path == path), None)

    @property
    def visible(self) -> List[Standing]:
        return [model for model in self.models if model.visible]

    def offer(self) -> None:
        """The models that there are now; the agent may have made or changed some."""
        paths = [self.project.path / name for name in self.project.models()]
        self._sets = self.project.model_sets()
        if self.page:
            self.page.note()
        for model in [model for model in self.models if model.path not in paths]:
            model.forget()
            self.models.remove(model)
            if model is self.chosen:
                self.chosen = self._pulled = None
        self.models = [self._of(path) or Standing(self.project, self.zero, path, lambda p=path: self._loaded(p)) for path in paths]
        if self.page:
            self.page.accept(self)
        self.refresh()

    def _loaded(self, path: Path) -> None:
        model = self._of(path)
        if not self.page or not model:
            return
        if path == self._begin and model.ready:
            self._begin = None
            if not model.anywhere(self.page.photo):
                self.page.go_to(next(filter(model.anywhere, self.page.photos), self.page.photo))
        self.refresh()

    def _show(self, model: Standing, visible: bool) -> None:
        model.visible = visible
        if not visible and model is self.chosen:
            self.chosen = self._pulled = None
        self.project.keep_shown([self._name(shown.path) for shown in self.visible])

    def choose(self, model: Optional[Standing]) -> None:
        if model and not model.visible:
            self._show(model, True)
        self.chosen, self._hot, self._pulled = model, None, None
        self.refresh()

    # --- what the list asks for, see modellist.Driver
    def eye(self, path: Path) -> None:
        model = self._of(path)
        if model and self.page:
            self._show(model, not model.visible)
            self.refresh()

    def over(self, path: Path) -> None:
        """Shown and chosen, so that it can be moved."""
        model = self._of(path)
        if model and self.page:
            self.choose(model)

    def pick(self, path: Path) -> None:
        model = self._of(path)
        if not model or not self.page:
            return
        if model is self.chosen:
            for button in self.buttons:
                button.set_active(False)  # with nothing chosen they have nothing to work with
        self.choose(None if model is self.chosen else model)

    def point(self, path: Optional[Path]) -> None:
        if self.page:
            self._pointed = path
            self._show_around()

    def add(self) -> None:
        if self.page:
            choose_models(self.page, self.dropped)

    def delete(self, gone: ModelSet) -> None:
        if not self.page:
            return
        self.page.note()
        model = self._of(self.project.path / gone.shown) if gone.shown else None
        if model:
            self._show(model, False)
            model.forget()
        self.project.remove_model(gone)
        self.offer()

    # --- adding
    def dropped(self, paths: List[Path]) -> bool:
        photos, other = photo_paths(paths)
        models = [path for path in other if path.suffix.lower() in ADDED_TYPES]
        if len(models) < len(other):
            toast(self.page, _("Only photos and models (STEP, STL, 3MF, OBJ) can be added"))
        if photos:
            self._add_photos(photos)
        if models:
            self._adding += len(models)
            self.refresh()
            for path in models:
                add_model(self.project, path, lambda made, trouble, name=path.name: self._added(name, made, trouble))
        return bool(photos or models)

    def _added(self, name: str, made: Optional[Path], trouble: str) -> None:
        self._adding -= 1
        if not self.page:
            return
        if trouble:
            toast(self.page, f"{name}: {trouble}")
            self.refresh()
            return
        self.offer()
        self._fresh = made
        self.choose(self._of(made))
        self.moving.set_active(True)

    def _add_photos(self, paths: List[Path]) -> None:
        def copy():
            done, failed = [], ""
            for path in paths:
                try:
                    done.append(self.project.path / self.project.add_photo(path))
                except OSError as error:
                    failed = f"{path.name}: {error.strerror or error}"
            GLib.idle_add(copied, done, failed)

        def copied(done: List[Path], failed: str) -> None:
            if not self.page:
                return
            for photo in done:
                self.page.add(photo)
            if failed:
                toast(self.page, _("Could not add {name}").format(name=failed))
        threading.Thread(target=copy, daemon=True).start()

    @property
    def coming(self) -> bool:
        return any(model.coming(self.page.photo) for model in self.visible)

    def draw_on(self, snapshot: Gtk.Snapshot, width: float, height: float, scale: float) -> None:
        for model in self._order:
            view = model.view(self.page.photo, (0., 0., width, height))
            if view:
                snapshot.push_opacity(model.opacity)
                model.layer.draw_on(snapshot, view, width, height, scale)
                snapshot.pop()

    def close(self) -> None:
        super().close()
        for model in self.models:
            model.close()
        self.zero.close()

    def shown(self) -> str:
        """The model inside the project that is seen over the photo, the chosen one first."""
        seen = [model for model in self.visible if model.layer and model.layer.get_visible()]
        return self._name((self.chosen if self.chosen in seen else seen[0]).path) if seen else ""

    # --- the chosen one in this photo
    @property
    def _shot(self) -> Optional[Shot]:
        return self.zero.shot(self.page.photo)

    @property
    def standing(self):
        """Where the user put it, as this photo has it."""
        return self.chosen.stand(self.page.photo) if self.chosen and self.chosen.ready else None

    @property
    def _level(self) -> float:
        return self.zero.level(self.page.photo)

    def _stand(self, stand) -> None:
        self.chosen.move(self.page.photo, stand)
        self.refresh()

    def _put(self) -> None:
        self.chosen.begin(self.page.photo)
        if not self.active:
            self.moving.set_active(True)
        self.refresh()

    def _set(self, *_args) -> None:
        if self.standing and not self._silent:
            self._stand(self.standing._replace(turn=self.turn.get_value(), lift=self.lift.get_value()))

    def _set_look(self, *_args) -> None:
        if self.chosen and not self._silent:
            self.chosen.opacity, self.chosen.outlined = self.opacity.get_value() / 100, self.outline.get_active()
            self.refresh()

    def _set_own(self, *_args) -> None:
        if self.standing and not self._silent:
            self.chosen.keep_only_in(self.page.photo, self.own.get_active())
            self.refresh()

    def _joined(self) -> None:
        if self.page:
            self.page.note()
        self._pulled = None  # it goes by the cameras from before; a drag along the surface goes by the photo
        for model in self.models:
            model.joined()
        if self.page:
            self.page.accept(self)

    # --- undo
    def state(self):
        return tuple((model.path, kept) for model in sorted(self.models, key=lambda model: model.path) if (kept := model.state())), self.zero.state()

    def restore(self, state) -> None:
        models, zeros = dict(state[0]), state[1]
        for model in self.models:
            if model.state() != models.get(model.path):
                model.restore(models.get(model.path))
                self._show(model, True)  # or it could not be seen what has changed
        self.zero.restore(zeros)
        self.refresh()

    # --- the pointer
    def _look(self) -> Optional[Look]:
        """For what is drawn around the models, where a cube shows how the photo was taken."""
        frame, shot = self.page.canvas.frame(), self._shot
        return View(shot.camera, frame, (0., 0., 0.), (1., 1., 1.)).look()._replace(near=1.) if frame and shot and shot.camera else None

    def _middle(self) -> Tuple[Optional[Look], Optional[Vector]]:
        """The middle of the chosen model, when there is something to be pulled."""
        stand, look = self.standing if self.active else None, self._look()
        if not stand or not look:
            return None, None
        center = stand._replace(lift=stand.lift + self._level).place(self.chosen.body).out(self.chosen.body.middle)
        return (look, center) if look.ahead(center) else (None, None)

    def _arrows(self) -> Tuple[Optional[Look], Optional[Arrows]]:
        look, center = self._middle()
        if not look or not self.moving.get_active():
            return None, None
        canvas = self.page.canvas
        return look, Arrows.of(self.standing, center, look.pixel(center) * max(55., min(105., .22 * min(canvas.get_width(), canvas.get_height()))))

    def _rings(self):
        look, center = self._middle()
        if not look or not self.turning.get_active():
            return None
        canvas, pixel, body = self.page.canvas, look.pixel(center), self.chosen.body
        most = .42 * min(canvas.get_width(), canvas.get_height())
        return look, center, rings(center, pixel * max(50., min(most, .55 * math.dist(body.low, body.high) / pixel)), self.standing)

    def _under(self, x: float, y: float):
        """The arrow or the ring there."""
        look, arrows = self._arrows()
        if arrows:
            return arrows.under(look, x, y)
        around = self._rings()
        return ring_at(*around, x, y) if around else None

    def _model_at(self, x: float, y: float) -> Optional[Standing]:
        """The nearest one; the chosen one before the others."""
        frame = self.page.canvas.frame()
        seen = [(model, model.view(self.page.photo, frame)) for model in reversed(self._order)]
        hit = [model for model, view in seen if view and view.covers(x, y)]
        return self.chosen if self.chosen in hit else hit[0] if hit else None

    def hover(self, x: float, y: float) -> None:
        hot = self._under(x, y)
        if hot != self._hot:
            self._hot = hot
            self._show_handles()
            if hot is None:
                self.page.canvas.point()
            else:
                self.page.canvas.set_cursor(Gdk.Cursor.new_from_name("grab"))
        self._light(None if hot is not None else self._model_at(x, y))

    def leave(self) -> None:
        if self._hot is not None:
            self._hot = None
            self.page.canvas.point()
            self._show_handles()
        self._light(None)

    def _light(self, model: Optional[Standing]) -> None:
        if model is not self._over:
            self._over = model
            self._show_lit()

    def _show_lit(self) -> None:
        for model in self.models:
            if model.layer:
                model.layer.light(model in (self._over, self.chosen))

    def grab(self, x: float, y: float) -> bool:
        if not self.active or not self.standing:
            return False
        self._began, self._hot = (x, y), self._under(x, y)
        if self._hot is not None:
            look, arrows = self._arrows()
            if arrows:
                self._pulled = Slide(look, arrows, self._hot, self.standing, x, y)
            else:
                look, center, all_ = self._rings()
                self._pulled = Twist(look, center, all_[self._hot], self._hot, self.standing, self._shot.cubes[self.zero.cube(self.page.photo)].turn, x, y)
            return True
        stand, view = self.standing, self.chosen.view(self.page.photo, self.page.canvas.frame())
        if not self.moving.get_active() or not view or not view.covers(x, y):
            return False
        self._held = self._shot.camera.spot((stand.x, stand.y, stand.lift + self._level))
        return True

    def pull(self, dx: float, dy: float) -> None:
        stand, frame = self.standing, self.page.canvas.frame()
        if not stand or not frame:
            return
        x, y = self._began[0] + dx, self._began[1] + dy
        if isinstance(self._pulled, Slide):
            self._stand(self._pulled.pull(x, y))
        elif self._pulled:
            keys = Gdk.Display.get_default().get_default_seat().get_keyboard()
            self._stand(self._pulled.pull(x, y, bool(keys and keys.get_modifier_state() & Gdk.ModifierType.SHIFT_MASK)))
        elif self._held:  # along the surface it is on
            camera = self._shot.camera
            scale = frame[2] / camera.size[0]
            at = camera.ground((self._held[0] + dx / scale, self._held[1] + dy / scale), stand.lift + self._level)
            if at:
                self._stand(stand._replace(x=at[0], y=at[1]))

    def release(self) -> None:
        self._pulled = self._held = self._hot = None
        self.refresh()

    def click(self, x: float, y: float) -> None:
        if self.active and self._under(x, y) is not None:
            return
        look = self._look() if self.moving.get_active() else None
        cube = look and (labelled(self.marks, x, y) or self.zero.at(self.page.photo, look, x, y))
        if cube:
            stand = self.standing
            self.zero.choose(self.page.photo, cube)
            if stand:
                self._stand(stand)  # as high above the new 0
            return
        self.choose(self._model_at(x, y) or (self.chosen if self.active else None))

    # --- showing it
    def refresh(self) -> None:
        if not self.page:
            return
        photo = self.page.photo
        if not self.page.serves(self):
            self._light(None)  # another tool has the pointer now, and nothing says that it left this one
        if self.under.get_parent() is None:
            self.page.add_layer(self.under, lowest=True)
            for layer in (self.arrows, self.rings, self.marks):
                self.page.add_layer(layer)
        if self.active and not self.chosen and len(self.visible or self.models) == 1:
            model = (self.visible or self.models)[0]
            self._show(model, True)
            self.chosen = model
        for model in self.visible:
            model.load()
            if model.ready and not model.known(photo):
                self.zero.ask(photo)
                if model.unsettled(photo):
                    self.page.note()
                    model.settle(photo)
                    self.page.accept(self)
        if len(self.page.photos) > 1 and any(model.put and model.ready for model in self.visible):
            self.zero.join(self.page.photos)
        if self._fresh and self.chosen and self.chosen.path == self._fresh and self.chosen.ready and self._shot:
            self._fresh = None
            if self._shot.camera and self._shot.cubes:
                self.chosen.begin(photo)
        self._show_models()
        self._show_around()
        self._show_handles()
        self._show_row()
        self._show_list()
        self.page.show_row()
        self.page.touched()
        for told in self.moved:
            told()

    # --- for the tool that measures
    def touch(self, x: float, y: float) -> Optional[Tuple[str, Vector]]:
        """The model seen at that place of the photo's canvas, the nearest one, and the point of it that is
        meant there: see Standing.touch."""
        photo, frame, best = self.page.photo, self.page.canvas.frame(), None
        for model in self.visible:
            point = model.touch(photo, frame, x, y)
            where = point and model.seen(photo, point)
            if where and (not best or where[1] < best[0]):
                best = where[1], model.path.name, point
        return best and best[1:]

    def seen(self, name: str, point: Vector, photo: Path) -> Optional[Tuple[Spot, float]]:
        """Where in a photo, 0 to 1, a point of the model with this name is, and how far from the camera."""
        model = next((model for model in self.models if model.path.name == name), None)
        return model.seen(photo, point) if model else None

    def _show_models(self) -> None:
        frame, seen = self.page.canvas.frame(), []
        for model in self.models:
            view = model.view(photo=self.page.photo, frame=frame) if model.visible else None
            if model.layer:
                if model.layer.get_parent() is None:
                    self.under.add_overlay(model.layer)
                model.layer.see(view, model.outlined)
                model.layer.set_opacity(model.opacity)
            if view:
                seen.append((-(view.near + view.far), len(seen), model))
        self._show_lit()
        order = [model for _away, _n, model in sorted(seen)]
        if order != self._order:
            self._order = order
            for model in order:
                model.layer.insert_before(self.under, None)

    def _show_around(self) -> None:
        """The surface with the cubes while a model is being moved; the box around the one pointed at in the list."""
        frame, pointed = self.page.canvas.frame(), self._of(self._pointed)
        view = pointed.view(self.page.photo, frame) if pointed and pointed.visible and self.list.get_mapped() and not self.active else None
        look = self._look() if self.active and self.chosen and not self.chosen.known(self.page.photo) and self.chosen.ready else None
        self.marks.set_visible(bool(view or look))
        if view:
            self.surface.show(None)
            self.marks.show(view.look(), [Mark(tuple(Line(a, b) for a, b in pointed.box()), (), "", None, False)], None)
            return
        if not look:
            self.surface.show(None)
            return
        stand, cube = self.standing, self._shot.cubes[self.zero.cube(self.page.photo)]
        footprint = stand.footprint(self.chosen.body, self._level) if stand else []
        marks = self.zero.marks(self.page.photo) if self.moving.get_active() else []
        if stand and self.moving.get_active() and abs(stand.lift) >= 1:
            ends = (stand.x, stand.y, self._level), (stand.x, stand.y, self._level + stand.lift)
            marks.append(Mark((), ends, number(stand.lift, 0) + " mm", None))
        if isinstance(self._pulled, Twist):
            marks.append(Mark((), (), number(self._pulled.shown, 0) + "°", self._pulled.holds))
        elif isinstance(self._pulled, Slide) and len(self._pulled.handle) == 1:
            _look, arrows = self._arrows()
            if arrows:
                marks.append(Mark((), (), f"{'+' if self._pulled.moved[0] > 0 else ''}{number(self._pulled.moved[0], 0)} mm", arrows.tip(self._pulled.handle)))
        self.surface.show(look, grid(self._level, cube.corners(0.), footprint), footprint)
        self.marks.show(look, marks, None)

    def _show_handles(self) -> None:
        look, arrows = self._arrows()
        held = isinstance(self._pulled, Slide)
        self.arrows.show(look, arrows, self._pulled.handle if held else self._hot, held)
        around = self._rings()
        if around:
            self.rings.show(*around, self._hot, self._pulled if isinstance(self._pulled, Twist) else None)
        else:
            self.rings.show(None)

    @property
    def open(self) -> bool:
        return self.active or bool(self.chosen)

    def _show_row(self) -> None:
        model, stand, shot = self.chosen, self.standing, self._shot
        ready = bool(model and model.ready)
        known = ready and model.known(self.page.photo)
        nowhere = ready and not known and not stand
        self.look_row.set_visible(ready and bool(known or stand))
        self.stand_row.set_visible(bool(stand) and self.active)
        self.turn_line.set_visible(self.turning.get_active())
        self.lift_line.set_visible(self.moving.get_active())
        self.own.set_visible(len(self.page.photos) > 1)
        self._silent = True
        if model:
            self.opacity.set_value(100 * model.opacity)
            self.outline.set_active(model.outlined)
        if stand:
            self.turn.set_value(stand.turn)
            self.lift.set_value(stand.lift)
            self.own.set_active(model.only_in(self.page.photo))
        self._silent = False
        empty = shot is not None and not shot.camera
        self.ask.set_visible(nowhere and not empty)
        self.put.set_visible(nowhere and bool(shot and shot.camera))
        for button, likely in ((self.ask, not (model and model.own)), (self.put, bool(model and model.own))):
            (button.add_css_class if likely else button.remove_css_class)("suggested-action")
        self.said.set_label(self._advice(known, stand, empty))

    def lacking(self) -> str:
        photo, shot, model = self.page.photo, self._shot, self.chosen
        if not self.models:
            return _("There is no model yet. Add your own, or let the agent make one.")
        if not model:
            return _("Choose a model first: click it in the photo or in the list.")
        if not model.ready:
            return model.trouble or _("Loading the model")
        if model.known(photo):
            return _("The agent measured where this model stands, so it cannot be moved here.")
        if self.zero.cubeless(photo) and not (shot and shot.camera):
            return _("There is no cube in this photo, so the model cannot be shown in it.")
        return "" if self.standing else self._nowhere(shot is not None and not shot.camera)

    def _advice(self, known: bool, stand, empty: bool) -> str:
        model = self.chosen
        if not model:
            return _("Choose a model in the list.") if self.models else _("There is no model yet. Add your own, or let the agent make one.")
        if model.trouble or not model.ready:
            return model.trouble or _("Loading the model")
        if known:
            return _("The agent measured where this model stands, so it cannot be moved here.") if self.active else model.path.stem
        if stand:
            if not self.active:
                return model.path.stem
            if self.turning.get_active():
                return _("Pull a ring to turn the model.")
            said = [_("Pull an arrow or a square, or drag the model along the surface.")]
            if len(self._shot.cubes) > 1:
                said.append(_("Click a cube to have 0 at its bottom."))
            if self._shot.on(self.zero.cube(self.page.photo)).doubtful:
                said.append(_("The cube with 0 is hard to read here, so the height may be off."))
            return " ".join(said)
        return self._nowhere(empty)

    def _nowhere(self, empty: bool) -> str:
        """Why the chosen model has no place in this photo. `empty`: the photo is known to show no cube."""
        model = self.chosen
        return (_("There is no cube in this photo, so the model cannot be shown in it.") if empty else
                _("It is not known where the model stands in this photo.") if model.found or model.put else
                _("Put the model into the photo, or have its place found if the real thing is there.") if model.own else
                _("It is not known yet where this model stands in the photos."))

    def _show_list(self) -> None:
        photo = self.page.photo

        def about(model: Standing) -> str:
            if model.trouble or not model.visible:
                return model.trouble or _("Hidden")
            if model.coming(photo):
                return _("Loading the model")
            if not model.known(photo) and not model.stand(photo):
                return _("Not in this photo")
            return " × ".join(number(side, 0) for side in model.layer.model.size) + " mm"
        if self.list.driver is not self:
            return  # another page has it by now
        note = _("Preparing the model") if self._adding else _("Working out how the photos fit together, for a more exact place.") if self.zero.joining and self.models else ""
        rows = []
        for one in self._sets:
            model = self._of(self.project.path / one.shown) if one.shown else None
            rows.append(Listed(one, self.project.path, about(model), model.visible, model.coming(photo), not model.visible, True) if model else
                        Listed(one, self.project.path, formats(one), None))
        self.list.show(rows, self.chosen and self.chosen.path, note)

    # --- the keyboard
    def key(self, name: str) -> bool:
        if name == "space":
            self._space()
        elif name == "o" and self.look_row.get_mapped():
            self.outline.set_active(not self.outline.get_active())
        elif name == "g":
            self.press(self.moving)
        elif name == "r":
            self.press(self.turning)
        else:
            return False
        return True

    def _space(self) -> None:
        """Hides what is shown, and shows the same again."""
        shown = self.visible
        if shown:
            self._hid = [model.path for model in shown], self.chosen and self.chosen.path
            for model in shown:
                self._show(model, False)
        else:
            for model in [model for model in self.models if model.path in self._hid[0]] or self.models[:1]:
                self._show(model, True)
            self.chosen = self._of(self._hid[1])
        self.refresh()

    def cancel(self) -> bool:
        if self.active:
            for button in self.buttons:
                button.set_active(False)
        elif self.chosen:
            self.choose(None)
        else:
            return False
        return True
