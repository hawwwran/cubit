"""The list of what has been measured on the photos: point at a row to see which one it is, click it
to keep it highlighted, or remove it."""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

from gi.repository import GLib, Gtk, Pango

from .i18n import _
from .measuring import Taken

KINDS = {"distance": _("Distance"), "height": _("Height"), "angle": _("Angle")}


class TakenList(Gtk.Box):
    def __init__(self, on_point: Callable[[Optional[Taken]], None], on_choose: Callable[[Taken], None], on_remove: Callable[[Taken], None], on_clear: Callable[[], None]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["taken"])
        self.on_point, self.on_choose, self.on_remove = on_point, on_choose, on_remove
        self._low = False
        head = self.head = Gtk.Box(spacing=8)
        head.append(Gtk.Label(label=_("Measurements"), xalign=0, hexpand=True, css_classes=["heading"]))
        self.clear = Gtk.Button(icon_name="edit-clear-all-symbolic", tooltip_text=_("Remove the measurements"), css_classes=["flat"], focus_on_click=False)
        self.clear.connect("clicked", lambda *_a: on_clear())
        head.append(self.clear)
        self.append(head)
        self.empty = Gtk.Label(label=_("What you measure will be listed here."), xalign=0, wrap=True, css_classes=["caption", "dim-label"])
        self.append(self.empty)
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.scroll = Gtk.ScrolledWindow(child=self.rows, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        self.append(self.scroll)
        self._shown: Dict[Taken, Gtk.Widget] = {}
        self._fresh = False  # a row was added and is not in sight yet
        self.scroll.get_vadjustment().connect("changed", self._to_newest)

    def _to_newest(self, rows: Gtk.Adjustment) -> None:
        if self._fresh and rows.get_upper() > rows.get_page_size() > 0:
            self._fresh = False
            GLib.idle_add(lambda: rows.set_value(rows.get_upper()))

    def low(self, low: bool) -> None:
        """Little room: two rows at once."""
        self._low = low
        self.scroll.set_max_content_height(72 if low else 2000)
        self.scroll.set_vexpand(not low)

    def show(self, done: List[Taken], chosen: Optional[Taken]) -> None:
        for taken in [t for t in self._shown if t not in done]:
            self.rows.remove(self._shown.pop(taken))
        for taken in done:
            if taken not in self._shown:
                self._shown[taken] = self._row(taken)
                self.rows.append(self._shown[taken])
                self._fresh = True
        for number, taken in enumerate(done, 1):
            row = self._shown[taken]
            row.number.set_label(str(number))
            row.value.set_label(taken.text or "…")
            row.kind.set_label(KINDS[taken.kind])
            row.pick.set_tooltip_text(_("Right if its places lie on the surface") if taken.assumed else _("Highlight it in the photos"))
            (row.add_css_class if taken is chosen else row.remove_css_class)("chosen")
        self.empty.set_visible(not done)
        self.head.set_visible(not self._low or len(done) > 1)
        self.scroll.set_visible(bool(done))
        self.clear.set_visible(bool(done))

    def _row(self, taken: Taken) -> Gtk.Widget:
        row = _Row()
        row.pick.connect("clicked", lambda *_a: self.on_choose(taken))
        row.remove.connect("clicked", lambda *_a: self.on_remove(taken))
        over = Gtk.EventControllerMotion()
        over.connect("enter", lambda *_a: self.on_point(taken))
        over.connect("leave", lambda *_a: self.on_point(None))
        row.add_controller(over)
        return row


class _Row(Gtk.Box):
    def __init__(self):
        super().__init__(css_classes=["row"])
        self.number = Gtk.Label(css_classes=["number", "caption"], valign=Gtk.Align.CENTER)
        self.value = Gtk.Label(xalign=0, css_classes=["heading"])
        self.kind = Gtk.Label(xalign=1, hexpand=True, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption", "dim-label"])
        words = Gtk.Box(spacing=8)
        for widget in (self.number, self.value, self.kind):
            words.append(widget)
        self.pick = Gtk.Button(child=words, css_classes=["flat"], hexpand=True, focus_on_click=False)
        self.remove = Gtk.Button(icon_name="window-close-symbolic", css_classes=["flat", "circular"], valign=Gtk.Align.CENTER, focus_on_click=False,
                                 tooltip_text=_("Remove this measurement"))
        self.append(self.pick)
        self.append(self.remove)
