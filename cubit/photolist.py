"""The photos of a project in the list on the right of the window: small pictures with the grade of each,
one of them marked while it is the one shown large."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional

from gi.repository import Gtk

from . import detect
from .i18n import _
from .listing import Entry, Section, more
from .widgets import load_texture, open_file, save_copy

ACROSS = 3  # in a row


class PhotoList(Section):
    def __init__(self, on_open: Callable[[Path], None], on_delete: Callable[[Path], None], on_add: Callable[[], None]):
        super().__init__(_("Photos"), _("No photos yet. Add some, or drop them into the window."))
        self.on_open, self.on_delete = on_open, on_delete
        self.action("list-add-symbolic", _("Add photos"), on_add)
        self.tiles = Gtk.Grid(column_homogeneous=True, column_spacing=6, row_spacing=6)
        self.fill(self.tiles)
        self._shown: Dict[Path, _Tile] = {}
        self._order: List[Path] = []
        self._marked: Optional[Path] = None

    def show(self, photos: List[Path]) -> None:
        for path in [path for path in self._shown if path not in photos]:
            self.tiles.remove(self._shown.pop(path))
        fresh = [path for path in photos if path not in self._shown]
        for path in fresh:
            self._shown[path] = _Tile(path, self.on_open, self._offer)
        if photos != self._order:
            for path in [path for path in self._order if path in self._shown]:
                self.tiles.remove(self._shown[path])
            for place, path in enumerate(photos):
                self.tiles.attach(self._shown[path], place % ACROSS, place // ACROSS, 1, 1)
            self._order = list(photos)
        self.mark(self._marked)
        self.tell(len(photos))
        if fresh and len(fresh) < len(photos):
            self.bring(self._shown[fresh[-1]])

    def mark(self, shown: Optional[Path]) -> None:
        """The one that is seen large now."""
        self._marked = shown
        for path, tile in self._shown.items():
            (tile.add_css_class if path == shown else tile.remove_css_class)("shown")

    def _offer(self, path: Path) -> List[Entry]:
        return [(_("Open"), lambda: self.on_open(path)), (_("Save a copy"), lambda: save_copy(self, path)),
                (_("Open in another application"), lambda: open_file(self, path)), None, (_("Delete"), lambda: self.on_delete(path))]


class _Tile(Gtk.Overlay):
    def __init__(self, path: Path, on_open: Callable[[Path], None], offer: Callable[[Path], List[Entry]]):
        super().__init__(css_classes=["tile"], overflow=Gtk.Overflow.HIDDEN)
        picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        frame = Gtk.Overlay(child=Gtk.Box(css_classes=["tile-size"]))
        frame.add_overlay(picture)  # there it takes the size of the box, not of the photo
        button = Gtk.Button(child=frame, tooltip_text=path.name, css_classes=["flat"], focus_on_click=False)
        button.connect("clicked", lambda *_a: on_open(path))
        self.set_child(button)
        self.grade = Gtk.Label(css_classes=["badge"], halign=Gtk.Align.START, valign=Gtk.Align.END, visible=False, can_target=False)
        self.add_overlay(self.grade)
        self.more = more(_("What to do with this photo"), lambda: offer(path))
        self.more.set_css_classes(["circular", "tile-more"])
        self.more.set_halign(Gtk.Align.END)
        self.more.set_valign(Gtk.Align.START)
        self.add_overlay(self.more)
        right = Gtk.GestureClick(button=3)
        right.connect("pressed", lambda *_a: self.more.popup())
        self.add_controller(right)

        def loaded(texture) -> None:
            if texture:
                picture.set_paintable(texture)
            else:
                frame.add_overlay(Gtk.Image(icon_name="image-x-generic-symbolic", css_classes=["icon-24"]))
        load_texture(path, 200, loaded)
        detect.examine(path, self._found)

    def _found(self, found) -> None:
        """The grade as the photo has it in the conversation, or that it has no cube."""
        quality = found.quality if found else None
        if quality:
            self.grade.set_label(f"{quality.score}/10" if found.cubes else _("No cube"))
            self.grade.set_css_classes(["badge", quality.level if found.cubes else "none"])
            self.grade.set_tooltip_text(quality.verdict)
        self.grade.set_visible(bool(quality))
