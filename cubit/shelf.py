"""Everything a project holds, on the right of the window and there all the time: its photos, its models
and what was measured on the photos. While the photos are open, the tools over them answer for the
models and the measurements, which they know as they are right now; else the shelf does, with what is
kept in the project."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence

from gi.repository import Gtk

from .i18n import _
from .measuring import named, sizes_of
from .modellist import Listed, ModelList, formats
from .modelpicture import picture_for
from .photolist import PhotoList
from .projects import ModelSet, Project, Size
from .takenlist import TakenList, Told, line


class Ways(NamedTuple):
    """What the shelf asks the window for."""
    photo: Callable[[Path], None]  # shows it large
    delete_photo: Callable[[Path], None]
    add_photos: Callable[[], None]
    model: Callable[[Path], None]  # opens it in 3D
    over: Callable[[Path], None]  # shows a model over the photos
    add_models: Callable[[], None]
    measurement: Callable[[int], None]  # shows it in the photos: its place among those kept in the project
    write: Callable[[List[Size]], None]  # to the agent, about these
    changed: Callable[[], None]  # there is more or less of something
    gone: Callable[[], None]  # a file that the conversation shows was deleted
    told: Callable[..., None]  # says a line to the user, with a way to take back what was done when one is given


class Shelf(Gtk.ScrolledWindow):
    def __init__(self, ways: Ways):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        self.ways = ways
        self.project: Optional[Project] = None
        self.viewing: Optional[Path] = None  # the model that is open in 3D
        self.photos = PhotoList(ways.photo, ways.delete_photo, ways.add_photos)
        self.models = ModelList(ways.model, ways.gone, lambda model, done: self.project and picture_for(self.project, model, done))
        self.measurements = TakenList()
        self._models, self._measurements = _Models(self), _Measurements(self)
        self.models.driver, self.measurements.driver = self._models, self._measurements
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20, css_classes=["shelf"])
        for section in (self.photos, self.models, self.measurements):
            column.append(section)
        self.set_child(column)

    def show(self, project: Optional[Project]) -> None:
        self.project = project
        self.refresh()

    def settle(self, drivers: Sequence[object]) -> None:
        """The tools over the photos are closed: what they answered for is the shelf's again."""
        if self.models.driver in drivers:
            self.models.driver = self._models
        if self.measurements.driver in drivers:
            self.measurements.driver = self._measurements
        self.refresh()

    def refresh(self) -> None:
        """What is on disk now; of the models and the measurements only while no tool answers for them."""
        project = self.project
        self.photos.show([project.path / name for name in project.photos()] if project else [])
        if self.models.driver is self._models:
            self._models.show()
        if self.measurements.driver is self._measurements:
            self._measurements.show()


class _Models:
    """Answers for the models while no photo is open."""

    def __init__(self, shelf: Shelf):
        self.shelf = shelf

    def show(self) -> None:
        project = self.shelf.project
        seen = project.shown() if project else []
        self.shelf.models.show([Listed(one, project.path, formats(one), one.shown in seen if one.shown else None) for one in project.model_sets()] if project else [],
                               self.shelf.viewing)

    def eye(self, model: Path) -> None:
        project = self.shelf.project
        name, seen = str(model.relative_to(project.path)), project.shown()
        if name not in seen:
            self.shelf.ways.over(model)  # where it is seen, and from then on shown
            return
        project.keep_shown([other for other in seen if other != name])
        self.show()

    def over(self, model: Path) -> None:
        self.shelf.ways.over(model)

    def delete(self, model: ModelSet) -> None:
        self.shelf.project.remove_model(model)
        self.shelf.refresh()

    def point(self, _model: Optional[Path]) -> None: ...

    def add(self) -> None:
        self.shelf.ways.add_models()


class _Measurements:
    """Answers for the measurements while no photo is open: as they were written down, each known by its place among them."""

    def __init__(self, shelf: Shelf):
        self.shelf = shelf

    def _kept(self) -> List[Dict]:
        return named(self.shelf.project.measurements()) if self.shelf.project else []

    def show(self) -> None:
        kept = self._kept()
        can_tell = {size.number - 1 for size in sizes_of(kept)}
        self.shelf.measurements.show([Told(place, one["name"], str(one.get("text") or ""), str(one.get("kind")), bool(one.get("hidden")), place in can_tell)
                                      for place, one in enumerate(kept)])

    def _keep(self, kept: List[Dict]) -> None:
        self.shelf.project.keep_measurements(kept)
        self.show()
        self.shelf.ways.changed()

    def _back(self, kept: List[Dict]) -> Callable[[], None]:
        """Puts them back as they were, unless the user has gone on to something else meanwhile."""
        project = self.shelf.project
        return lambda: self.shelf.project is project and self.shelf.measurements.driver is self and self._keep(kept)

    def _change(self, place: int, **what) -> None:
        kept = self._kept()
        if place < len(kept):
            kept[place] = {**kept[place], **what}
            self._keep(kept)

    def locate(self, place: int) -> None:
        self.shelf.ways.measurement(place)

    def hide(self, place: int, hidden: bool) -> None:
        self._change(place, hidden=hidden)

    def rename(self, place: int, name: str) -> None:
        self._change(place, name=name)

    def point(self, _place: Optional[int]) -> None: ...

    def _sizes(self, place: Optional[int]) -> List[Size]:
        return [size for size in sizes_of(self._kept()) if place is None or size.number == place + 1]

    def copy(self, place: Optional[int] = None) -> None:
        self.shelf.get_clipboard().set("\n".join(map(line, self._sizes(place))))
        self.shelf.ways.told(_("The measurements are copied") if place is None else _("The measurement is copied"))

    def send(self, place: Optional[int] = None) -> None:
        self.shelf.ways.write(self._sizes(place))

    def remove(self, place: int) -> None:
        kept = self._kept()
        if place < len(kept):
            self._keep(kept[:place] + kept[place + 1:])
            self.shelf.ways.told(_("“{name}” is removed").format(name=kept[place]["name"]), self._back(kept))

    def clear(self) -> None:
        kept = self._kept()
        self._keep([])
        self.shelf.ways.told(_("The measurements are removed"), self._back(kept))
