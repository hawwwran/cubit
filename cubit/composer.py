"""Where the user writes: a card with the photos waiting to be sent, the text and Send."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import List, Optional

from gi.repository import Gdk, GLib, GObject, Gtk

from . import detect
from .i18n import _
from .pins import PinnedPhoto, numbered
from .projects import Pin, Project, Size, photo_paths
from .setnote import SetNote
from .takenlist import line
from .widgets import Photo, choose_photos, toast
from .zoom import sp


class _Sizes(Gtk.Overlay):
    """The measurements that go with the message."""

    def __init__(self, sizes: List[Size], on_remove):
        super().__init__(css_classes=["photo", "sizes"], tooltip_text="\n".join(map(line, sizes)))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, valign=Gtk.Align.CENTER, margin_start=8, margin_end=8)
        box.append(Gtk.Image(icon_name="cubit-ruler-symbolic", css_classes=["icon-20"]))
        box.append(Gtk.Label(label=_("Measurements: {count}").format(count=len(sizes)), css_classes=["caption"], ellipsize=3))
        self.set_child(box)
        button = Gtk.Button(icon_name="window-close-symbolic", css_classes=["photo-remove"], halign=Gtk.Align.END, valign=Gtk.Align.START, tooltip_text=_("Remove"))
        button.connect("clicked", lambda *_a: on_remove())
        self.add_overlay(button)


class Composer(Gtk.Box):
    __gsignals__ = {
        "send": (GObject.SignalFlags.RUN_FIRST, None, (str, object, object, object)),  # the text, the photos, the pins, the sizes
        "stop": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "photos": (GObject.SignalFlags.RUN_FIRST, None, ()),  # one was added to the project, or removed
    }

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["composer"])
        self.project: Optional[Project] = None
        self._drafts: dict = {}   # project id -> (text, [relative paths], [pins], [sizes])
        self._running = False
        self._copying = 0

        self.strip = Gtk.Box(spacing=8, margin_top=5, margin_start=5, margin_end=5, margin_bottom=2)
        self.strip_scroll = Gtk.ScrolledWindow(child=self.strip, vscrollbar_policy=Gtk.PolicyType.NEVER,
                                               propagate_natural_height=True, visible=False)
        self.append(self.strip_scroll)
        self.note = SetNote()  # about the project's photos with those that are being added
        self.append(self.note)
        self.pins: List[Pin] = []
        self.sizes: List[Size] = []

        row = Gtk.Box(spacing=4)
        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text=_("Add photos"), valign=Gtk.Align.END, css_classes=["flat", "circular", "send"])
        add.connect("clicked", self.choose)
        row.append(add)

        self.text = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=9, bottom_margin=8, left_margin=4, right_margin=4,
                                 accepts_tab=False, hexpand=True)
        self.text.update_property([Gtk.AccessibleProperty.LABEL], [_("Message")])
        self.text.get_buffer().connect("changed", self._refresh)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.text.add_controller(keys)
        scroll = Gtk.ScrolledWindow(child=self.text, hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL, propagate_natural_height=True,
                                    valign=Gtk.Align.CENTER, hexpand=True)
        text_size = scroll.get_settings()  # room for as many lines at any size of the text

        def fit(*_args) -> None:
            scroll.set_max_content_height(sp(180))
        text_size.connect("notify::gtk-xft-dpi", fit)
        fit()
        self.hint = Gtk.Label(label=_("What do you need? Drop photos here too."), xalign=0, valign=Gtk.Align.CENTER, margin_start=5,
                              css_classes=["hint"], can_target=False, ellipsize=3)
        overlay = Gtk.Overlay(child=scroll, valign=Gtk.Align.CENTER)
        overlay.add_overlay(self.hint)
        row.append(overlay)

        self.button = Gtk.Button(valign=Gtk.Align.END)
        self.button.connect("clicked", self._clicked)
        row.append(self.button)
        self.append(row)
        self._refresh()

    # --- project
    def show_project(self, project: Optional[Project], running: bool) -> None:
        if self.project:
            self._drafts[self.project.id] = (self.words(), self.photos(), self.pins, self.sizes)
        self.project = project
        text, photos, pins, sizes = self._drafts.pop(project.id, ("", [], [], [])) if project else ("", [], [], [])
        self._clear_photos()
        self.text.get_buffer().set_text(text)
        for relative in photos:
            self._show_photo(relative)
        self.set_pins(pins)
        self.set_sizes(sizes)
        self.set_running(running)

    def set_running(self, running: bool) -> None:
        self._running = running
        self._refresh()

    def set_asked(self, asked: bool) -> None:
        self.hint.set_label(_("Write your answer") if asked else _("What do you need? Drop photos here too."))

    # --- contents
    def words(self) -> str:
        buffer = self.text.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip()

    def set_words(self, text: str) -> None:
        self.text.get_buffer().set_text(text)
        self.text.grab_focus()

    def photos(self) -> List[str]:
        return [child.relative for child in self.strip if isinstance(child, Photo) and not isinstance(child, PinnedPhoto)]

    def _clear_photos(self) -> None:
        for child in list(self.strip):
            self.strip.remove(child)
        self.pins, self.sizes = [], []
        self.strip_scroll.set_visible(False)
        self.note.show([])

    def set_pins(self, pins: List[Pin]) -> None:
        """What is marked in the photos, for the message being written."""
        self.pins = pins
        there = {child.relative: child for child in self.strip if isinstance(child, PinnedPhoto)}
        marked = dict.fromkeys(pin.photo for pin in pins)
        for relative in there.keys() - marked.keys():
            self.strip.remove(there[relative])
        for relative in marked:
            if relative in there:
                there[relative].show_pins(numbered(pins, relative))
                continue
            photo = PinnedPhoto(self.project.path / relative, 76, numbered(pins, relative), on_remove=self._remove_pins)
            photo.relative = relative
            self.strip.append(photo)
        self.strip_scroll.set_visible(self.strip.get_first_child() is not None)
        self._refresh()

    def set_sizes(self, sizes: List[Size]) -> None:
        """What was measured on the photos, for the message being written."""
        self.sizes = sizes
        for child in [child for child in self.strip if isinstance(child, _Sizes)]:
            self.strip.remove(child)
        if sizes:
            self.strip.prepend(_Sizes(sizes, lambda: self.set_sizes([])))
        self.strip_scroll.set_visible(self.strip.get_first_child() is not None)
        self._refresh()

    def _remove_pins(self, photo: PinnedPhoto) -> None:
        self.set_pins([pin for pin in self.pins if pin.photo != photo.relative])

    def _show_photo(self, relative: str) -> None:
        path = self.project.path / relative
        photo = Photo(path, 76, self._remove)
        photo.relative = relative
        self.strip.append(photo)
        self.strip_scroll.set_visible(True)
        detect.examine(path, photo.set_found)
        self._show_note()

    def _show_note(self) -> None:
        self.emit("photos")
        self.note.show([self.project.path / name for name in self.project.photos()] if self.photos() else [])

    def _remove(self, photo) -> None:
        self.project.remove(photo.relative)
        self.strip.remove(photo)
        self.set_pins([pin for pin in self.pins if pin.photo != photo.relative])
        self.strip_scroll.set_visible(self.strip.get_first_child() is not None)
        self._show_note()
        self._refresh()

    def forget(self, relative: str) -> None:
        """A photo of the project was deleted: it does not go with the message, nor what was marked or measured in it."""
        for photo in [child for child in self.strip if isinstance(child, Photo) and child.relative == relative]:
            self.strip.remove(photo)
        self.set_pins([pin for pin in self.pins if pin.photo != relative])
        self.set_sizes([size for size in self.sizes if not any(relative in place for place in size.places)])
        self.strip_scroll.set_visible(self.strip.get_first_child() is not None)
        self._show_note()
        self._refresh()

    def add_files(self, paths: List[Path]) -> None:
        photos, other = photo_paths(paths)
        if other:
            toast(self, _("Only photos can be added"))
        if not photos or not self.project:
            return
        project = self.project
        self._copying += 1
        self._refresh()

        def copy():
            done, failed = [], []
            for photo in photos:
                try:
                    done.append(project.add_photo(photo))
                except OSError as error:
                    failed.append(f"{photo.name}: {error.strerror or error}")
            GLib.idle_add(copied, done, failed)

        def copied(done, failed):
            self._copying -= 1
            if self.project is project:
                for relative in done:
                    self._show_photo(relative)
            else:
                text, waiting, pins, sizes = self._drafts.get(project.id, ("", [], [], []))
                self._drafts[project.id] = (text, waiting + done, pins, sizes)
            if failed:
                toast(self, _("Could not add {name}").format(name=failed[0]))
            self._refresh()
            self.text.grab_focus()
        threading.Thread(target=copy, daemon=True).start()

    def choose(self, *_args) -> None:
        choose_photos(self, self.add_files)

    # --- sending
    def _refresh(self, *_args) -> None:
        self.hint.set_visible(self.text.get_buffer().get_char_count() == 0)
        if self._running:
            self.button.set_icon_name("media-playback-stop-symbolic")
            self.button.set_tooltip_text(_("Stop"))
            self.button.set_css_classes(["circular", "send"])
            self.button.set_sensitive(True)
        else:
            self.button.set_icon_name("go-up-symbolic")
            self.button.set_tooltip_text(_("Send"))
            self.button.set_css_classes(["circular", "suggested-action", "send"])
            self.button.set_sensitive(self._can_send())

    def _can_send(self) -> bool:
        return bool(self.project and not self._running and not self._copying and (self.words() or self.photos() or self.pins or self.sizes))

    def _clicked(self, *_args) -> None:
        if self._running:
            self.emit("stop")
        else:
            self.submit()

    def submit(self) -> None:
        if not self._can_send():
            return
        text, photos, pins, sizes = self.words(), self.photos(), self.pins, self.sizes
        self._clear_photos()
        self.text.get_buffer().set_text("")
        self.emit("send", text, photos, pins, sizes)

    def _key(self, _controller, key, _code, state) -> bool:
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK):
            self.submit()
            return True
        return False
