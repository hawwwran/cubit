"""The models of a project in the list on the right of the window, each once with all the formats it was
made in: the eye shows or hides it over the photos, a click opens it in 3D, or chooses it over the photos
while they are open, the rest is behind its ⋯.
Who answers for what happens then is its driver: the tool over the photos while they are open, else
the shelf."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Protocol

from gi.repository import Gtk, Pango

from .i18n import _
from .listing import Entry, Section, confirm, more
from .projects import IMAGE_TYPES, ModelSet
from .viewer import picture_of
from .widgets import kind_of, load_texture, open_file, save_copy


class Listed(NamedTuple):
    model: ModelSet
    folder: Path  # of the project
    about: str
    visible: Optional[bool]  # over the photos; None for one that cannot be shown there
    coming: bool = False  # shown, but not seen yet
    away: bool = False  # hidden while the photos are looked at
    chosen_by_click: bool = False  # the photos are open and it can be shown over them: a click chooses it there, and 3D is in its menu

    @property
    def path(self) -> Path:
        """The file that stands for it: the one to look at, when there is one."""
        return self.folder / (self.model.viewed or self.model.files[0])


class Driver(Protocol):
    def eye(self, model: Path) -> None: ...
    def over(self, model: Path) -> None: ...  # shows it over the photos, ready to be moved
    def pick(self, model: Path) -> None: ...  # a click on a row with chosen_by_click: chooses it, or lets go of the chosen one
    def delete(self, model: ModelSet) -> None: ...
    def point(self, model: Optional[Path]) -> None: ...
    def add(self) -> None: ...


Draw = Callable[[Path, Callable[[Optional[Path]], None]], None]  # (the model, done(its picture or None))


def formats(model: ModelSet) -> str:
    return " · ".join(dict.fromkeys(Path(name).suffix[1:].upper() for name in model.files))


class ModelList(Section):
    def __init__(self, on_view: Callable[[Path], None], on_gone: Callable[[], None], draw: Draw):
        """`on_view` opens a model in 3D; `on_gone` is told that one was deleted; `draw` makes a picture of a model that brings none."""
        super().__init__(_("Models"), _("There is no model yet. Add your own, or let the agent make one."))
        self.on_view, self.on_gone, self.draw = on_view, on_gone, draw
        self.driver: Optional[Driver] = None
        self.action("list-add-symbolic", _("Add your own model: STEP, STL, 3MF or OBJ"), lambda: self.driver.add())
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.fill(self.rows)
        self.shown: Dict[Path, _Row] = {}

    def show(self, models: List[Listed], chosen: Optional[Path], note: str = "") -> None:
        paths = [model.path for model in models]
        # Forgotten before they leave: a row that goes from under the pointer says so, and this is asked for again.
        for row in [self.shown.pop(path) for path in [path for path in self.shown if path not in paths]]:
            self.rows.remove(row)
        before = None
        for model in models:
            row = self.shown.get(model.path)
            if not row:
                row = self.shown[model.path] = self._row(model)
                self.rows.append(row)
            self.rows.reorder_child_after(row, before)
            before = row
            row.show(model, model.path == chosen)
        self.tell(len(models), note)

    def _row(self, model: Listed) -> _Row:
        row = _Row(model, lambda: self._offer(row.model), self.draw)
        row.eye.connect("clicked", lambda *_a: self.driver.eye(model.path))
        row.pick.connect("clicked", lambda *_a: self.driver.pick(model.path) if row.model.chosen_by_click else self.on_view(model.path))
        over = Gtk.EventControllerMotion()
        over.connect("enter", lambda *_a: self.driver.point(model.path))
        over.connect("leave", lambda *_a: self.driver.point(None))
        row.add_controller(over)
        return row


    def _offer(self, model: Listed) -> List[Entry]:
        files = [model.folder / name for name in model.model.files]

        def each(do: Callable[[Gtk.Widget, Path], None]):
            """With one file, the thing itself; with more of them, the choice of the format."""
            if len(files) == 1:
                return lambda: do(self, files[0])
            return [(f"{path.suffix[1:].upper()} · {kind_of(path)}", lambda path=path: do(self, path)) for path in files]
        seen: List[Entry] = [*([(_("View in 3D"), lambda: self.on_view(model.path))] if model.model.viewed else ()),
                             *([(_("Show over the photos"), lambda: self.driver.over(model.path))] if model.model.shown else ())]
        return [*seen, (_("Save a copy"), each(save_copy)), (_("Open in another application"), each(open_file)), None,
                (_("Delete"), lambda: self._ask_delete(model))]

    def _ask_delete(self, model: Listed) -> None:
        body = _("It will be deleted from this project. The file you added it from stays.") if model.model.own else \
            _("All its files ({formats}) will be deleted from this project for good.").format(formats=formats(model.model))
        def delete() -> None:
            self.driver.delete(model.model)
            self.on_gone()
        confirm(self, _("Delete {name}?").format(name=model.model.name), body, delete)


class _Row(Gtk.Box):
    def __init__(self, model: Listed, offer: Callable[[], List[Entry]], draw: Draw):
        super().__init__(css_classes=["row"])
        self.model, self._draw = model, draw
        self.eye = Gtk.Button(css_classes=["flat", "circular"], valign=Gtk.Align.CENTER, focus_on_click=False)
        self.seen, self.busy = Gtk.Image(), Gtk.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True)
        frame = Gtk.Overlay(child=Gtk.Box(css_classes=["model-size"]), css_classes=["model-picture"], overflow=Gtk.Overflow.HIDDEN, valign=Gtk.Align.CENTER)
        self.icon = Gtk.Image(icon_name="cubit-model-symbolic", css_classes=["dim-label", "icon-18"])
        frame.add_overlay(self.icon)
        frame.add_overlay(self.picture)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        words.append(Gtk.Label(label=model.model.name, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, css_classes=["heading"]))
        self.about = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption", "dim-label"])
        words.append(self.about)
        inside = Gtk.Box(spacing=8)
        inside.append(frame)
        inside.append(words)
        self.pick = Gtk.Button(child=inside, css_classes=["flat"], hexpand=True, focus_on_click=False)
        self.more = more(_("What to do with this model"), offer)
        for widget in (self.eye, self.pick, self.more):
            self.append(widget)
        right = Gtk.GestureClick(button=3)
        right.connect("pressed", lambda *_a: self.more.popup())
        self.add_controller(right)
        self._picture()

    def _picture(self) -> None:
        """The picture inside its 3MF, which shows it from one side; else one that lies beside it, as the app draws
        for a result; else one that is drawn now, of a model that can be looked at."""
        def loaded(texture) -> None:
            if texture:
                self.picture.set_paintable(texture)
                self.icon.set_visible(False)

        def beside(texture=None) -> None:
            path = self.model.path
            drawn = next((path.with_suffix(ext) for ext in sorted(IMAGE_TYPES) if path.with_suffix(ext).is_file()), None)
            if texture:
                loaded(texture)
            elif drawn:
                load_texture(drawn, 120, loaded)
            elif self.model.model.viewed:
                self._draw(path, lambda kept: kept and load_texture(kept, 120, loaded))
        if self.model.model.shown:
            picture_of(self.model.path, beside)
        else:
            beside()

    def show(self, model: Listed, chosen: bool) -> None:
        self.model = model
        can = model.visible is not None
        self.eye.set_sensitive(can)
        self.eye.set_opacity(1 if can else 0)
        self.seen.set_from_icon_name("view-reveal-symbolic" if model.visible else "view-conceal-symbolic")
        self.eye.set_child(self.busy if model.coming else self.seen)
        self.busy.set_spinning(model.coming)
        self.eye.set_tooltip_text(_("Hide the model (Space)") if model.visible else _("Show the model over the photos"))
        self.about.set_label(model.about)
        click = (_("Click to cancel the choice") if chosen else _("Click to choose it in the photo")) if model.chosen_by_click else \
            _("Click to view it in 3D") if model.model.viewed else ""
        self.pick.set_tooltip_text("\n".join(filter(None, (model.model.name, formats(model.model), click))))
        for name, on in (("chosen", chosen), ("away", model.away)):
            (self.add_css_class if on else self.remove_css_class)(name)
