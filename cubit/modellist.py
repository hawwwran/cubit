"""The list of models beside the photos: the eye shows or hides one, a click on its name chooses it,
which is what the tools at the top work with."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional

from gi.repository import Gtk, Pango

from .i18n import _


class Listed(NamedTuple):
    path: Path
    about: str
    visible: bool
    own: bool  # can be deleted
    coming: bool = False  # shown, but not seen yet


class ModelList(Gtk.Box):
    def __init__(self, on_eye: Callable[[Path], None], on_choose: Callable[[Path], None], on_delete: Callable[[Path], None],
                 on_point: Callable[[Optional[Path]], None], on_add: Callable[[], None]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["listing"])
        self.on_eye, self.on_choose, self.on_delete, self.on_point = on_eye, on_choose, on_delete, on_point
        head = Gtk.Box(spacing=8)
        head.append(Gtk.Label(label=_("Models"), xalign=0, hexpand=True, css_classes=["heading"]))
        self.add = Gtk.Button(icon_name="list-add-symbolic", css_classes=["flat"], focus_on_click=False,
                              tooltip_text=_("Add your own model: STEP, STL, 3MF or OBJ"))
        self.add.connect("clicked", lambda *_a: on_add())
        head.append(self.add)
        self.append(head)
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.scroll = Gtk.ScrolledWindow(child=self.rows, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=320)
        self.append(self.scroll)
        self.note = Gtk.Label(xalign=0, wrap=True, css_classes=["caption", "dim-label"])
        self.append(self.note)  # below, so that the rows stay under the pointer when it comes and goes
        self.shown: Dict[Path, _Row] = {}

    def show(self, models: List[Listed], chosen: Optional[Path], note: str) -> None:
        paths = [model.path for model in models]
        for path in [path for path in self.shown if path not in paths]:
            self.rows.remove(self.shown.pop(path))
        before = None
        for model in models:
            row = self.shown.get(model.path)
            if not row:
                row = self.shown[model.path] = self._row(model)
                self.rows.append(row)
            self.rows.reorder_child_after(row, before)
            before = row
            row.show(model, model.path == chosen)
        self.note.set_label(note)
        self.note.set_visible(bool(note))
        self.scroll.set_visible(bool(models))

    def _row(self, model: Listed) -> _Row:
        row = _Row(model)
        row.eye.connect("clicked", lambda *_a: self.on_eye(model.path))
        row.pick.connect("clicked", lambda *_a: self.on_choose(model.path))
        row.delete.connect("clicked", lambda *_a: self.on_delete(model.path))
        over = Gtk.EventControllerMotion()
        over.connect("enter", lambda *_a: self.on_point(model.path))
        over.connect("leave", lambda *_a: self.on_point(None))
        row.add_controller(over)
        return row


class _Row(Gtk.Box):
    def __init__(self, model: Listed):
        super().__init__(css_classes=["row"])
        self.eye = Gtk.Button(css_classes=["flat", "circular"], valign=Gtk.Align.CENTER, focus_on_click=False)
        self.seen, self.busy = Gtk.Image(), Gtk.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        words.append(Gtk.Label(label=model.path.stem, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, css_classes=["heading"]))
        self.about = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption", "dim-label"])
        words.append(self.about)
        self.pick = Gtk.Button(child=words, css_classes=["flat"], hexpand=True, focus_on_click=False, tooltip_text=model.path.stem)
        self.delete = Gtk.Button(icon_name="user-trash-symbolic", css_classes=["flat", "circular"], valign=Gtk.Align.CENTER, focus_on_click=False,
                                 tooltip_text=_("Delete this model from the project"), visible=model.own)
        for widget in (self.eye, self.pick, self.delete):
            self.append(widget)

    def show(self, model: Listed, chosen: bool) -> None:
        self.seen.set_from_icon_name("view-reveal-symbolic" if model.visible else "view-conceal-symbolic")
        self.eye.set_child(self.busy if model.coming else self.seen)
        self.busy.set_spinning(model.coming)
        self.eye.set_tooltip_text(_("Hide the model (Space)") if model.visible else _("Show the model over the photos"))
        self.about.set_label(model.about)
        for name, on in (("chosen", chosen), ("away", not model.visible)):
            (self.add_css_class if on else self.remove_css_class)(name)
