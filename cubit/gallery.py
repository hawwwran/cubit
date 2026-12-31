"""Photos over the whole window: one at a time, with the rest of them in a strip below."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, List, Optional, Sequence, Tuple

from gi.repository import Adw, Gdk, GLib, GObject, Graphene, Gsk, Gtk

from .history import History, Step
from .i18n import _
from .widgets import load_texture, open_file, save_copy
from .zoom import sp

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

    def release(self) -> None:
        """What was grabbed is let go."""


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
        if self._pulling:
            self.hand.release()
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


WIDE = 760  # pixels at the usual size of the text, a page with room for the names of the tools, and for what one offers in a line


def mode(icon: str, label: str, tip: str) -> Gtk.ToggleButton:
    button = Gtk.ToggleButton(child=Adw.ButtonContent(icon_name=icon, label=label), tooltip_text=tip, css_classes=["flat"], focus_on_click=False)
    button.label, button.tip = label, tip
    return button


class Tool(Hand):
    """Something to do with the photos: a button in the bar at the top, or more of them for its ways of
    working, of which one is on in the whole bar; and below them a row."""
    alone = False  # it needs every click
    always = False  # gets the pointer also while no tool is on

    def __init__(self, *buttons: Gtk.ToggleButton):
        self.page: Optional[GalleryPage] = None
        self.buttons, self.button = buttons, buttons[0]
        self.row = Gtk.Box(spacing=12)
        self.extra: List[Gtk.Widget] = []  # more buttons, at the end of the bar

    @property
    def active(self) -> bool:
        return any(button.get_active() for button in self.buttons)

    @property
    def open(self) -> bool:
        """Its row has something to offer."""
        return self.active

    def refresh(self) -> None:
        """Another photo, or the same one elsewhere on the screen, or the tool was turned on or off."""

    def lacking(self) -> str:
        """Why it can do nothing with this photo, in words for the user; "" when it can. Its buttons are grey then."""
        return ""

    @staticmethod
    def press(button: Gtk.ToggleButton) -> None:
        """What a key does to a button of the bar: what a click would, so nothing to a grey one."""
        if button.get_sensitive():
            button.set_active(not button.get_active())

    def key(self, _name: str) -> bool:
        return False

    def cancel(self) -> bool:
        """Takes one step back; False when there is none."""
        return False

    def state(self) -> Any:
        """What undo goes back to, see history.py."""

    def restore(self, state: Any) -> None: ...

    @property
    def unfinished(self) -> bool:
        """Something is half done, and undo first takes `step_back` in it."""
        return False

    def step_back(self) -> None: ...

    @property
    def coming(self) -> bool:
        """What it shows over this photo is not all there yet."""
        return False

    def draw_on(self, snapshot: Gtk.Snapshot, width: float, height: float, scale: float) -> None:
        """Draws what it shows on the photo of that size, for a picture to be saved. A line is `scale` times as wide as on the screen."""

    def dropped(self, _paths: List[Path]) -> bool:
        """Files let go over the photo; False when they are not for this tool."""
        return False

    def close(self) -> None:
        self.page = None


class GalleryPage(Adw.NavigationPage, Hand):
    def __init__(self, photos: List[Path], first: Path, tools: Sequence[Tool] = (), on_export: Optional[Callable[[GalleryPage], None]] = None):
        """`on_export` saves the photo with what the tools show over it."""
        super().__init__(title=first.name)
        self.on_export = on_export
        self.photos, self.index, self.tools = photos, photos.index(first), tools
        self.went: List[Callable[[], None]] = []  # who wants to know that another photo is shown, or that there is one more
        self._closed = self._whole = False
        self._held: Optional[Tool] = None  # it is being pulled
        self.history = History(tools)
        self._watch, self._seen = 0, None  # until what the user changes stays the same for a moment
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
        content.append(self.desk)
        content.append(self._strip())
        view = Adw.ToolbarView(content=content)
        view.add_top_bar(header)
        if tools:
            view.add_top_bar(self._bar())
        self.set_child(view)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        if tools:
            target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
            target.connect("drop", self._dropped)
            self.add_controller(target)
        self.connect("shown", lambda *_a: self.canvas.grab_focus())
        self.connect("hidden", self._hidden)
        self.go(self.index)

    @property
    def photo(self) -> Path:
        return self.photos[self.index]

    def _bar(self) -> Gtk.Widget:
        """All the tools, and below them what the one that is on offers. That line is always there, so the photo stays where it is."""
        self.line = Gtk.Box(spacing=4)
        self._modes: List[Gtk.ToggleButton] = []
        for tool in self.tools:
            tool.page = self
            for button in tool.buttons:
                self._modes.append(button)
                self.line.append(button)
                button.connect("toggled", self._toggled)
            if tool is not self.tools[-1]:
                self.line.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, css_classes=["spacer"]))
        self.line.append(Gtk.Box(hexpand=True))
        self.undoing, self.redoing = (Gtk.Button(icon_name=icon, tooltip_text=tip, css_classes=["flat"], focus_on_click=False, sensitive=False)
                                      for icon, tip in (("edit-undo-symbolic", _("Undo (Ctrl+Z)")), ("edit-redo-symbolic", _("Redo (Ctrl+Shift+Z)"))))
        self.undoing.connect("clicked", lambda *_a: self.undo())
        self.redoing.connect("clicked", lambda *_a: self.redo())
        self.line.append(self.undoing)
        self.line.append(self.redoing)
        for widget in (widget for tool in self.tools for widget in tool.extra):
            self.line.append(widget)
        if self.on_export:
            export = Gtk.Button(icon_name="camera-photo-symbolic", css_classes=["flat"], focus_on_click=False, tooltip_text=_("Save the photo with the models and measurements that are shown"))
            export.connect("clicked", lambda *_a: self.on_export(self))
            self.line.append(export)
        self.listed = Gtk.ToggleButton(icon_name="sidebar-show-right-symbolic", css_classes=["flat"], focus_on_click=False, tooltip_text=_("Photos, models and measurements"))
        self.line.append(self.listed)  # the window ties it to the list on its right
        self.idle = Gtk.Label(label=_("Click a model in the photo or in the list to change it, or choose what to do."), xalign=0, wrap=True, css_classes=["dim-label"])
        self.offer = Gtk.Box(css_classes=["offer"])
        for widget in (self.idle, *(tool.row for tool in self.tools)):
            widget.set_hexpand(True)
            self.offer.append(widget)
        bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["bar"])
        bar.append(self.line)
        bar.append(self.offer)
        self.wide: Optional[bool] = None
        return bar

    def _fit(self) -> None:
        """The bar as wide as there is room for."""
        wide = self.get_width() >= sp(WIDE)
        if self.tools and wide != self.wide:
            self.wide = wide
            for tool in self.tools:
                tool.row.set_orientation(Gtk.Orientation.HORIZONTAL if wide else Gtk.Orientation.VERTICAL)
                tool.row.set_spacing(16 if wide else 6)
            self.line.set_spacing(4 if wide else 0)
            (self.line.remove_css_class if wide else self.line.add_css_class)("tight")
            self._name_modes()

    def _name_modes(self) -> None:
        """Where there is little room, only the one that is on has its name."""
        for button in self._modes:
            button.get_child().set_label(button.label if self.wide or button.get_active() else "")

    @property
    def coming(self) -> bool:
        return any(tool.coming for tool in self.tools)

    def _dropped(self, _target, files, _x, _y) -> bool:
        paths = [Path(f.get_path()) for f in files.get_files() if f.get_path()]
        return bool(paths) and self.dropped(paths)

    def dropped(self, paths: List[Path]) -> bool:
        return any(tool.dropped(paths) for tool in self.tools)

    def _strip(self) -> Gtk.Widget:
        self.strip = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
        for index, path in enumerate(self.photos):
            self.strip.append(self._thumbnail(index, path))
        self.scroll = Gtk.ScrolledWindow(child=self.strip, vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                         css_classes=["strip"])
        return self.scroll

    def _thumbnail(self, index: int, path: Path) -> Gtk.Widget:
        picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        frame = Gtk.Overlay(child=Gtk.Box(css_classes=["thumb-size"]))
        frame.add_overlay(picture)  # there it takes the size of the box, not of the photo
        button = Gtk.Button(child=frame, tooltip_text=path.name, css_classes=["flat", "thumb"], overflow=Gtk.Overflow.HIDDEN, focus_on_click=False)
        button.connect("clicked", lambda *_a: self.go(index))

        def loaded(texture):
            if texture:
                picture.set_paintable(texture)
            else:
                frame.add_overlay(Gtk.Image(icon_name="image-x-generic-symbolic", css_classes=["icon-24"]))
        load_texture(path, 160, loaded)
        return button

    # --- which one
    def go(self, index: int) -> None:
        if not 0 <= index < len(self.photos):
            return
        if self.tools:
            self.release()  # what is being pulled stays in this photo
            self.note()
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
        for told in self.went:
            told()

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
    def _active(self) -> Optional[Tool]:
        return next((tool for tool in self.tools if tool.active), None)

    @property
    def busy(self) -> bool:
        return bool(self._active and self._active.alone)

    def _toggled(self, button: Gtk.ToggleButton) -> None:
        if button.get_active():
            for other in self._modes:
                if other is not button:
                    other.set_active(False)
        self._name_modes()
        self.canvas.point()
        self._refresh()

    def _refresh(self) -> None:
        for tool in self.tools:
            tool.refresh()
        if self.tools:
            self.show_row()
            self._show_modes()

    def _show_modes(self) -> None:
        """A tool that can do nothing with this photo is grey and says why. One that is on stays, to be turned off."""
        for tool in self.tools:
            why = "" if tool.active or tool.page is not self else tool.lacking()
            for button in tool.buttons:
                button.set_sensitive(not why)
                button.set_tooltip_text(why or button.tip)

    def show_row(self) -> None:
        """Of the tool that is on, or else of one that has something to offer."""
        shown = self._active or next((tool for tool in self.tools if tool.open), None)
        for tool in self.tools:
            tool.row.set_visible(tool is shown)
        self.idle.set_visible(shown is None)

    @property
    def _pointed(self) -> List[Tool]:
        """Those that the pointer is for."""
        if self._closed:
            return []  # the pointer leaves the page after its tools were closed
        return [self._active] if self._active else [tool for tool in self.tools if tool.always]

    def serves(self, tool: Tool) -> bool:
        """Whether the pointer is for that tool now."""
        return tool in self._pointed

    def hover(self, x: float, y: float) -> None:
        for tool in self._pointed:
            tool.hover(x, y)

    def leave(self) -> None:
        for tool in self._pointed:
            tool.leave()

    def click(self, x: float, y: float) -> None:
        for tool in self._pointed:
            tool.click(x, y)
        if self.tools:
            self.note()

    def grab(self, x: float, y: float) -> bool:
        self._held = next((tool for tool in self.tools if tool is self._active and tool.grab(x, y)), None)
        return bool(self._held)

    def pull(self, dx: float, dy: float) -> None:
        if self._held:
            self._held.pull(dx, dy)

    def release(self) -> None:
        held, self._held = self._held, None
        if held:
            held.release()
            self.note()

    # --- undo
    def touched(self) -> None:
        """Something may have changed. A slider that is pulled, or a number that is clicked up, is one step."""
        self._show_history()
        self._show_modes()
        if not self._watch:
            self._seen = self._states()
            self._watch = GLib.timeout_add(300, self._settled)

    def _states(self) -> List[Any]:
        return [tool.state() for tool in self.tools]

    def _settled(self) -> bool:
        now = self._states()
        if self._held or now != self._seen:
            self._seen = now
            return True
        self._watch = 0
        self.note()
        return False

    def note(self) -> None:
        """What the user has done until now is a step."""
        if not self._held:
            self.history.note(self.photo)
            self._show_history()

    def accept(self, tool: Tool) -> None:
        """What changed since `note` was not the user's doing."""
        if not self._held:  # else it becomes a part of the pull
            self.history.accept(tool)

    def _show_history(self) -> None:
        self.undoing.set_sensitive(self.history.can_undo or any(tool.unfinished for tool in self.tools))
        self.redoing.set_sensitive(self.history.can_redo)

    def undo(self) -> None:
        self.note()
        half = next((tool for tool in self.tools if tool.unfinished), None)
        if half:
            half.step_back()
        elif not self._held:
            self._went(self.history.undo())

    def redo(self) -> None:
        self.note()
        if not self._held:
            self._went(self.history.redo())

    def _went(self, step: Optional[Step]) -> None:
        if step and step.where != self.photo and step.where in self.photos:
            self.go_to(step.where)
        self._show_history()

    def _moved(self, *_args) -> None:
        if self._closed:
            return
        self._fit()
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

    def shut(self) -> None:
        """Before it is gone from the screen: its tools let go and write down what they have."""
        self._hidden()

    def _hidden(self, *_args) -> None:
        if self._closed:
            return
        self._closed = True
        if self._watch:
            GLib.source_remove(self._watch)
            self._watch = 0
        self.canvas.show(None)
        for tool in self.tools:
            tool.close()

    def close(self) -> None:
        views = self.get_ancestor(Adw.NavigationView)
        if views and views.get_visible_page() is self:
            views.pop()

    def _key(self, _controller, key: int, _code, state) -> bool:
        name = Gdk.keyval_name(key) or ""
        if state & Gdk.ModifierType.CONTROL_MASK and self.tools and name.lower() in ("z", "y"):
            self.redo() if name.lower() == "y" or state & Gdk.ModifierType.SHIFT_MASK else self.undo()
            return True
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        if isinstance(self.get_root().get_focus(), Gtk.Text):  # a number is being written
            if name == "Escape":
                self.canvas.grab_focus()
            return name == "Escape"
        focus = self.get_root().get_focus()
        if focus and focus.get_ancestor(Gtk.Popover):  # something is being chosen from a list
            return False
        plain = name.lower() if len(name) == 1 else name
        if plain == "Escape" and any(tool.cancel() for tool in self._pointed) or any(tool.key(plain) for tool in self.tools):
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
