"""The gallery's tool that draws a model over the photos, where the real object stands."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional

from gi.repository import GLib, Gtk

from . import mesh
from .gallery import Tool
from .i18n import _, number
from .marks import Mark, Marks
from .placing import Placement, Shot, Spot, Stand, View, beside, grid, placement
from .projects import Project
from .scene import Look
from .sceneview import SceneView
from .widgets import choose_photos, in_background, toast
from .zero import Surface, Zero, labelled


class ModelLayer(SceneView):
    """The model as the camera of the photo saw it. Lies exactly over the photo's canvas."""

    def __init__(self, model: mesh.Model, on_failure: Callable[[], None]):
        super().__init__(model, on_failure, can_target=False, visible=False)
        self.view: Optional[View] = None
        self.outlined = False
        self._contour_from = None

    def prepare(self) -> None:
        self._contour_from = None

    def see(self, view: Optional[View], outlined: bool) -> None:
        self.view, self.outlined = view, outlined
        self.set_visible(view is not None)
        self.queue_render()

    def paint(self, width: int, height: int) -> None:
        if not self.view:
            return
        self.scene.camera = _InWidget(self.view, self.get_width(), self.get_height())
        if not self.outlined:
            self.scene.draw(width, height)
            return
        eye = self.view.camera.eye
        if eye != self._contour_from:
            self.scene.contour(eye)
            self._contour_from = eye
        self.scene.outline(width, height, self.get_scale_factor())


class _InWidget:
    """The scene asks for a size in pixels of the screen; the view knows the photo's place in those of the widget."""

    def __init__(self, view: View, width: int, height: int):
        self.view, self.bend, self.size = view, view.bend, (width, height)

    def matrices(self, _width: int, _height: int):
        return self.view.matrices(*self.size)


class ModelTool(Tool):
    """The model is where the agent found it or, in a photo it knows nothing of, where the user puts it."""

    def __init__(self, project: Project, path: Path, zero: Zero, on_ask: Callable[[Path, str], None]):
        """`on_ask` has the agent find where the model stands, in one photo when there is a name."""
        super().__init__("cubit-model-symbolic", _("Model"), _("The model over the photo (Space)"))
        self.project, self.path, self.zero, self.on_ask = project, path, zero, on_ask
        zero.changed.append(self.refresh)
        self.found: Optional[Placement] = None
        self.stands: Dict[str, Stand] = {photo: stand for photo, values in project.stands(path.name).items() if (stand := Stand.read(values))}
        self.layer: Optional[ModelLayer] = None
        self.surface, self.marks = Surface(), Marks()
        self._held: Optional[Spot] = None  # where the middle of the base was in the photo
        self._loading, self._trouble, self._silent, self._unsaved = True, "", False, 0
        self.button.set_active(True)
        self.row.set_spacing(8)
        for widget in (self._words(), self._look_row(), self._stand_row()):
            self.row.append(widget)
        another = Gtk.Button(icon_name="list-add-symbolic", tooltip_text=_("Try the model in another photo"), focus_on_click=False)
        another.connect("clicked", lambda *_a: choose_photos(self.page, self._add))
        self.extra = [another]
        in_background(lambda: (mesh.load(path), placement(project.path, path)), self._loaded)

    def _words(self) -> Gtk.Widget:
        self.words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.said = Gtk.Label(xalign=0, wrap=True)
        self.offers = Gtk.Box(spacing=8)
        self.ask = Gtk.Button(label=_("Find its place"), css_classes=["suggested-action"], focus_on_click=False,
                              tooltip_text=_("The agent works it out from what it measured"))
        self.ask.connect("clicked", lambda *_a: self.on_ask(self.path, self.page.photo.name if self.found else ""))
        self.put = Gtk.Button(label=_("Try it here"), focus_on_click=False, tooltip_text=_("Puts the model on the surface the cube stands on; then drag it"))
        self.put.connect("clicked", lambda *_a: self._put())
        self.offers.append(self.ask)
        self.offers.append(self.put)
        self.words.append(self.said)
        self.words.append(self.offers)
        return self.words

    def _look_row(self) -> Gtk.Widget:
        self.outline = Gtk.ToggleButton(label=_("Outline"), tooltip_text=_("Only the edges of the model (O)"), focus_on_click=False, valign=Gtk.Align.CENTER)
        self.outline.connect("toggled", lambda *_a: self.refresh())
        self.opacity = self._slider(_("Opacity"), Gtk.Adjustment(value=60, lower=0, upper=100, step_increment=5, page_increment=20))
        self.opacity.connect("value-changed", lambda *_a: self.refresh())
        self.look_row = Gtk.Box(spacing=8)
        for widget in (Gtk.Label(label=_("Opacity"), css_classes=["dim-label"]), self.opacity, self.outline):
            self.look_row.append(widget)
        return self.look_row

    def _stand_row(self) -> Gtk.Widget:
        self.turn = self._slider(_("Turn"), Gtk.Adjustment(lower=-180, upper=180, step_increment=1, page_increment=15))
        self.lift = Gtk.SpinButton(adjustment=Gtk.Adjustment(lower=-9999, upper=9999, step_increment=10, page_increment=100), width_chars=5,
                                   valign=Gtk.Align.CENTER, tooltip_text=_("How high above 0, the bottom of the marked cube (mm)"))
        for widget in (self.turn, self.lift):
            widget.connect("value-changed", self._set)
        away = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=_("Take the model away"), css_classes=["flat"], focus_on_click=False, valign=Gtk.Align.CENTER)
        away.connect("clicked", lambda *_a: self._stand(None))
        away.set_halign(Gtk.Align.END)
        away.set_hexpand(True)
        self.stand_row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for name, *widgets in ((_("Turn"), self.turn), (_("Lift"), self.lift, away)):
            line = Gtk.Box(spacing=8)
            for widget in (Gtk.Label(label=name, css_classes=["dim-label"]), *widgets):
                line.append(widget)
            self.stand_row.append(line)
        return self.stand_row

    @staticmethod
    def _slider(name: str, adjustment: Gtk.Adjustment) -> Gtk.Scale:
        slider = Gtk.Scale(adjustment=adjustment, draw_value=False, hexpand=True, focus_on_click=False, tooltip_text=name)
        slider.update_property([Gtk.AccessibleProperty.LABEL], [name])
        return slider

    # --- what the photos are
    def _name(self, photo: Path) -> str:
        return str(photo.relative_to(self.project.path)) if self.project.path in photo.parents else ""

    def known(self, photo: Path) -> bool:
        return bool(self.found) and self._name(photo) in self.found.cameras

    @property
    def _here(self) -> str:
        return self._name(self.page.photo)

    @property
    def _shot(self) -> Optional[Shot]:
        return self.zero.shot(self.page.photo)

    @property
    def standing(self) -> Optional[Stand]:
        """Where the user put it in this photo."""
        shot = self._shot
        return self.stands.get(self._here) if shot and shot.camera and not self.known(self.page.photo) else None

    def _loaded(self, result) -> None:
        if not self.page:
            return
        self._loading = False
        if result:
            model, self.found = result
            self.layer = ModelLayer(model, self._failed)
            under = Gtk.Overlay(child=self.surface, can_target=False)
            under.add_overlay(self.layer)
            self.page.add_layer(under, lowest=True)
            self.page.add_layer(self.marks)
            shown = lambda p: self.known(p) or self._name(p) in self.stands  # noqa: E731
            if not shown(self.page.photo):
                self.page.go_to(next(filter(shown, self.page.photos), self.page.photo))
        else:
            self._trouble = _("This model cannot be read")
        self.refresh()

    def _add(self, paths: List[Path]) -> None:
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

    def _failed(self) -> None:
        self._trouble = _("This computer cannot show 3D models")
        self.refresh()

    def close(self) -> None:
        super().close()
        self._save()
        if self.layer:
            self.layer.see(None, False)
            self.layer.model = self.layer = None

    def shown(self) -> str:
        """The model inside the project, while it is seen over the photo."""
        return self._name(self.path) if self.layer and self.layer.get_visible() else ""

    # --- putting it somewhere
    def _put(self) -> None:
        cube = self.zero.cube(self.page.photo)
        self.zero.choose(self.page.photo, cube)
        self._stand(beside(self._shot.cubes[cube], self._shot.camera, self.layer.model.low, self.layer.model.high))

    def _stand(self, stand: Optional[Stand]) -> None:
        if stand:
            self.stands[self._here] = stand
        else:
            self.stands.pop(self._here, None)
        if self._unsaved:
            GLib.source_remove(self._unsaved)
        self._unsaved = GLib.timeout_add(500, self._save)
        self.refresh()

    def _save(self) -> bool:
        if self._unsaved:
            GLib.source_remove(self._unsaved)
            self._unsaved = 0
            self.project.keep_stands(self.path.name, {photo: list(stand) for photo, stand in self.stands.items()})
        return False

    def _set(self, *_args) -> None:
        if self.standing and not self._silent:
            self._stand(self.standing._replace(turn=self.turn.get_value(), lift=self.lift.get_value()))

    def grab(self, x: float, y: float) -> bool:
        stand, view = self.standing, self.view()
        if not stand or not view or self.page.busy or not view.covers(x, y):
            return False
        self._held = self._shot.camera.spot((stand.x, stand.y, stand.lift + self._level))
        return True

    def click(self, x: float, y: float) -> None:
        look = self._look()
        cube = look and (labelled(self.marks, x, y) or self.zero.at(self.page.photo, look, x, y))
        if cube:
            self.zero.choose(self.page.photo, cube)

    def pull(self, dx: float, dy: float) -> None:
        stand, frame = self.standing, self.page.canvas.frame()
        if not stand or not frame:
            return
        camera = self._shot.camera
        scale = frame[2] / camera.size[0]
        at = camera.ground((self._held[0] + dx / scale, self._held[1] + dy / scale), stand.lift + self._level)
        if at:
            self._stand(stand._replace(x=at[0], y=at[1]))

    # --- showing it
    def view(self) -> Optional[View]:
        frame = self.page and self.page.canvas.frame()
        if not frame or not self.layer:
            return None
        low, high = self.layer.model.low, self.layer.model.high
        if self.known(self.page.photo):
            return View(self.found.cameras[self._here].of(self.found.place), frame, low, high)
        stand = self.standing
        return View(self._shot.camera.of(stand._replace(lift=stand.lift + self._level).place(low, high)), frame, low, high) if stand else None

    @property
    def _level(self) -> float:
        return self.zero.level(self.page.photo)

    def _look(self) -> Optional[Look]:
        """For what is drawn around the model; None when that is not to be seen."""
        frame = self.page.canvas.frame()
        if not self.active or self.page.busy or self._loading or self._trouble or not frame or self.known(self.page.photo) or not self._shot or not self._shot.camera:
            return None
        return View(self._shot.camera, frame, (0., 0., 0.), (1., 1., 1.)).look()._replace(near=1.)

    def _show_surface(self) -> None:
        look, stand = self._look(), self.standing
        self.marks.set_visible(bool(look))
        if not look:
            self.surface.show(None)
            return
        cube, marks = self._shot.cubes[self.zero.cube(self.page.photo)], self.zero.marks(self.page.photo)
        footprint = stand.footprint(self.layer.model.low, self.layer.model.high, self._level) if stand else []
        if stand and abs(stand.lift) >= 1:
            ends = (stand.x, stand.y, self._level), (stand.x, stand.y, self._level + stand.lift)
            marks.append(Mark((), ends, number(stand.lift, 0) + " mm", None))
        self.surface.show(look, grid(self._level, cube.corners(0.), footprint), footprint)
        self.marks.show(look, marks, None)

    def refresh(self) -> None:
        if not self.page:
            return
        if self.active and self.layer and not self.known(self.page.photo):
            self.zero.ask(self.page.photo)
        view = self.view()
        if self.layer:
            self.layer.see(view if self.active and not self._trouble else None, self.outline.get_active())
            self.layer.set_opacity(self.opacity.get_value() / 100)
        self._show_surface()
        known, stand, works = self.known(self.page.photo), self.standing, not self._trouble and not self._loading
        self.look_row.set_visible(works and bool(known or stand))
        self.stand_row.set_visible(works and bool(stand) and not self.page.busy)
        if stand:
            self._silent = True
            self.turn.set_value(stand.turn)
            self.lift.set_value(stand.lift)
            self._silent = False
        empty = self._shot is not None and not self._shot.camera
        self.ask.set_visible(works and not known and not stand and not empty)
        self.put.set_visible(works and not known and not stand and bool(self._shot and self._shot.camera))
        self.offers.set_visible(self.ask.get_visible() or self.put.get_visible())
        said = (self._trouble or _("Loading the model") if not works else "" if known else
                self._advice() if stand else
                _("There is no cube in this photo, so the model cannot be shown in it.") if empty else
                _("It is not known where the model stands in this photo.") if self.found else
                _("It is not known yet where this model stands in the photos."))
        self.said.set_label(said)
        self.words.set_visible(bool(said) and not (stand and self.page.busy))

    def _advice(self) -> str:
        said = [_("Drag the model where it should stand.")]
        if len(self._shot.cubes) > 1:
            said.append(_("Click a cube to have 0 at its bottom."))
        if self._shot.on(self.zero.cube(self.page.photo)).doubtful:
            said.append(_("The cube with 0 is hard to read here, so the height may be off."))
        return " ".join(said)

    def key(self, name: str) -> bool:
        if name == "space":
            self.button.set_active(not self.active)
        elif name == "o" and self.active and self.look_row.get_visible():
            self.outline.set_active(not self.outline.get_active())
        else:
            return False
        return True
