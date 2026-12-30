"""The list of what has been measured on the photos: point at a row to see which one it is, click it
to keep it highlighted, hide it, or remove it. And the same as it goes with a message."""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence

from gi.repository import GLib, Gtk, Pango

from .i18n import _
from .measuring import Taken
from .projects import Size

KINDS = {"distance": _("Distance"), "height": _("Height"), "angle": _("Angle"), "area": _("Area")}


def line(size: Size) -> str:
    return f"{size.number}. {KINDS.get(size.kind, size.kind)}: {size.text}"


class SizeList(Gtk.Box):
    """The measurements that were sent."""

    def __init__(self, sizes: Sequence[Size]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=3, css_classes=["bubble", "mine", "sizes"])
        for size in sizes:
            self.append(Gtk.Label(label=line(size), xalign=0, wrap=True, selectable=True, focusable=False))


class TakenList(Gtk.Box):
    def __init__(self, on_point: Callable[[Optional[Taken]], None], on_choose: Callable[[Taken], None], on_hide: Callable[[Taken, bool], None],
                 on_remove: Callable[[Taken], None], on_clear: Callable[[], None], on_copy: Callable[[], None], on_send: Callable[[], None]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["listing"])
        self.on_point, self.on_choose, self.on_hide, self.on_remove = on_point, on_choose, on_hide, on_remove
        head = Gtk.Box(spacing=2)
        head.append(Gtk.Label(label=_("Measurements"), xalign=0, hexpand=True, css_classes=["heading"]))
        self.copy = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text=_("Copy the measurements as text"), css_classes=["flat"], focus_on_click=False)
        self.copy.connect("clicked", lambda *_a: on_copy())
        self.send = Gtk.Button(icon_name="mail-send-symbolic", tooltip_text=_("Write to the agent about the measurements"), css_classes=["flat"], focus_on_click=False)
        self.send.connect("clicked", lambda *_a: on_send())
        self.clear = Gtk.Button(icon_name="edit-clear-all-symbolic", tooltip_text=_("Remove the measurements"), css_classes=["flat"], focus_on_click=False)
        self.clear.connect("clicked", lambda *_a: on_clear())
        for button in (self.copy, self.send, self.clear):
            head.append(button)
        self.append(head)
        self.empty = Gtk.Label(label=_("What you measure will be listed here."), xalign=0, wrap=True, css_classes=["caption", "dim-label"])
        self.append(self.empty)
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.scroll = Gtk.ScrolledWindow(child=self.rows, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, vexpand=True)
        self.append(self.scroll)
        self._shown: Dict[Taken, Gtk.Widget] = {}
        self._fresh = False  # a row was added and is not in sight yet
        self.scroll.get_vadjustment().connect("changed", self._to_newest)

    def _to_newest(self, rows: Gtk.Adjustment) -> None:
        if self._fresh and rows.get_upper() > rows.get_page_size() > 0:
            self._fresh = False
            GLib.idle_add(lambda: rows.set_value(rows.get_upper()))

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
            row.kind.set_label("" if taken.around is not None else KINDS[taken.kind])  # an area says what it is, and is long
            row.pick.set_tooltip_text(self._means(taken))
            row.eye.set_icon_name("view-conceal-symbolic" if taken.hidden else "view-reveal-symbolic")
            row.eye.set_tooltip_text(_("Show it in the photos") if taken.hidden else _("Hide it in the photos"))
            for name, on in (("chosen", taken is chosen), ("away", taken.hidden)):
                (row.add_css_class if on else row.remove_css_class)(name)
        self.empty.set_visible(not done)
        self.scroll.set_visible(bool(done))
        for button in (self.copy, self.send):
            button.set_visible(any(taken.told for taken in done))
        self.clear.set_visible(bool(done))

    @staticmethod
    def _means(taken: Taken) -> str:
        if not taken.assumed:
            return _("Highlight it in the photos")
        return _("Right if the marks are on the same things in both photos") if any(end.guessed for end in taken.ends) else _("Right if its places lie on the surface")

    def _row(self, taken: Taken) -> Gtk.Widget:
        row = _Row()
        row.eye.connect("clicked", lambda *_a: self.on_hide(taken, not taken.hidden))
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
        self.eye = Gtk.Button(css_classes=["flat", "circular"], valign=Gtk.Align.CENTER, focus_on_click=False)
        self.number = Gtk.Label(css_classes=["number", "caption"], valign=Gtk.Align.CENTER)
        self.value = Gtk.Label(xalign=0, css_classes=["heading"])
        self.kind = Gtk.Label(xalign=1, hexpand=True, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption", "dim-label"])
        words = Gtk.Box(spacing=8)
        for widget in (self.number, self.value, self.kind):
            words.append(widget)
        self.pick = Gtk.Button(child=words, css_classes=["flat"], hexpand=True, focus_on_click=False)
        self.remove = Gtk.Button(icon_name="window-close-symbolic", css_classes=["flat", "circular"], valign=Gtk.Align.CENTER, focus_on_click=False,
                                 tooltip_text=_("Remove this measurement"))
        for widget in (self.eye, self.pick, self.remove):
            self.append(widget)
