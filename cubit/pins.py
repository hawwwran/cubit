"""Numbered pins on photos: what the user wants to ask about or have fixed. The gallery's tool
that puts them there, and the thumbnail that shows them."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable, List, NamedTuple, Optional, Sequence, Tuple

from gi.repository import Graphene, Gsk, Gtk

from .gallery import Tool, mode
from .i18n import _
from .marks import COLOR, HALO, rgba
from .projects import Pin
from .widgets import Photo
from .zoom import sp

NEAR = 16  # pixels at the usual size of the text, to take hold of a pin

Frame = Tuple[float, float, float, float]  # where the whole photo lies in the widget


class Drawn(NamedTuple):
    number: int
    x: float  # parts of the photo
    y: float


class Pins(Gtk.Widget):
    def __init__(self, radius: float):
        super().__init__(can_target=False, overflow=Gtk.Overflow.HIDDEN)
        self.radius, self.pins = radius, ()
        self.frame: Callable[[], Optional[Frame]] = lambda: None

    def show(self, pins: Sequence[Drawn]) -> None:
        self.pins = pins
        self.queue_draw()

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        frame = self.frame()
        if not frame:
            return
        around = sp(self.radius)  # the number in it grows with the text
        for number, px, py in self.pins:
            x, y = frame[0] + px * frame[2], frame[1] + py * frame[3]
            for radius, color in ((around + 2, HALO), (around, COLOR)):
                path = Gsk.PathBuilder()
                path.add_circle(Graphene.Point().init(x, y), radius)
                snapshot.append_fill(path.to_path(), Gsk.FillRule.WINDING, rgba(color))
            layout = self.create_pango_layout(None)
            layout.set_markup(f'<span size="{int(self.radius * 850)}"><b>{number}</b></span>')
            width, height = layout.get_pixel_size()
            snapshot.save()
            snapshot.translate(Graphene.Point().init(x - width / 2, y - height / 2))
            snapshot.append_layout(layout, rgba((1, 1, 1, 1)))
            snapshot.restore()


def numbered(pins: Sequence[Pin], photo: str) -> List[Drawn]:
    """Those in one photo; the numbers go on through all the photos."""
    return [Drawn(n, pin.x, pin.y) for n, pin in enumerate(pins, 1) if pin.photo == photo]


class PinnedPhoto(Photo):
    """A thumbnail with the pins in it."""

    def __init__(self, path: Path, size: int, pins: Sequence[Drawn], **more):
        super().__init__(path, size, **more)
        layer = Pins(9)
        layer.frame = self._frame
        self.picture.connect("notify::paintable", lambda *_a: layer.queue_draw())
        self.add_overlay(layer)
        self.show_pins = layer.show
        self.show_pins(pins)

    def _frame(self) -> Optional[Frame]:
        picture = self.picture.get_paintable()
        width, height = self.get_width(), self.get_height()
        if not picture:
            return None
        w, h = picture.get_intrinsic_width(), picture.get_intrinsic_height()
        scale = max(width / w, height / h)  # the thumbnail is filled, and the rest cut off
        return (width - w * scale) / 2, (height - h * scale) / 2, w * scale, h * scale


class PinTool(Tool):
    alone = True

    def __init__(self, project: Path, pins: Sequence[Pin], on_pins: Callable[[List[Pin]], None], on_write: Callable[[], None],
                 over: Callable[[], str] = lambda: ""):
        """`pins` belong to the message being written; `on_pins` gets them after every change and
        `on_write` goes there. `over` says which model is seen over the photo."""
        super().__init__(mode("mark-location-symbolic", _("Mark"), _("Mark a place to ask about (P)")))
        self.project, self.pins = project, list(pins)
        self.on_pins, self.over = on_pins, over
        self.layer = Pins(13)
        self._held: Optional[Tuple[int, float, float]] = None
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        words.append(Gtk.Label(label=_("Click what you want to ask about"), xalign=0, wrap=True, css_classes=["heading"]))
        words.append(Gtk.Label(label=_("The numbers go with your next message."), xalign=0, wrap=True, css_classes=["caption", "dim-label"]))
        self.clear = Gtk.Button(icon_name="edit-clear-all-symbolic", tooltip_text=_("Remove the marks"), css_classes=["flat"],
                                valign=Gtk.Align.CENTER, focus_on_click=False)
        self.clear.connect("clicked", lambda *_a: self._change([]))
        self.write = Gtk.Button(label=_("Write"), css_classes=["suggested-action"], valign=Gtk.Align.CENTER, focus_on_click=False,
                                tooltip_text=_("Back to the chat, to write about the marks"))
        self.write.connect("clicked", lambda *_a: on_write())
        top = Gtk.Box(spacing=10, hexpand=True)
        for widget in (words, self.clear, self.write):
            top.append(widget)
        self.row.append(top)
        self.button.set_active(bool(self.pins))

    @property
    def _here(self) -> str:
        photo = self.page.photo
        return str(photo.relative_to(self.project)) if self.project in photo.parents else ""

    def _change(self, pins: List[Pin]) -> None:
        self.pins = pins
        self.on_pins(list(pins))
        self.refresh()

    def _spot(self, x: float, y: float) -> Optional[Tuple[float, float]]:
        frame = self.page.canvas.frame()
        if not frame:
            return None
        px, py = (x - frame[0]) / frame[2], (y - frame[1]) / frame[3]
        return (px, py) if 0 <= px <= 1 and 0 <= py <= 1 else None

    def _near(self, x: float, y: float) -> Optional[int]:
        frame = self.page.canvas.frame()
        away = [(math.dist((x, y), (frame[0] + pin.x * frame[2], frame[1] + pin.y * frame[3])), i)
                for i, pin in enumerate(self.pins) if frame and pin.photo == self._here]
        return min(away)[1] if away and min(away)[0] <= sp(NEAR) else None

    # --- the pointer
    def click(self, x: float, y: float) -> None:
        spot = self._spot(x, y)
        if spot and self._near(x, y) is None:
            self._change([*self.pins, Pin(self._here, *spot, self.over())])

    def grab(self, x: float, y: float) -> bool:
        i, frame = self._near(x, y), self.page.canvas.frame()
        if i is None:
            return False
        self._held = i, frame[0] + self.pins[i].x * frame[2], frame[1] + self.pins[i].y * frame[3]
        return True

    def pull(self, dx: float, dy: float) -> None:
        i, x, y = self._held
        spot = self._spot(x + dx, y + dy)
        if spot and i < len(self.pins) and self.pins[i].photo == self._here:
            self._change([*self.pins[:i], self.pins[i]._replace(x=spot[0], y=spot[1]), *self.pins[i + 1:]])

    def key(self, name: str) -> bool:
        if name == "p":
            self.button.set_active(not self.active)
        elif name in ("BackSpace", "Delete") and self.active:
            if self.pins:
                self._change(self.pins[:-1])
        else:
            return False
        return True

    def state(self) -> Tuple[Pin, ...]:
        return tuple(self.pins)

    def restore(self, state: Tuple[Pin, ...]) -> None:
        self._change(list(state))
        self.button.set_active(True)

    def cancel(self) -> bool:
        self.button.set_active(False)
        return True

    def refresh(self) -> None:
        if not self.page:
            return
        if self.layer.get_parent() is None:
            self.layer.frame = lambda: self.page and self.page.canvas.frame()
            self.page.add_layer(self.layer)
        self.page.touched()
        self.layer.set_visible(self.active)
        self.layer.show(numbered(self.pins, self._here))
        self.clear.set_visible(bool(self.pins))
        self.write.set_visible(bool(self.pins))
