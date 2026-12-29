from __future__ import annotations

from typing import Callable

from gi.repository import Adw, Gtk

from .agent import MODELS
from .i18n import _
from .settings import CUBES


class Preferences(Adw.PreferencesDialog):
    """Changes apply as they are made; on_change() saves them."""

    def __init__(self, settings: dict, on_change: Callable[[], None]):
        super().__init__(title=_("Preferences"))
        self.settings, self.on_change = settings, on_change

        page = Adw.PreferencesPage(title="Claude", icon_name="user-available-symbolic")
        group = Adw.PreferencesGroup(title="Claude Code")
        model = Adw.ComboRow(title=_("Model"), subtitle=_("Default is the one set in Claude Code"),
                             model=Gtk.StringList.new([_(label) for _id, label in MODELS]))
        ids = [m for m, _label in MODELS]
        model.set_selected(ids.index(settings["model"]) if settings["model"] in ids else 0)
        model.connect("notify::selected", lambda row, _p: self._set("model", ids[row.get_selected()]))
        group.add(model)
        for key, title, in (("claude_config", _("Profile folder, such as ~/.claude-personal")), ("claude_path", _("Path to the claude command"))):
            row = Adw.EntryRow(title=title, text=settings[key], show_apply_button=True)
            row.connect("apply", lambda r, k=key: self._set(k, r.get_text().strip()))
            group.add(row)
        group.set_description(_("Leave the two paths empty to use your usual profile and installation."))
        page.add(group)
        self.add(page)

        page = Adw.PreferencesPage(title=_("Cubes"), icon_name="cubit-model-symbolic")
        page.add(Adw.PreferencesGroup(description=_(
            "Measure each printed cube with a caliper. An error of 0.1 mm in the pattern makes about 7 mm over 5 metres.")))
        for cube in CUBES:
            group = Adw.PreferencesGroup(title=cube)
            for key, title, nominal in (("edge", _("Edge of the cube (mm)"), 100.0), ("marker", _("Width of the black pattern (mm)"), 75.0)):
                row = Adw.SpinRow.new_with_range(nominal - 3, nominal + 3, .05)
                row.set_title(title)
                row.set_digits(2)
                row.set_value(settings["cubes"].get(cube, {}).get(key, nominal))
                row.connect("notify::value", self._size, cube, key)
                group.add(row)
            page.add(group)
        self.add(page)

    def _set(self, key: str, value) -> None:
        self.settings[key] = value
        self.on_change()

    def _size(self, row, _param, cube: str, key: str) -> None:
        sizes = self.settings["cubes"].setdefault(cube, {"edge": 100.0, "marker": 75.0})
        sizes[key] = round(row.get_value(), 2)
        if sizes == {"edge": 100.0, "marker": 75.0}:
            del self.settings["cubes"][cube]
        self.on_change()
