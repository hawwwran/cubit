"""A note under photos: what the set is good for together, and which photo more would help. What it
says comes from quality.py."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence

from gi.repository import Gtk

from . import detect
from .i18n import _
from .quality import BAD, FAIR, GOOD, Advice, advice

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
        self._said: Optional[Advice] = None
        self._turn, self._waiting = 0, False

    def show(self, photos: Sequence[Path]) -> None:
        """Of these photos, in this order. With none the note is gone."""
        if list(photos) == self._photos:
            return
        self._photos, self._waiting = list(photos), True
        self._turn += 1
        detect.examine_all(self._photos, lambda found, turn=self._turn: self._tell(turn, found))
        self._render()

    def _tell(self, turn: int, found: List) -> None:
        if turn == self._turn:
            self._said, self._waiting = advice(found), False
            self._render()

    def _render(self) -> None:
        waiting, said = self._waiting, None if self._waiting else self._said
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
