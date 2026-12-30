"""A note under photos: what the set is good for together, and which photo more would help. What it
says comes from quality.py."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Sequence

from gi.repository import Gtk

from . import detect
from .i18n import _
from .quality import BAD, FAIR, GOOD, advice

_ICONS = {GOOD: "emblem-ok-symbolic", FAIR: "dialog-warning-symbolic", BAD: "dialog-error-symbolic"}


class SetNote(Gtk.Box):
    def __init__(self, **more):
        super().__init__(spacing=10, css_classes=["set-note"], visible=False, **more)
        self.icon = Gtk.Image(valign=Gtk.Align.START, pixel_size=16)
        self.spinner = Gtk.Spinner(valign=Gtk.Align.START)
        self.title = Gtk.Label(xalign=0, wrap=True, css_classes=["heading"])
        self.tips = Gtk.Label(xalign=0, wrap=True, css_classes=["caption"])
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        words.append(self.title)
        words.append(self.tips)
        for widget in (self.icon, self.spinner, words):
            self.append(widget)
        self._photos: List[Path] = []
        self._found: Dict[Path, object] = {}
        self._turn, self._filling = 0, False

    def show(self, photos: Sequence[Path]) -> None:
        """Of these photos, in this order. With none the note is gone."""
        if list(photos) == self._photos and len(self._found) == len(self._photos):
            return
        self._photos, self._found = list(photos), {}
        self._turn += 1
        self._filling = True
        for photo in self._photos:
            detect.examine(photo, lambda found, photo=photo, turn=self._turn: self._tell(turn, photo, found))
        self._filling = False
        self._render()

    def _tell(self, turn: int, photo: Path, found) -> None:
        if turn == self._turn:
            self._found[photo] = found
            if not self._filling:
                self._render()

    def _render(self) -> None:
        waiting = len(self._found) < len(self._photos)
        said = None if waiting else advice([self._found[photo] for photo in self._photos])
        self.set_visible(bool(self._photos) and (waiting or bool(said)))
        self.spinner.set_visible(waiting)
        self.spinner.set_spinning(waiting)
        self.icon.set_visible(bool(said))
        self.tips.set_visible(bool(said and said.tips))
        for level in (GOOD, FAIR, BAD):
            self.remove_css_class(level)
        if waiting:
            self.title.set_label(_("Checking the photos"))
        elif said:
            self.add_css_class(said.level)
            self.icon.set_from_icon_name(_ICONS[said.level])
            self.title.set_label(said.title)
            self.tips.set_label("\n".join(said.tips))
