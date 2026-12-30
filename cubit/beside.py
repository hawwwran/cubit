"""Another photo beside the one that is being measured, to see and to point at the same place there."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from gi.repository import Gtk

from .gallery import SOON, WHOLE, Canvas, Hand
from .i18n import _
from .marks import Marks
from .placing import Spot
from .waiting import Searching
from .widgets import load_texture

CLOSE = .16  # of a photo, shown around a place that was found


class Beside(Gtk.Overlay, Hand):
    busy = True

    def __init__(self, on_click: Callable[[Spot], None], on_turn: Callable[[int], None], on_moved: Callable[[], None]):
        super().__init__(visible=False, css_classes=["beside"], overflow=Gtk.Overflow.HIDDEN)
        self.canvas, self.marks, self.on_click = Canvas(), Marks(), on_click
        self.canvas.hand = self
        self.canvas.connect("moved", lambda *_a: on_moved())
        self.photo: Optional[Path] = None
        self._around: Optional[Spot] = None  # to be shown from near once there is a picture
        self.name = Gtk.Label(css_classes=["osd", "over", "name"], halign=Gtk.Align.START, valign=Gtk.Align.START)
        self.set_child(self.canvas)
        self.add_overlay(self.marks)
        self.add_overlay(self.name)
        self.searching = Searching()
        self.add_overlay(self.searching)
        self.ways = []
        for icon, tip, step, side in (("go-previous-symbolic", _("Compare with the previous photo"), -1, Gtk.Align.START),
                                      ("go-next-symbolic", _("Compare with the next photo"), 1, Gtk.Align.END)):
            button = Gtk.Button(icon_name=icon, tooltip_text=tip, css_classes=["osd", "circular", "way"], halign=side, valign=Gtk.Align.CENTER,
                                focus_on_click=False)
            button.connect("clicked", lambda _b, s=step: on_turn(s))
            self.add_overlay(button)
            self.ways.append(button)

    def show(self, photo: Path, name: str, around: Optional[Spot], more: bool) -> None:
        """`around` is a place of the photo, 0 to 1; None for all of it. `more`: there are others to go to."""
        self.name.set_label(name)
        for button in self.ways:
            button.set_visible(more)
        if photo != self.photo:
            self.photo, self._around = photo, around
            self.canvas.show(None)
            for size in (SOON, WHOLE):
                load_texture(photo, size, lambda texture, p=photo: self._loaded(p, texture))
        elif around != self._around:
            self._around = around
            self._look()

    def _loaded(self, photo: Path, texture) -> None:
        shown = self.canvas.texture
        if photo != self.photo or not texture or shown and shown.get_width() >= texture.get_width():
            return
        self.canvas.show(texture, keep_view=shown is not None)
        if not shown:
            self._look()

    def _look(self) -> None:
        if self._around:
            self.canvas.show_around(*self._around, CLOSE)
        else:
            self.canvas.reset()

    def click(self, x: float, y: float) -> None:
        spot = self.canvas.spot(x, y)
        if spot:
            self.on_click(spot)
