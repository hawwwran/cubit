"""The pieces a chat is made of: photos, result files, formatted text."""

from __future__ import annotations

import os
import shutil
import sys
import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from . import markup  # noqa: E402
from .i18n import _  # noqa: E402
from .mesh import Unreadable  # noqa: E402
from .projects import ADDED_TYPES, IMAGE_TYPES, MODEL_TYPES  # noqa: E402
from .quality import Quality  # noqa: E402

KINDS = {
    ".stl": "3D model for printing", ".3mf": "3D model for printing", ".step": "3D model for CAD", ".stp": "3D model for CAD",
    ".sc": "SolidCraft design", ".obj": "3D model", ".glb": "3D model", ".dxf": "CAD drawing", ".pdf": "Document",
    ".csv": "Table", ".xlsx": "Table", ".md": "Notes", ".txt": "Notes", ".json": "Data",
}


def kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    return _(KINDS.get(ext, "Picture" if ext in IMAGE_TYPES else "File"))


def human_size(size: int) -> str:
    for unit in ("B", "kB", "MB"):
        if size < 1000:
            return f"{size:.0f} {unit}" if unit != "MB" else f"{size:.1f} {unit}"
        size /= 1000
    return f"{size:.1f} GB"


def in_background(work: Callable, done: Callable) -> None:
    """done(what `work` returned, or None when the model cannot be read), on the main thread."""
    def run():
        try:
            result = work()
        except Unreadable as error:
            print(f"viewer: {error}", file=sys.stderr)
            result = None
        GLib.idle_add(lambda: done(result) and False)
    threading.Thread(target=run, daemon=True).start()


def choose_photos(widget: Gtk.Widget, done: Callable[[List[Path]], None]) -> None:
    kinds = Gtk.FileFilter(name=_("Photos"))  # only a proposal: other files can still come
    for kind in ("image/jpeg", "image/png", "image/heic", "image/heif", "image/webp", "image/tiff"):
        kinds.add_mime_type(kind)
    for ext in ("heic", "heif"):
        kinds.add_suffix(ext)
    _choose(widget, _("Add photos"), kinds, done)


def choose_models(widget: Gtk.Widget, done: Callable[[List[Path]], None]) -> None:
    kinds = Gtk.FileFilter(name=_("Models (STEP, STL, 3MF, OBJ)"))
    for ext in ADDED_TYPES:
        kinds.add_suffix(ext[1:])
    _choose(widget, _("Add a model"), kinds, done)


def _choose(widget: Gtk.Widget, title: str, kinds: Gtk.FileFilter, done: Callable[[List[Path]], None]) -> None:
    filters = Gio.ListStore.new(Gtk.FileFilter)
    filters.append(kinds)
    dialog = Gtk.FileDialog(title=title, filters=filters)

    def chosen(source, result):
        try:
            files = source.open_multiple_finish(result)
        except GLib.Error:
            return
        paths = [Path(f.get_path()) for f in files if f.get_path()]
        if paths:
            done(paths)
    dialog.open_multiple(widget.get_root(), None, chosen)


def load_texture(path: Path, size: Optional[int], done: Callable[[Optional[Gdk.Texture]], None]) -> None:
    """Loads a picture scaled to `size`, or as it is, off the main thread; done(None) when it cannot be shown."""
    def work():
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), size, size, True) if size else GdkPixbuf.Pixbuf.new_from_file(str(path))
            pixbuf = pixbuf.apply_embedded_orientation()
        except GLib.Error:
            pixbuf = None

        def show():
            done(Gdk.Texture.new_for_pixbuf(pixbuf) if pixbuf else None)
        GLib.idle_add(show)
    threading.Thread(target=work, daemon=True).start()


def clear(box: Gtk.Widget) -> None:
    while child := box.get_first_child():
        box.remove(child)


class Photo(Gtk.Overlay):
    """A square thumbnail, with what the cube detector found once it is known."""

    def __init__(self, path: Path, size: int, on_remove: Optional[Callable] = None, on_open: Optional[Callable] = None):
        """`size` is in pixels at the usual zoom; the stylesheet has a class for each one in use."""
        super().__init__(css_classes=["photo", f"size-{size}"], overflow=Gtk.Overflow.HIDDEN)
        self.path = path
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        self._tell(path.name)
        self.set_child(self.picture)
        self.badge = Gtk.Label(css_classes=["badge"], halign=Gtk.Align.START, valign=Gtk.Align.END, visible=False)
        self.add_overlay(self.badge)
        self.grade: Optional[Gtk.Widget] = None
        if on_remove:
            button = Gtk.Button(icon_name="window-close-symbolic", css_classes=["photo-remove"], halign=Gtk.Align.END,
                                valign=Gtk.Align.START, tooltip_text=_("Remove"))
            button.connect("clicked", lambda *_a: on_remove(self))
            self.add_overlay(button)
        if on_open:
            click = Gtk.GestureClick()
            click.connect("released", lambda *_a: on_open(path))
            self.add_controller(click)
            self.set_cursor(Gdk.Cursor.new_from_name("pointer"))

        def loaded(texture):
            if texture:
                self.picture.set_paintable(texture)
            else:
                self.set_child(Gtk.Image(icon_name="image-x-generic-symbolic", css_classes=["icon-32"], opacity=.5, tooltip_text=self.picture.get_tooltip_text()))
        load_texture(path, size * 2 if size < 200 else size, loaded)

    def _tell(self, tip: str) -> None:
        """On the picture, not on the whole: there it would also show over the details of the grade."""
        self.picture.set_tooltip_text(tip)
        self.get_child() and self.get_child().set_tooltip_text(tip)

    def set_found(self, found) -> None:
        """What detect.examine says; None while that is not known."""
        cubes = found.cubes if found else None
        if self.grade:
            self.remove_overlay(self.grade)
            self.grade = None
        if found and found.quality:
            self.grade = _grade(found.quality)
            self.add_overlay(self.grade)
        self.badge.set_visible(cubes is not None)
        if cubes is None:
            return
        self.badge.set_label("\u2002".join(cubes) if cubes else _("No cube"))
        self.badge.set_css_classes(["badge", "found" if cubes else "none"])
        self._tell(self.path.name if cubes else
                   _("No cube was found in this photo. It can only be used for looking, not for measuring."))


def _grade(quality: Quality) -> Gtk.Widget:
    """The grade of a photo; a click tells what it comes from."""
    popover = Gtk.Popover(css_classes=["review"])
    popover.connect("map", lambda *_a: popover.get_child() or popover.set_child(_review(quality)))
    button = Gtk.MenuButton(child=Gtk.Label(label=f"{quality.score}/10"), popover=popover, halign=Gtk.Align.START, valign=Gtk.Align.START,
                            css_classes=["badge", quality.level], tooltip_text=_("Quality of the photo. Click for the details."))
    button.connect("notify::active", lambda *_a: button.set_has_tooltip(not button.get_active()))  # it would cover the details
    return button


def _review(quality: Quality) -> Gtk.Widget:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=["review-size"])
    top = Gtk.Box(spacing=10)
    top.append(Gtk.Label(label=f"{quality.score}/10", css_classes=["badge", quality.level], valign=Gtk.Align.CENTER))
    top.append(Gtk.Label(label=_("Quality of the photo"), xalign=0, css_classes=["heading"]))
    box.append(top)
    box.append(Gtk.Label(label=quality.verdict, xalign=0, wrap=True, max_width_chars=40))
    for level, label, value, tip in quality.rows():
        line = Gtk.Box(spacing=9)
        line.append(Gtk.Box(css_classes=["level", level], valign=Gtk.Align.CENTER))
        line.append(Gtk.Label(label=label, xalign=0, hexpand=True, wrap=True))
        line.append(Gtk.Label(label=value, xalign=1, css_classes=["dim-label"]))
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        row.append(line)
        if tip:
            row.append(Gtk.Label(label=tip, xalign=0, wrap=True, max_width_chars=40, margin_start=18, css_classes=["caption", "dim-label"]))
        box.append(row)
    return box


def toast(widget: Gtk.Widget, text: str) -> None:
    root = widget.get_root()
    window = root if hasattr(root, "toast") else getattr(root, "get_transient_for", lambda: None)()
    if window and hasattr(window, "toast"):
        window.toast(text)


def save_copy(widget: Gtk.Widget, path: Path) -> None:
    def copy(target: Path, done: Callable[[str], None]) -> None:
        try:
            shutil.copyfile(path, target)
        except OSError as error:
            done(str(error))
        else:
            done("")
    save_as(widget, path.name, _("Save a copy"), copy)


def save_as(widget: Gtk.Widget, name: str, title: str, write: Callable[[Path, Callable[[str], None]], None]) -> None:
    """Asks where to; write(the file, done) then calls done with "" or with what went wrong."""
    dialog = Gtk.FileDialog(initial_name=name, title=title)
    downloads = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
    if downloads and os.path.isdir(downloads):
        dialog.set_initial_folder(Gio.File.new_for_path(downloads))

    def chosen(source, result):
        try:
            target = source.save_finish(result)
        except GLib.Error:
            return  # closed
        if not target.get_path():
            toast(widget, _("Could not save: {error}").format(error=target.get_uri()))
            return
        write(Path(target.get_path()), lambda error: toast(widget, _("Could not save: {error}").format(error=error) if error else
                                                           _("Saved as {name}").format(name=target.get_basename())))
    dialog.save(widget.get_root(), None, chosen)


def open_file(widget: Gtk.Widget, path: Path) -> None:
    def opened(launcher, result):
        try:
            launcher.launch_finish(result)
        except GLib.Error as error:
            if not error.matches(Gtk.DialogError.quark(), Gtk.DialogError.DISMISSED):
                toast(widget, _("No application can open this file. Save a copy and open it yourself."))
    Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).launch(widget.get_root(), None, opened)


class Scaled(Gtk.Widget):
    """A picture that keeps its shape: at most `limit` in size, narrower when there is less room."""

    def __init__(self, texture: Gdk.Texture, limit: tuple):
        super().__init__()
        self.texture = texture
        self.ratio = texture.get_height() / texture.get_width()
        self.width = int(min(limit[0], limit[1] / self.ratio, texture.get_width()))

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return min(120, self.width), self.width, -1, -1
        height = int((min(for_size, self.width) if for_size > 0 else self.width) * self.ratio)
        return height, height, -1, -1

    def do_snapshot(self, snapshot):
        self.texture.snapshot(snapshot, self.get_width(), self.get_height())


class PhotoGrid(Gtk.LayoutManager):
    """Photos in rows of two to four, 4:3, the rows set to the right."""
    LEAST = 112  # pixels at the usual zoom, the `size` to make the photos with; the other lengths follow what the style makes of it

    def do_get_request_mode(self, _widget):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    @staticmethod
    def _lengths(children):
        """The least and the most a photo is wide, and the gap between two."""
        least = children[0].measure(Gtk.Orientation.HORIZONTAL, -1)[0] if children else PhotoGrid.LEAST
        return least, least * 3 // 2, least // 14

    def _cells(self, children, width):
        count, (least, most, gap) = len(children), self._lengths(children)
        columns = min(count, 4, max(1, (width + gap) // (least * 7 // 6 + gap)))
        columns = max(columns, min(count, 2))
        cell = max(least, min(most, (width - gap * (columns - 1)) // columns))
        return columns, cell, max(least, cell * 3 // 4), gap

    def do_measure(self, widget, orientation, for_size):
        children = list(widget)
        count, (least, most, gap) = len(children), self._lengths(children)
        wide = lambda n, cell: n * cell + (n - 1) * gap  # noqa: E731
        if orientation == Gtk.Orientation.HORIZONTAL:
            return wide(min(count, 2), least), wide(min(count, 4), most), -1, -1
        columns, _cell, high, _gap = self._cells(children, for_size if for_size > 0 else 10000)
        return (total := wide(-(-count // columns), high)), total, -1, -1

    def do_allocate(self, widget, width, _height, _baseline):
        children = list(widget)
        columns, cell, high, gap = self._cells(children, width)
        for i, child in enumerate(children):
            row = children[i - i % columns:][:columns]
            place = Gdk.Rectangle()
            place.width, place.height = cell, high
            place.x = width - len(row) * cell - (len(row) - 1) * gap + (i % columns) * (cell + gap)
            place.y = (i // columns) * (high + gap)
            child.measure(Gtk.Orientation.HORIZONTAL, -1)  # GTK wants to be asked before it is told
            child.size_allocate(place, -1)


class Hug(Gtk.LayoutManager):
    """Its one child as wide as it wants to be, at the start or end. An halign would do that too,
    but then GTK asks for the height at the full width, and wrapped text runs over what is below."""

    def __init__(self, end: bool = False):
        super().__init__()
        self.end = end

    def do_get_request_mode(self, _widget):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, widget, orientation, for_size):
        child = widget.get_first_child()
        least, natural, _least_base, _base = child.measure(Gtk.Orientation.HORIZONTAL, -1)
        if orientation == Gtk.Orientation.HORIZONTAL:
            return least, natural, -1, -1
        least, natural, _least_base, _base = child.measure(orientation, min(for_size, natural) if for_size > 0 else natural)
        return least, natural, -1, -1

    def do_allocate(self, widget, width, height, _baseline):
        child, place = widget.get_first_child(), Gdk.Rectangle()
        place.width = min(width, child.measure(Gtk.Orientation.HORIZONTAL, -1)[1])
        place.x, place.height = width - place.width if self.end else 0, height
        child.size_allocate(place, -1)


def hug(child: Gtk.Widget, end: bool = False) -> Gtk.Widget:
    box = Gtk.Box(layout_manager=Hug(end))
    box.append(child)
    return box


class Preview(Gtk.Button):
    """A picture among the results, as wide as it needs to be; a click enlarges it."""

    def __init__(self, path: Path, on_open: Callable[[Path], None]):
        super().__init__(css_classes=["preview", "flat"], halign=Gtk.Align.START, overflow=Gtk.Overflow.HIDDEN,
                         tooltip_text=_("Click to enlarge"))
        self.connect("clicked", lambda *_a: on_open(path))

        def loaded(texture):
            if texture:
                self.set_child(Scaled(texture, (520, 460)))
            else:
                self.set_visible(False)
        load_texture(path, 1100, loaded)


class FileCard(Gtk.Box):
    def __init__(self, path: Path):
        super().__init__(spacing=12, css_classes=["file"])
        ext = path.suffix.lower()
        icon = "cubit-model-symbolic" if ext in MODEL_TYPES and ext != ".dxf" else "cubit-plan-symbolic" if ext == ".dxf" else "text-x-generic-symbolic"
        self.append(Gtk.Image(icon_name=icon, css_classes=["kind", "icon-20"], valign=Gtk.Align.CENTER))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        text.append(Gtk.Label(label=path.name, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, css_classes=["heading"]))
        size = path.stat().st_size if path.exists() else 0
        text.append(Gtk.Label(label=f"{kind_of(path)} · {human_size(size)}", xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption", "dim-label"]))
        self.append(text)
        for name, tip, action in (("adw-external-link-symbolic", _("Open"), open_file), ("document-save-symbolic", _("Save a copy"), save_copy)):
            button = Gtk.Button(icon_name=name, tooltip_text=tip, valign=Gtk.Align.CENTER, css_classes=["flat", "circular"])
            button.connect("clicked", lambda b, a=action: a(b, path))
            self.append(button)


class RichText(Gtk.Box):
    """Markdown laid out as labels, code and tables; set_text can be called as it grows."""

    def __init__(self, text: str = ""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self._blocks: List = []
        self.set_text(text)

    def set_text(self, text: str) -> None:
        blocks = markup.parse(text)
        same = 0
        while same < min(len(blocks), len(self._blocks)) and blocks[same] == self._blocks[same]:
            same += 1
        children = list(self)
        if same == len(blocks) - 1 and len(children) == len(blocks) and blocks[-1][0] == "text" == self._blocks[-1][0]:
            children[-1].set_markup(self._valid(blocks[-1][1]))
        else:
            for child in children[same:]:
                self.remove(child)
            for block in blocks[same:]:
                self.append(self._widget(block))
        self._blocks = blocks

    @staticmethod
    def _valid(text: str) -> str:
        try:
            Pango.parse_markup(text, -1, "\0")
            return text
        except GLib.Error:
            return GLib.markup_escape_text(text)

    def _label(self, text: str, **more) -> Gtk.Label:
        label = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True, focusable=False, **more)
        label.set_markup(self._valid(text))
        return label

    def _widget(self, block) -> Gtk.Widget:
        kind, content = block
        if kind == "text":
            return self._label(content, css_classes=["body-text"])
        if kind == "code":
            label = Gtk.Label(label=content, xalign=0, selectable=True, focusable=False, css_classes=["code"])
            return Gtk.ScrolledWindow(child=label, vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        grid = Gtk.Grid(css_classes=["table"], halign=Gtk.Align.START, overflow=Gtk.Overflow.HIDDEN)
        for y, row in enumerate(content):
            for x, cell in enumerate(row):
                grid.attach(self._label(cell, hexpand=True, css_classes=["head"] if y == 0 else ["line"]), x, y, 1, 1)
        return grid
