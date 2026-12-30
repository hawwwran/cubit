"""Photos over the whole window: one at a time, with the rest of them in a strip below."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from gi.repository import Adw, Gdk, GLib, GObject, Graphene, Gsk, Gtk

from .i18n import _
from .widgets import load_texture, open_file, save_copy

SOON, WHOLE = 1600, None  # pixels: shown first, and once there is a reason to look closer


class Hand:
    """What the pointer does over a Canvas besides moving the picture."""
    busy = False  # a click does something, so two of them do not zoom

    def hover(self, x: float, y: float) -> None: ...
    def leave(self) -> None: ...
    def click(self, x: float, y: float) -> None: ...

    def grab(self, _x: float, _y: float) -> bool:
        """True to be pulled instead of the picture."""
        return False

    def pull(self, dx: float, dy: float) -> None: ...


class Canvas(Gtk.Widget):
    """A picture that can be zoomed at the pointer and moved."""
    __gsignals__ = {"moved": (GObject.SignalFlags.RUN_FIRST, None, ())}  # the picture is elsewhere in the widget
    MOST = 24.

    def __init__(self):
        super().__init__(hexpand=True, vexpand=True, focusable=True, overflow=Gtk.Overflow.HIDDEN)
        self.texture: Optional[Gdk.Texture] = None
        self.zoom, self._middle = 1., (.5, .5)  # 1 = all of it; the place of the picture in the middle
        self._pointer = (0., 0.)
        self.hand = Hand()
        self._last, self._pinched = (0., 0.), 1.
        self._dragging = self._pulling = False
        drag = Gtk.GestureDrag(button=0)
        drag.connect("drag-begin", self._drag_begin)
        drag.connect("drag-update", self._drag)
        drag.connect("cancel", lambda *_a: setattr(self, "_dragging", True))  # a second finger came: not a click
        drag.connect("drag-end", self._drag_end)
        self.add_controller(drag)
        click = Gtk.GestureClick()
        click.connect("pressed", self._pressed)
        self.add_controller(click)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._hover)
        motion.connect("leave", lambda *_a: self.hand.leave())
        self.add_controller(motion)
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._scroll)
        self.add_controller(scroll)
        pinch = Gtk.GestureZoom()
        pinch.connect("begin", lambda *_a: setattr(self, "_pinched", 1.))
        pinch.connect("scale-changed", self._pinch)
        self.add_controller(pinch)
        drag.group(click)
        drag.group(pinch)

    def show(self, texture: Optional[Gdk.Texture], keep_view: bool = False) -> None:
        self.texture = texture
        if not keep_view:
            self.zoom, self._middle = 1., (.5, .5)
        self._changed()

    def frame(self) -> Optional[Tuple[float, float, float, float]]:
        """Where the whole picture lies: x, y, width, height."""
        width, height = self.get_width(), self.get_height()
        if not self.texture or not width or not height:
            return None
        w, h = self.texture.get_width(), self.texture.get_height()
        scale = min(width / w, height / h) * self.zoom
        w, h = w * scale, h * scale
        # No further than its edge, and in the middle when there is room around it.
        x, y = (((all_ - size) / 2) if size <= all_ else min(0., max(all_ - size, all_ / 2 - at * size))
                for all_, size, at in ((width, w, self._middle[0]), (height, h, self._middle[1])))
        return x, y, w, h

    def spot(self, x: float, y: float) -> Optional[Tuple[float, float]]:
        """The place of the picture there, 0 to 1."""
        frame = self.frame()
        spot = ((x - frame[0]) / frame[2], (y - frame[1]) / frame[3]) if frame else (-1., -1.)
        return spot if all(0 <= p < 1 for p in spot) else None

    def show_around(self, x: float, y: float, share: float) -> None:
        """A place of the picture (0 to 1) in the middle, with this share of its longer side around it."""
        frame = self.frame()
        if frame:
            self.zoom = max(1., min(self.MOST, self.zoom * min(self.get_width(), self.get_height()) / (max(frame[2:]) * share)))
            self._middle = x, y
            self._changed()

    def closer(self, times: float, at: Optional[Tuple[float, float]] = None) -> None:
        """What is seen at the place `at` stays there."""
        before = self.frame()
        if not before:
            return
        width, height = self.get_width(), self.get_height()
        px, py = at or (width / 2, height / 2)
        x, y, w, h = before
        times = max(1., min(self.MOST, self.zoom * times)) / self.zoom
        self.zoom *= times
        self._middle = tuple((p - o) / size + (all_ / 2 - p) / (size * times) for p, o, size, all_ in ((px, x, w, width), (py, y, h, height)))
        self._changed()

    def reset(self) -> None:
        self.zoom, self._middle = 1., (.5, .5)
        self._changed()

    def _changed(self) -> None:
        self.point()
        self.queue_draw()
        self.emit("moved")

    def point(self) -> None:
        self.set_cursor(Gdk.Cursor.new_from_name("crosshair" if self.hand.busy else "grab" if self.zoom > 1 else "default"))

    def do_size_allocate(self, _width, _height, _baseline) -> None:
        GLib.idle_add(lambda: self.emit("moved") and False)  # not while GTK is still laying out

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        frame = self.frame()
        if frame:
            snapshot.append_scaled_texture(self.texture, Gsk.ScalingFilter.TRILINEAR if frame[2] < self.texture.get_width() else Gsk.ScalingFilter.LINEAR,
                                           Graphene.Rect().init(*frame))

    # --- the pointer
    def _hover(self, _controller, x: float, y: float) -> None:
        self._pointer = (x, y)
        if not self._dragging:
            self.hand.hover(x, y)

    def _drag_begin(self, gesture, x: float, y: float) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)  # or a finger would swipe the page away
        self._last, self._dragging = (0., 0.), False
        self.grab_focus()
        self._pulling = gesture.get_current_button() <= 1 and self.hand.grab(x, y)

    def _drag(self, _gesture, x: float, y: float) -> None:
        if not self._dragging:
            if abs(x) < 4 and abs(y) < 4:
                return  # may still be a click
            self._dragging = True
            self.hand.leave()
        if self._pulling:
            self.hand.pull(x, y)
            return
        dx, dy = x - self._last[0], y - self._last[1]
        self._last = (x, y)
        frame = self.frame()
        if frame and self.zoom > 1:
            left, top, w, h = frame
            # From where it really is, so that nothing is saved up beyond its edge.
            self._middle = (self.get_width() / 2 - left - dx) / w, (self.get_height() / 2 - top - dy) / h
            self._changed()

    def _drag_end(self, gesture, x: float, y: float) -> None:
        if not self._dragging and gesture.get_current_button() <= 1:
            _found, left, top = gesture.get_start_point()
            self.hand.click(left + x, top + y)
        self._dragging = self._pulling = False

    def _pressed(self, _gesture, count: int, x: float, y: float) -> None:
        if count == 2 and not self.hand.busy:
            self.reset() if self.zoom > 1 else self.closer(4, (x, y))

    def _scroll(self, controller, _dx: float, dy: float) -> bool:
        self.closer(2.718 ** (-dy * (.2 if controller.get_unit() == Gdk.ScrollUnit.WHEEL else .015)), self._pointer)
        return True

    def _pinch(self, gesture, scale: float) -> None:
        found, x, y = gesture.get_bounding_box_center()
        self.closer(scale / self._pinched, (x, y) if found else None)
        self._pinched = scale


class Tool(Hand):
    """Something to do with the photos: a button over them, and a row below while it is on."""
    alone = False  # it needs the pointer, which only one tool can have

    def __init__(self, icon: str, label: str, tip: str):
        self.page: Optional[GalleryPage] = None
        self.button = Gtk.ToggleButton(child=Adw.ButtonContent(icon_name=icon, label=label), tooltip_text=tip, focus_on_click=False)
        self.row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.extra: List[Gtk.Widget] = []  # more buttons, after those of all the tools

    @property
    def active(self) -> bool:
        return self.button.get_active()

    def refresh(self) -> None:
        """Another photo, or the same one elsewhere on the screen, or the tool was turned on or off."""

    def key(self, _name: str) -> bool:
        return False

    def cancel(self) -> bool:
        """Takes one step back; False when there is none."""
        return False

    def close(self) -> None:
        self.page = None


class GalleryPage(Adw.NavigationPage, Hand):
    def __init__(self, photos: List[Path], first: Path, tools: Sequence[Tool] = ()):
        super().__init__(title=first.name)
        self.photos, self.index, self.tools = photos, photos.index(first), tools
        self._closed = self._whole = False
        header = Adw.HeaderBar()
        self.title = Adw.WindowTitle()
        header.set_title_widget(self.title)
        for icon, tip, action in (("document-save-symbolic", _("Save a copy"), save_copy),
                                  ("adw-external-link-symbolic", _("Open in another application"), open_file)):
            button = Gtk.Button(icon_name=icon, tooltip_text=tip, focus_on_click=False)
            button.connect("clicked", lambda b, a=action: a(b, self.photo))
            header.pack_end(button)

        self.canvas = Canvas()
        self.canvas.connect("moved", self._moved)
        self.canvas.hand = self
        self.stage = Gtk.Overlay(child=self.canvas, css_classes=["gallery"])
        self.layers = Gtk.Overlay(child=Gtk.Box(), can_target=False)  # below the buttons
        self.stage.add_overlay(self.layers)
        self.trouble = Gtk.Label(label=_("This picture cannot be shown"), visible=False, can_target=False)
        self.stage.add_overlay(self.trouble)
        self.ways = []
        for icon, tip, step, side in (("go-previous-symbolic", _("Previous"), -1, Gtk.Align.START), ("go-next-symbolic", _("Next"), 1, Gtk.Align.END)):
            button = Gtk.Button(icon_name=icon, tooltip_text=tip, css_classes=["osd", "circular", "way"], halign=side, valign=Gtk.Align.CENTER,
                                focus_on_click=False)
            button.connect("clicked", lambda _b, s=step: self.go(self.index + s))
            self.stage.add_overlay(button)
            self.ways.append(button)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.desk = Gtk.Box(homogeneous=True, spacing=2, hexpand=True, css_classes=["gallery"])
        self.desk.append(self.stage)
        self.column = Gtk.Box(width_request=290, hexpand=False, css_classes=["column"], visible=False)  # for a tool, when there is room
        work = Gtk.Box()
        work.append(self.desk)
        work.append(self.column)
        content.append(work)
        content.append(self._panel())
        content.append(self._strip())
        view = Adw.ToolbarView(content=content)
        view.add_top_bar(header)
        self.set_child(view)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        self.connect("shown", lambda *_a: self.canvas.grab_focus())
        self.connect("hidden", self._hidden)
        self.go(self.index)

    @property
    def photo(self) -> Path:
        return self.photos[self.index]

    def _panel(self) -> Gtk.Widget:
        bar = Gtk.Box(spacing=6, halign=Gtk.Align.START, valign=Gtk.Align.START, css_classes=["over"], visible=bool(self.tools))
        self.panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=["tools"], visible=False)
        for tool in self.tools:
            tool.page = self
            bar.append(tool.button)
            self.panel.append(tool.row)
            tool.button.connect("toggled", self._toggled, tool)
        for widget in (widget for tool in self.tools for widget in tool.extra):
            bar.append(widget)
        self.stage.add_overlay(bar)
        return Adw.Clamp(maximum_size=480, child=self.panel, css_classes=["strip"])

    def _strip(self) -> Gtk.Widget:
        self.strip = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
        for index, path in enumerate(self.photos):
            self.strip.append(self._thumbnail(index, path))
        self.scroll = Gtk.ScrolledWindow(child=self.strip, vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                         css_classes=["strip"])
        return self.scroll

    def _thumbnail(self, index: int, path: Path) -> Gtk.Widget:
        picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        frame = Gtk.Overlay(child=Gtk.Box(width_request=72, height_request=54))
        frame.add_overlay(picture)  # there it takes the size of the box, not of the photo
        button = Gtk.Button(child=frame, tooltip_text=path.name, css_classes=["flat", "thumb"], overflow=Gtk.Overflow.HIDDEN, focus_on_click=False)
        button.connect("clicked", lambda *_a: self.go(index))

        def loaded(texture):
            if texture:
                picture.set_paintable(texture)
            else:
                frame.add_overlay(Gtk.Image(icon_name="image-x-generic-symbolic", pixel_size=24))
        load_texture(path, 160, loaded)
        return button

    # --- which one
    def go(self, index: int) -> None:
        if not 0 <= index < len(self.photos):
            return
        self.index, self._whole = index, False
        path = self.photo
        self.title.set_title(path.name)
        self.title.set_subtitle(f"{index + 1} / {len(self.photos)}" if len(self.photos) > 1 else "")
        for button, more in zip(self.ways, (index > 0, index < len(self.photos) - 1)):
            button.set_sensitive(more)
            button.set_visible(len(self.photos) > 1)
        self.scroll.set_visible(len(self.photos) > 1)
        self.trouble.set_visible(False)
        self.canvas.show(None)
        for i, thumb in enumerate(self.strip):
            (thumb.add_css_class if i == index else thumb.remove_css_class)("shown")
            if i == index:
                GLib.idle_add(self._reveal, thumb)
        self._load(path, SOON)

    def _load(self, path: Path, size: Optional[int]) -> None:
        def loaded(texture):
            if self._closed or path != self.photo or size == SOON and self._whole:
                return
            shown = self.canvas.texture
            if shown and texture and texture.get_width() <= shown.get_width():
                return  # a drawing, sharper as it was scaled
            if texture:
                self.canvas.show(texture, keep_view=shown is not None)
            elif size == SOON:
                self.trouble.set_visible(True)
        load_texture(path, size, loaded)

    def go_to(self, photo: Path) -> None:
        self.go(self.photos.index(photo))

    def add(self, photo: Path) -> None:
        self.photos.append(photo)
        self.strip.append(self._thumbnail(len(self.photos) - 1, photo))
        self.go(len(self.photos) - 1)

    # --- the tools
    def add_layer(self, layer: Gtk.Widget, lowest: bool = False) -> None:
        self.layers.set_child(layer) if lowest else self.layers.add_overlay(layer)

    def beside(self, widget: Gtk.Widget) -> None:
        """Room for one more picture beside this one, or below it where they are larger that way, while the widget is visible."""
        self.desk.append(widget)

        def turn(*_args) -> None:
            width, height = self.desk.get_width(), self.desk.get_height()
            across, below = min(width / 2 / 4, height / 3), min(width / 4, height / 2 / 3)  # how large a photo of 4:3 gets
            self.desk.set_orientation(Gtk.Orientation.HORIZONTAL if across >= below else Gtk.Orientation.VERTICAL)
        self.canvas.connect("moved", turn)

    @property
    def _pointing(self) -> Optional[Tool]:
        return next((tool for tool in self.tools if tool.alone and tool.active), None)

    @property
    def busy(self) -> bool:
        return self._pointing is not None

    def _toggled(self, button: Gtk.ToggleButton, tool: Tool) -> None:
        if tool.alone and button.get_active():
            for other in self.tools:
                if other.alone and other is not tool:
                    other.button.set_active(False)
        self.canvas.point()
        self._refresh()

    def _refresh(self) -> None:
        for tool in self.tools:
            tool.row.set_visible(tool.active)
            tool.refresh()
        self.panel.set_visible(any(tool.active for tool in self.tools))

    def hover(self, x: float, y: float) -> None:
        if self._pointing:
            self._pointing.hover(x, y)

    def leave(self) -> None:
        if self._pointing:
            self._pointing.leave()

    def click(self, x: float, y: float) -> None:
        for tool in (self._pointing,) if self._pointing else [tool for tool in self.tools if tool.active]:
            tool.click(x, y)

    def grab(self, x: float, y: float) -> bool:
        self._held = next((tool for tool in self.tools if tool.active and tool.grab(x, y)), None)
        return bool(self._held)

    def pull(self, dx: float, dy: float) -> None:
        self._held.pull(dx, dy)

    def _moved(self, *_args) -> None:
        if self._closed:
            return
        self._refresh()
        if self.canvas.zoom > 1 and self.canvas.texture and not self._whole:
            self._whole = True
            self._load(self.photo, WHOLE)

    def _reveal(self, thumb: Gtk.Widget) -> bool:
        found, bounds = thumb.compute_bounds(self.strip)
        if found and not self._closed:
            adjustment = self.scroll.get_hadjustment()
            adjustment.set_value(bounds.get_x() + bounds.get_width() / 2 - adjustment.get_page_size() / 2)
        return False

    def _hidden(self, *_args) -> None:
        self._closed = True
        self.canvas.show(None)
        for tool in self.tools:
            tool.close()

    def close(self) -> None:
        views = self.get_ancestor(Adw.NavigationView)
        if views and views.get_visible_page() is self:
            views.pop()

    def _key(self, _controller, key: int, _code, state) -> bool:
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        name = Gdk.keyval_name(key) or ""
        if isinstance(self.get_root().get_focus(), Gtk.Text):  # a number is being written
            if name == "Escape":
                self.canvas.grab_focus()
            return name == "Escape"
        plain = name.lower() if len(name) == 1 else name
        if plain == "Escape" and any(tool.cancel() for tool in self.tools if tool.active) or any(tool.key(plain) for tool in self.tools):
            return True
        action = {
            "Left": lambda: self.go(self.index - 1), "Right": lambda: self.go(self.index + 1),
            "Home": lambda: self.go(0), "End": lambda: self.go(len(self.photos) - 1), "Escape": self.close,
            "plus": lambda: self.canvas.closer(1.3), "equal": lambda: self.canvas.closer(1.3), "KP_Add": lambda: self.canvas.closer(1.3),
            "minus": lambda: self.canvas.closer(1 / 1.3), "KP_Subtract": lambda: self.canvas.closer(1 / 1.3),
            "0": self.canvas.reset, "KP_0": self.canvas.reset,
        }.get(name)
        if action:
            action()
        return bool(action)
