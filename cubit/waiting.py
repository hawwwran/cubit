"""Says over a photo what is being worked out, so that it is clear that it only takes a while."""

from __future__ import annotations

from gi.repository import Gtk

from .i18n import _


class Waiting(Gtk.Box):
    """The photo behind it is dimmed."""

    def __init__(self):
        super().__init__(css_classes=["waiting"], visible=False)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["card"], halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True)
        self.spinner = Gtk.Spinner(width_request=32, height_request=32)
        self.title = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, css_classes=["heading"])
        self.step = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        self.bar = Gtk.ProgressBar()
        self.note = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=34, css_classes=["caption", "dim-label"])
        for widget in (self.spinner, self.title, self.step, self.bar, self.note):
            card.append(widget)
        self.append(card)

    def show(self, title: str, step: str = "", share: float = 0., note: str = "") -> None:
        """`share` of the work is done; without a title there is nothing to wait for."""
        self.title.set_label(title)
        self.step.set_label(step)
        self.bar.set_fraction(share)
        self.note.set_label(note)
        for widget, there in ((self.step, step), (self.bar, step), (self.note, note)):
            widget.set_visible(bool(there))
        self.spinner.set_spinning(bool(title))
        self.set_visible(bool(title))


class Searching(Gtk.Box):
    """A smaller one, that leaves the photo to be seen."""

    def __init__(self):
        super().__init__(spacing=8, css_classes=["osd", "searching"], halign=Gtk.Align.CENTER, valign=Gtk.Align.END, visible=False, can_target=False)
        self.spinner = Gtk.Spinner()
        self.append(self.spinner)
        self.append(Gtk.Label(label=_("Looking for the place in the other photos"), wrap=True))

    def show(self, searching: bool) -> None:
        self.spinner.set_spinning(searching)
        self.set_visible(searching)
