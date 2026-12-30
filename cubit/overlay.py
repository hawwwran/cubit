"""The gallery's tool that draws a model over the photos, where the real object stands."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, Optional

from gi.repository import Gtk

from . import mesh
from .gallery import Tool
from .i18n import _
from .placing import Placement, View, placement
from .sceneview import SceneView
from .widgets import in_background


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
    def __init__(self, project: Path, path: Path, on_ask: Callable[[Path], None]):
        """`on_ask` has the agent find where the model stands."""
        super().__init__("cubit-model-symbolic", _("Model"), _("The model over the photo (Space)"))
        self.project, self.path, self.on_ask = project, path, on_ask
        self.found: Optional[Placement] = None
        self.layer: Optional[ModelLayer] = None
        self._loading, self._trouble = True, ""
        self.button.set_active(True)

        self.outline = Gtk.ToggleButton(label=_("Outline"), tooltip_text=_("Only the edges of the model (O)"), focus_on_click=False, valign=Gtk.Align.CENTER)
        self.outline.connect("toggled", lambda *_a: self.refresh())
        self.opacity = Gtk.Scale(adjustment=Gtk.Adjustment(value=60, lower=0, upper=100, step_increment=5, page_increment=20), draw_value=False,
                                 hexpand=True, focus_on_click=False, tooltip_text=_("Opacity"))
        self.opacity.update_property([Gtk.AccessibleProperty.LABEL], [_("Opacity")])
        self.opacity.connect("value-changed", lambda *_a: self.refresh())
        self.look_row = Gtk.Box(spacing=8)
        self.look_row.append(Gtk.Label(label=_("Opacity"), css_classes=["dim-label"]))
        self.look_row.append(self.opacity)
        self.look_row.append(self.outline)
        self.said = Gtk.Label(xalign=0, wrap=True)
        self.ask = Gtk.Button(label=_("Find its place"), halign=Gtk.Align.START, css_classes=["suggested-action"], focus_on_click=False,
                              tooltip_text=_("The agent works it out from what it measured"))
        self.ask.connect("clicked", lambda *_a: self.on_ask(self.path))
        self.row.set_spacing(8)
        for widget in (self.said, self.ask, self.look_row):
            self.row.append(widget)
        in_background(lambda: (mesh.load(path), placement(project, path)), self._loaded)

    # --- what the photos are
    def known(self, photo: Path) -> bool:
        return bool(self.found) and self._name(photo) in self.found.cameras

    def _name(self, photo: Path) -> str:
        return str(photo.relative_to(self.project)) if self.project in photo.parents else ""

    def _loaded(self, result) -> None:
        if not self.page:
            return
        self._loading = False
        if result:
            model, self.found = result
            self.layer = ModelLayer(model, self._failed)
            self.page.add_layer(self.layer)
            if self.found and not self.known(self.page.photo):
                self.page.go_to(next((p for p in self.page.photos if self.known(p)), self.page.photo))
        else:
            self._trouble = _("This model cannot be read")
        self.refresh()

    def _failed(self) -> None:
        self._trouble = _("This computer cannot show 3D models")
        self.refresh()

    def close(self) -> None:
        super().close()
        if self.layer:
            self.layer.see(None, False)
            self.layer.model = self.layer = None

    # --- showing it
    def view(self) -> Optional[View]:
        frame = self.page and self.page.canvas.frame()
        if not frame or not self.layer or not self.known(self.page.photo):
            return None
        return View(self.found.cameras[self._name(self.page.photo)].of(self.found.place), frame, self.layer.model.low, self.layer.model.high)

    def refresh(self) -> None:
        if not self.page:
            return
        view = self.view()
        shown = view if self.active and not self._trouble else None
        if self.layer:
            self.layer.see(shown, self.outline.get_active())
            self.layer.set_opacity(self.opacity.get_value() / 100)
        self.look_row.set_visible(self.known(self.page.photo) and not self._trouble)
        self.ask.set_visible(not self._loading and not self._trouble and not self.known(self.page.photo))
        said = self._trouble or (_("Loading the model") if self._loading else
                                 _("It is not known yet where this model stands in the photos.") if not self.found else
                                 "" if self.known(self.page.photo) else _("It is not known where the model stands in this photo."))
        self.said.set_label(said)
        self.said.set_visible(bool(said))

    def key(self, name: str) -> bool:
        if name == "space":
            self.button.set_active(not self.active)
        elif name == "o" and self.active and self.look_row.get_visible():
            self.outline.set_active(not self.outline.get_active())
        else:
            return False
        return True
