"""What has been measured on the photos, in the list on the right of the window: each with its name,
which can be changed, and its value. The eye hides one in the photos, a click shows it there, the rest
is behind its ⋯. Who answers for what happens then is its driver: the tool that measures while the
photos are open, else the shelf. And the same measurements as they go with a message."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, NamedTuple, Optional, Protocol, Sequence

from gi.repository import Gdk, Gtk, Pango

from .i18n import _
from .listing import Entry, Section, more
from .projects import Size

KINDS = {"distance": _("Distance"), "height": _("Height"), "angle": _("Angle"), "area": _("Area")}


def line(size: Size) -> str:
    return f"{size.number}. {size.name or KINDS.get(size.kind, size.kind)}: {size.text}"


class SizeList(Gtk.Box):
    """The measurements that were sent."""

    def __init__(self, sizes: Sequence[Size]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=3, css_classes=["bubble", "mine", "sizes"])
        for size in sizes:
            self.append(Gtk.Label(label=line(size), xalign=0, wrap=True, selectable=True, focusable=False))


class Told(NamedTuple):
    """A measurement as its row shows it."""
    key: Any  # what its driver knows it by
    name: str
    text: str
    kind: str
    hidden: bool
    can_tell: bool  # there is a number to copy or to write to the agent
    hint: str = ""


class Driver(Protocol):
    def locate(self, key: Any) -> None: ...  # shows it in the photos, highlighted
    def hide(self, key: Any, hidden: bool) -> None: ...
    def rename(self, key: Any, name: str) -> None: ...
    def remove(self, key: Any) -> None: ...
    def point(self, key: Any) -> None: ...  # None when the pointer left
    def copy(self, key: Any = None) -> None: ...  # that one, or all of them
    def send(self, key: Any = None) -> None: ...
    def clear(self) -> None: ...


class TakenList(Section):
    def __init__(self):
        super().__init__(_("Measurements"), _("What you measure in the photos will be listed here."))
        self.driver: Optional[Driver] = None
        self.copy = self.action("edit-copy-symbolic", _("Copy the measurements as text"), lambda: self.driver.copy())
        self.send = self.action("mail-send-symbolic", _("Write to the agent about the measurements"), lambda: self.driver.send())
        self.clear = self.action("edit-clear-all-symbolic", _("Remove the measurements"), lambda: self.driver.clear())
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.fill(self.rows)
        self._shown: Dict[Any, _Row] = {}

    def show(self, done: List[Told], chosen: Any = None) -> None:
        keys = [told.key for told in done]
        # Forgotten before they leave: a row that goes from under the pointer says so, and this is asked for again.
        for row in [self._shown.pop(key) for key in [key for key in self._shown if key not in keys]]:
            self.rows.remove(row)
        fresh, before = None, None
        for told in done:
            row = self._shown.get(told.key)
            if not row:
                row = fresh = self._shown[told.key] = self._row(told.key)
                self.rows.append(row)
            self.rows.reorder_child_after(row, before)
            before = row
            row.show(told, told.key is chosen or told.key == chosen)
        for button in (self.copy, self.send):
            button.set_visible(any(told.can_tell for told in done))
        self.clear.set_visible(bool(done))
        self.tell(len(done))
        if fresh and len(done) > 1:
            self.bring(fresh)

    def _row(self, key: Any) -> _Row:
        row = _Row(lambda: self._offer(row), lambda name: self.driver.rename(key, name))
        row.eye.connect("clicked", lambda *_a: self.driver.hide(key, not row.told.hidden))
        row.clicked.connect("released", lambda *_a: self.driver.locate(key))
        over = Gtk.EventControllerMotion()
        over.connect("enter", lambda *_a: self.driver.point(key))
        over.connect("leave", lambda *_a: self.driver.point(None))
        row.add_controller(over)
        return row

    def _offer(self, row: _Row) -> List[Entry]:
        key = row.told.key
        about: List[Entry] = [(_("Copy as text"), lambda: self.driver.copy(key)), (_("Write to the agent about it"), lambda: self.driver.send(key))]
        return [(_("Show in the photos"), lambda: self.driver.locate(key)), (_("Rename"), row.rename), *(about if row.told.can_tell else ()), None,
                (_("Remove"), lambda: self.driver.remove(key))]


class _Row(Gtk.Box):
    def __init__(self, offer: Callable[[], List[Entry]], on_name: Callable[[str], None]):
        super().__init__(css_classes=["row", "measured"])
        self.told: Optional[Told] = None
        self._on_name = on_name
        self.eye = Gtk.Button(css_classes=["flat", "circular"], valign=Gtk.Align.CENTER, focus_on_click=False)
        self.name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption-heading"])
        self.pencil = Gtk.Button(icon_name="document-edit-symbolic", css_classes=["flat", "circular", "pencil"], valign=Gtk.Align.CENTER, focus_on_click=False,
                                 tooltip_text=_("Rename"))
        self.pencil.connect("clicked", lambda *_a: self.rename())
        named = Gtk.Box(spacing=2)
        named.append(self.name)
        named.append(self.pencil)
        self.entry = Gtk.Entry(max_length=60, hexpand=True, css_classes=["name-entry"])
        self.entry.update_property([Gtk.AccessibleProperty.LABEL], [_("Name of the measurement")])
        self.entry.connect("activate", lambda *_a: self._named(True))
        left = Gtk.EventControllerFocus()
        left.connect("leave", lambda *_a: self._named(True))
        self.entry.add_controller(left)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, key, *_a: key == Gdk.KEY_Escape and self._named(False))
        self.entry.add_controller(keys)
        self.top = Gtk.Stack(hhomogeneous=False)
        self.top.add_named(named, "name")
        self.top.add_named(self.entry, "entry")
        self.value = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["heading"])
        self.kind = Gtk.Label(xalign=1, hexpand=True, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption", "dim-label"])
        below = Gtk.Box(spacing=8)
        below.append(self.value)
        below.append(self.kind)
        self.words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER, css_classes=["words"])
        self.words.append(self.top)
        self.words.append(below)
        self.words.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        self.clicked = Gtk.GestureClick(button=1)
        self.words.add_controller(self.clicked)
        self.more = more(_("What to do with this measurement"), offer)
        for widget in (self.eye, self.words, self.more):
            self.append(widget)
        right = Gtk.GestureClick(button=3)
        right.connect("pressed", lambda *_a: self.more.popup())
        self.add_controller(right)

    def show(self, told: Told, chosen: bool) -> None:
        self.told = told
        self.name.set_label(told.name)
        self.value.set_label(told.text or "…")
        self.value.set_tooltip_text(told.text)
        self.kind.set_label("" if told.kind == "area" else KINDS.get(told.kind, ""))  # an area says what it is, and is long
        self.words.set_tooltip_text(told.hint or _("Show it in the photos"))
        self.eye.set_icon_name("view-conceal-symbolic" if told.hidden else "view-reveal-symbolic")
        self.eye.set_tooltip_text(_("Show it in the photos") if told.hidden else _("Hide it in the photos"))
        for name, on in (("chosen", chosen), ("away", told.hidden)):
            (self.add_css_class if on else self.remove_css_class)(name)

    def rename(self) -> None:
        self.entry.set_text(self.told.name)
        self.top.set_visible_child_name("entry")
        self.entry.grab_focus()

    def _named(self, keep: bool) -> bool:
        """Back to the name as it is shown; True so that Escape goes no further."""
        if self.top.get_visible_child_name() != "entry":
            return False
        self.top.set_visible_child_name("name")
        name = self.entry.get_text().strip()
        if keep and name and name != self.told.name:
            self._on_name(name)
        return True
