"""3D models in the app: a card with a picture in the chat, and a page over the whole window
where the model can be turned around."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, Optional, Sequence, Union

from gi.repository import Adw, Gdk, GLib, GObject, Gtk

from . import mesh
from .i18n import _, number
from .scene import Camera, Hit, Lit, Look, Scene, Unavailable
from .sceneview import SceneView
from .shapes import Cut, Shapes, Vector
from .tools3d import Tools
from .widgets import FileCard, Scaled, in_background, open_file, save_copy

VIEWED = (".3mf",)
PICTURE = 512


def _texture(content: Optional[bytes]) -> Optional[Gdk.Texture]:
    try:
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(content)) if content else None
    except GLib.Error:
        return None


def _drawn(model: mesh.Model) -> Optional[Gdk.Texture]:
    """A picture of the model as the viewer first shows it."""
    try:
        context = Gdk.Display.get_default().create_gl_context()
        context.realize()
        context.make_current()
        scene = Scene(model)
        pixels = scene.picture(PICTURE, PICTURE)
        scene.free()
    except (GLib.Error, Unavailable) as error:
        print(f"viewer: {error}", file=sys.stderr)
        return None
    finally:
        Gdk.GLContext.clear_current()
    return Gdk.MemoryTexture.new(PICTURE, PICTURE, Gdk.MemoryFormat.R8G8B8A8_PREMULTIPLIED, GLib.Bytes.new(pixels), PICTURE * 4)


def picture_of(path: Path, done: Callable[[Optional[Gdk.Texture]], None]) -> None:
    """done(the picture that is kept inside a 3MF, or None when it has none), on the main thread."""
    in_background(lambda: _texture(mesh.thumbnail(path)), done)


def draw_picture(shown: Path, kept: Path, done: Callable[[bool], None]) -> None:
    """Keeps a picture of a 3MF, as the viewer first shows it, in the PNG `kept`; done(whether it is there), on the main thread."""
    def seen(model: Optional[mesh.Model]) -> None:
        picture = _drawn(model) if model else None
        done(bool(picture) and picture.save_to_png(str(kept)))
    in_background(lambda: mesh.load(shown), seen)


class ModelCard(Gtk.Box):
    """A model among the results: its picture, which opens the viewer, over the usual file card."""

    def __init__(self, path: Path, on_photos: Callable[[Path], None]):
        """`on_photos` shows the model over the photos."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.START, css_classes=["model"], overflow=Gtk.Overflow.HIDDEN)
        self.path = path
        self.tile = Gtk.Button(css_classes=["flat", "stage"], tooltip_text=_("View in 3D"))
        self.tile.connect("clicked", lambda *_a: self.view())
        self.stage = Gtk.Overlay(child=self.tile)
        over = Gtk.Button(child=Adw.ButtonContent(icon_name="image-x-generic-symbolic", label=_("Show in photos")), css_classes=["on-tile"],
                          halign=Gtk.Align.START, valign=Gtk.Align.END, tooltip_text=_("The model over the photos, where the real thing stands"))
        over.connect("clicked", lambda *_a: on_photos(path))
        self.stage.add_overlay(over)
        self.append(self.stage)
        self.append(FileCard(path))

        def look() -> Union[Gdk.Texture, mesh.Model]:
            return _texture(mesh.thumbnail(path)) or mesh.load(path)

        def seen(found):
            if isinstance(found, mesh.Model):
                found = _drawn(found)
            if not found:
                self.stage.set_visible(False)  # what is left is the usual card
                return
            picture = Scaled(found, (420, 270))
            picture.set_halign(Gtk.Align.CENTER)
            picture.set_valign(Gtk.Align.CENTER)
            overlay = Gtk.Overlay(child=picture)
            overlay.add_overlay(Gtk.Label(label="3D", css_classes=["badge"], halign=Gtk.Align.END, valign=Gtk.Align.END))
            self.tile.set_child(overlay)
        in_background(look, seen)

    def view(self) -> None:
        views = self.get_ancestor(Adw.NavigationView)
        if not isinstance(views.get_visible_page(), ModelPage):  # the second half of a double click
            views.push(ModelPage(self.path))


class ModelView(SceneView):
    """The model, turned by dragging, moved with another button or Shift, zoomed by scrolling.
    What the pointer does without dragging goes to the tools."""

    def __init__(self, model: mesh.Model, on_failure: Callable[[], None]):
        super().__init__(model, on_failure, focusable=True)
        self.tools = Tools(self)
        self._cut: tuple = (None, ())
        self._lit: Sequence[Lit] = ()
        self._last = (0., 0.)
        self._pulling = self._dragging = False
        self._pinched = 1.
        self.connect("resize", lambda *_a: GLib.idle_add(lambda: self.tools.refresh() and False))
        self._point("grab")

        drag = Gtk.GestureDrag(button=0)
        drag.connect("drag-begin", self._drag_begin)
        drag.connect("drag-update", self._drag)
        drag.connect("drag-end", self._drag_end)
        self.add_controller(drag)
        click = Gtk.GestureClick()
        click.connect("pressed", lambda _g, count, _x, _y: count == 2 and not self.tools.pointing and self.reset())
        self.add_controller(click)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._hover)
        motion.connect("leave", lambda *_a: self.tools.leave())
        self.add_controller(motion)
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._scroll)
        self.add_controller(scroll)
        pinch = Gtk.GestureZoom()
        pinch.connect("begin", self._pinch_begin)
        pinch.connect("scale-changed", self._pinch)
        self.add_controller(pinch)
        drag.group(click)  # the drag claims what it gets, or a finger would swipe the page away
        drag.group(pinch)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)

    def prepare(self) -> None:
        self.scene.cut(*self._cut)
        self.scene.light(self._lit)

    # --- for the tools
    @property
    def camera(self) -> Optional[Camera]:
        return self.scene and self.scene.camera

    def look(self) -> Optional[Look]:
        return self.scene and self.get_width() and self.camera.look(self.get_width(), self.get_height()) or None

    def hit(self, x: float, y: float) -> Optional[Hit]:
        if not self.scene:
            return None
        self.make_current()
        return self.scene.hit(x, y, self.get_width(), self.get_height())

    def show_cut(self, cut: Optional[Cut], frame: Sequence[Vector]) -> None:
        self._cut = cut, frame
        if self.scene:
            self.make_current()
            self.scene.cut(cut, frame)
            self.queue_render()

    def light(self, faces: Sequence[Lit]) -> None:
        if self.scene and faces != self._lit:
            self._lit = faces
            self.make_current()
            self.scene.light(faces)
            self.queue_render()

    def _point(self, cursor: str) -> None:
        self.set_cursor(Gdk.Cursor.new_from_name(cursor))

    def _hover(self, _controller, x: float, y: float) -> None:
        if not self.scene or self._dragging:
            return
        self._point("move" if self.tools.over_handle(x, y) else "crosshair" if self.tools.pointing else "grab")
        self.tools.point(x, y)

    # --- moving about
    def _moved(self, what: str, *args) -> None:
        if self.scene:
            getattr(self.scene.camera, what)(*args)
            self.queue_render()
            self.tools.refresh()

    def reset(self) -> None:
        self._moved("reset")

    def _drag_begin(self, gesture, x: float, y: float) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._last, self._dragging = (0., 0.), False
        self.grab_focus()
        self._pulling = gesture.get_current_button() <= 1 and self.tools.grab(x, y)

    def _drag(self, gesture, x: float, y: float) -> None:
        if not self._dragging:
            if abs(x) < 4 and abs(y) < 4:
                return  # may still be a click
            self._dragging = True
            self.tools.leave()
            self._point("move" if self._pulling else "grabbing")
        if self._pulling:
            self.tools.pull(x, y)
            return
        dx, dy = x - self._last[0], y - self._last[1]
        self._last = (x, y)
        if gesture.get_current_button() > 1 or gesture.get_current_event_state() & Gdk.ModifierType.SHIFT_MASK:
            self._moved("move", dx, dy, self.get_width(), self.get_height())
        else:
            self._moved("turn", -dx * .008, dy * .008)

    def _drag_end(self, gesture, x: float, y: float) -> None:
        if not self._dragging and not self._pulling and gesture.get_current_button() <= 1:
            _found, left, top = gesture.get_start_point()
            self.tools.click(left + x, top + y)
        self._dragging = self._pulling = False
        self._point("grab")

    def _scroll(self, controller, _dx: float, dy: float) -> bool:
        step = .12 if controller.get_unit() == Gdk.ScrollUnit.WHEEL else .01
        self._moved("closer", 2.718 ** (-dy * step))
        return True

    def _pinch_begin(self, *_args) -> None:
        self._pinched = 1.

    def _pinch(self, _gesture, scale: float) -> None:
        self._moved("closer", scale / self._pinched)
        self._pinched = scale

    def _key(self, _controller, key: int, _code, state) -> bool:
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):  # those are the window's, as Ctrl with plus is
            return False
        step, name = .12, Gdk.keyval_name(key) or ""
        action = {
            "Left": ("turn", -step, 0), "Right": ("turn", step, 0), "Up": ("turn", 0, step), "Down": ("turn", 0, -step),
            "plus": ("closer", 1.15), "equal": ("closer", 1.15), "KP_Add": ("closer", 1.15), "minus": ("closer", 1 / 1.15),
            "KP_Subtract": ("closer", 1 / 1.15), "0": ("reset",), "KP_0": ("reset",), "Home": ("reset",),
        }.get(name)
        tool = {
            "m": lambda: self.tools.measure.get_sensitive() and self.tools.measure.set_active(not self.tools.measure.get_active()),
            "c": lambda: self.tools.cutting.get_sensitive() and self.tools.cutting.set_active(not self.tools.cutting.get_active()),
            "Page_Up": lambda: self.tools.step(1), "Page_Down": lambda: self.tools.step(-1), "BackSpace": self.tools.undo,
        }.get(name.lower() if len(name) == 1 else name)
        if name == "Escape":
            return self.tools.cancel()
        if tool:
            tool()
            return True
        if action:
            self._moved(*action)
        return bool(action)


class ModelPage(Adw.NavigationPage):
    def __init__(self, path: Path, wait: bool = False):
        """With `wait` it shows that the model is being prepared, until `load` gives it the 3MF made of it, or `fail` says why there is none."""
        super().__init__(title=path.name)
        self.path = path
        self.view: Optional[ModelView] = None
        header = Adw.HeaderBar()
        self.title = Adw.WindowTitle(title=path.name)
        header.set_title_widget(self.title)
        self.reset = Gtk.Button(icon_name="zoom-fit-best-symbolic", tooltip_text=_("Reset the view"), sensitive=False, focus_on_click=False)
        self.reset.connect("clicked", lambda *_a: self.view.reset())
        for icon, tip, action in (("document-save-symbolic", _("Save a copy"), save_copy),
                                  ("adw-external-link-symbolic", _("Open in another application"), open_file)):
            button = Gtk.Button(icon_name=icon, tooltip_text=tip)
            button.connect("clicked", lambda b, a=action: a(b, path))
            header.pack_end(button)
        busy = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        busy.append(Gtk.Spinner(spinning=True, css_classes=["icon-32"], halign=Gtk.Align.CENTER))
        busy.append(Gtk.Label(label=_("Preparing the model"), css_classes=["dim-label"], visible=wait))
        self.content = Adw.ToolbarView(content=busy)
        self.content.add_top_bar(header)
        self.set_child(self.content)
        self._closed = False
        self.connect("hidden", self._hidden)
        if not wait:
            self.load(path)

    def load(self, shown: Path) -> None:
        """`shown` is the 3MF to draw: the model itself, or what was made of it."""
        if not self._closed:
            in_background(lambda: mesh.load(shown), self._loaded)

    def fail(self, why: str) -> None:
        if not self._closed:
            self._failed(why)

    def _hidden(self, *_args) -> None:
        """Lets go of the model, tens of megabytes. The view itself may outlive the page: Python does
        not see the cycles through its event controllers."""
        if self.view:
            self.view.tools.close()
            self.view.show_cut(None, ())
            self.view.model = None
        self._closed, self.view = True, None
        self.reset.set_sensitive(False)
        self.content.set_content(None)

    def _loaded(self, model: Optional[mesh.Model]) -> None:
        if self._closed:
            return
        if not model:
            self._failed(_("This model cannot be read"))
            return
        self.title.set_subtitle(" × ".join(number(side, 1) for side in model.size) + " mm")
        self.view = ModelView(model, lambda: self._failed(_("This computer cannot show 3D models")))
        stage = Gtk.Overlay(child=self.view)
        tools = self.view.tools
        hint = Gtk.Label(label=_("Drag to turn · scroll to zoom · Shift and drag to move"), css_classes=["hint"], can_target=False,
                         halign=Gtk.Align.CENTER, valign=Gtk.Align.END, wrap=True, justify=Gtk.Justification.CENTER)
        tools.bind_property("visible", hint, "visible", GObject.BindingFlags.SYNC_CREATE | GObject.BindingFlags.INVERT_BOOLEAN)
        for widget in (tools.marks, hint):
            stage.add_overlay(widget)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["stage"])
        content.append(stage)
        content.append(Adw.Clamp(maximum_size=460, child=tools))  # below the view, where it covers nothing of the model
        bar = Gtk.Box(spacing=6, halign=Gtk.Align.START, valign=Gtk.Align.START, css_classes=["over"])
        for button in (tools.measure, tools.cutting, self.reset):
            bar.append(button)
        stage.add_overlay(bar)
        in_background(lambda: Shapes(model), lambda shapes: None if self._closed else tools.ready(shapes))
        self.reset.set_sensitive(True)
        self.content.set_content(content)
        self.view.grab_focus()

    def _failed(self, why: str) -> None:
        self.reset.set_sensitive(False)
        button = Gtk.Button(label=_("Open in another application"), halign=Gtk.Align.CENTER, css_classes=["pill"])
        button.connect("clicked", lambda b: open_file(b, self.path))
        self.content.set_content(Adw.StatusPage(icon_name="cubit-model-symbolic", title=why, child=button))
