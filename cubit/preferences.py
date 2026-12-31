from __future__ import annotations

from typing import Callable

from gi.repository import Adw, Gdk, GLib, Gtk

from .agents import AGENTS, environment
from .claude import MODELS
from .host import host_cmd
from .i18n import _
from .session import run_lines
from .settings import CUBES
from .toolbox import SkillStatus, skill_argv
from .zoom import PERCENTS, Zoom

# state: (subtitle, icon, its colour, button)
SKILL_STATES = {
    "current": ("Installed and up to date", "object-select-symbolic", "success", ""),
    "outdated": ("Installed, but not the version that belongs to this Cubit", "dialog-warning-symbolic", "warning", "Update"),
    "missing": ("Not installed", "dialog-information-symbolic", "dim-label", "Install"),
    "": ("Could not be checked", "dialog-warning-symbolic", "warning", ""),
}


class Preferences(Adw.PreferencesDialog):
    """Changes apply as they are made; on_change() saves them. `agent` is the one in use now. The size is the zoom's own to keep."""

    def __init__(self, settings: dict, agent: str, on_change: Callable[[], None], zoom: Zoom):
        super().__init__(title=_("Preferences"))
        self.settings, self.agent, self.on_change = settings, agent, on_change

        page = Adw.PreferencesPage(title=_("Agent"), icon_name="user-available-symbolic")
        group = Adw.PreferencesGroup()
        ids = list(AGENTS)
        choice = Adw.ComboRow(title=_("Agent"), subtitle=_("Does the work in all projects, under the same limits"),
                              model=Gtk.StringList.new([module.NAME for module in AGENTS.values()]))
        choice.set_selected(ids.index(agent))
        choice.connect("notify::selected", lambda row, _p: self._choose(ids[row.get_selected()]))
        group.add(choice)
        page.add(group)
        self.groups = {"claude": self._claude_group(), "codex": self._codex_group()}
        for group in self.groups.values():
            page.add(group)
        page.add(self._skill_group())
        self.add(page)
        self._show_agent()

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

        page = Adw.PreferencesPage(title=_("Appearance"), icon_name="preferences-desktop-appearance-symbolic")
        page.add(self._size_group(zoom))
        self.add(page)

    def _size_group(self, zoom: Zoom) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup(title=_("Size"), description=_("Of the text and of everything else. Also Ctrl with the mouse wheel, or Ctrl with +, − and 0."))
        slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, len(PERCENTS) - 1, 1)
        slider.set_round_digits(0)
        slider.set_has_origin(False)
        slider.add_css_class("size-slider")
        slider.update_property([Gtk.AccessibleProperty.LABEL], [_("Size")])
        for step, percent in enumerate(PERCENTS):
            slider.add_mark(step, Gtk.PositionType.BOTTOM, _("{percent}%").format(percent=percent))
        slider.set_value(zoom.props.step)
        held = False

        # While it is dragged the size waits: the slider would move under the pointer with all the rest.
        def chosen(*_args) -> bool:
            if not held:
                focused = slider.is_focus()
                zoom.props.step = round(slider.get_value())
                if focused:  # at some sizes libadwaita lays the dialog out anew, and the focus is gone with the old layout
                    GLib.timeout_add(150, lambda: slider.get_mapped() and not slider.is_focus() and slider.grab_focus() and GLib.SOURCE_REMOVE)
            return GLib.SOURCE_REMOVE

        def button(controller: Gtk.EventControllerLegacy, _event) -> bool:
            nonlocal held
            kind = controller.get_current_event().get_event_type()
            if kind in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.TOUCH_BEGIN):
                held = True
            elif kind in (Gdk.EventType.BUTTON_RELEASE, Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL):
                held = False
                GLib.idle_add(chosen)  # once the slider has made of the release what it does
            return False
        watch = Gtk.EventControllerLegacy(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        watch.connect("event", button)
        slider.add_controller(watch)
        slider.connect("value-changed", chosen)
        follow = zoom.connect("notify::step", lambda *_a: held or slider.set_value(zoom.props.step))
        self.connect("closed", lambda *_a: zoom.disconnect(follow))
        group.add(Adw.PreferencesRow(child=slider, activatable=False))
        return group

    def _set(self, key: str, value) -> None:
        self.settings[key] = value
        self.on_change()
        if key == f"{self.agent}_config":
            self._skill("check")

    # --- the agents
    def _claude_group(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup(title="Claude Code")
        model = Adw.ComboRow(title=_("Model"), subtitle=_("Default is the one set in Claude Code"),
                             model=Gtk.StringList.new([_(label) for _id, label in MODELS]))
        ids = [m for m, _label in MODELS]
        model.set_selected(ids.index(self.settings["claude_model"]) if self.settings["claude_model"] in ids else 0)
        model.connect("notify::selected", lambda row, _p: self._set("claude_model", ids[row.get_selected()]))
        group.add(model)
        self._entries(group, (("claude_config", _("Profile folder, such as ~/.claude-personal")), ("claude_path", _("Path to the claude command"))))
        group.set_description(_("Leave the two paths empty to use your usual profile and installation."))
        return group

    def _codex_group(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup(title="Codex", description=_("Leave a field empty for the usual model, profile and installation."))
        self._entries(group, (("codex_model", _("Model")), ("codex_config", _("Profile folder, such as ~/.codex-personal")),
                              ("codex_path", _("Path to the codex command"))))
        return group

    def _entries(self, group: Adw.PreferencesGroup, rows) -> None:
        for key, title in rows:
            row = Adw.EntryRow(title=title, text=self.settings[key], show_apply_button=True)
            row.connect("apply", lambda r, k=key: self._set(k, r.get_text().strip()))
            group.add(row)

    def _choose(self, agent: str) -> None:
        self.agent = agent
        self._set("agent", agent)
        self._show_agent()

    def _show_agent(self) -> None:
        for name, group in self.groups.items():
            group.set_visible(name == self.agent)
        name = AGENTS[self.agent].NAME
        self.skill_group.set_description(
            _("Cubit always uses its own copy. Install the skill to let {agent} measure from photos outside Cubit too.").format(agent=name))
        self.skill_row.set_title(_("Skill in {agent}").format(agent=name))
        self._skill("check")

    # --- the skill in the agent
    def _skill_group(self) -> Adw.PreferencesGroup:
        self.skill_group = group = Adw.PreferencesGroup(title=_("Measuring skill"))
        self.skill_row = Adw.ActionRow()
        self.skill_icon = Gtk.Stack()
        self.skill_icon.add_named(Gtk.Spinner(spinning=True), "wait")
        self.skill_image = Gtk.Image()
        self.skill_icon.add_named(self.skill_image, "state")
        self.skill_row.add_prefix(self.skill_icon)
        self.skill_button = Gtk.Button(valign=Gtk.Align.CENTER, css_classes=["suggested-action"])
        self.skill_button.connect("clicked", lambda *_a: self._skill("install"))
        self.skill_row.add_suffix(self.skill_button)
        group.add(self.skill_row)
        self.account_row = Adw.ActionRow(title=_("Another version in your Claude account"), visible=False, subtitle=_(
            "Claude Code gets it from your account and could use it instead. Remove it among the skills in Claude's settings."))
        self.account_row.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
        group.add(self.account_row)
        self._skill_run = 0
        return group

    def _skill(self, action: str) -> None:
        self._skill_run += 1
        run, status = self._skill_run, SkillStatus()
        self.skill_icon.set_visible_child_name("wait")
        self.skill_button.set_visible(False)

        def ended(ok, stderr):
            if run != self._skill_run:  # the agent or profile was changed meanwhile
                return
            self._show_skill(status)
            if not ok:
                self.skill_row.set_subtitle(_("Failed: {error}").format(error=(stderr.strip().splitlines() or ["?"])[-1][:200]))
                self.skill_button.set_label(_("Try again"))
                self.skill_button.set_visible(action == "install")
        run_lines(host_cmd(skill_argv(action, self.agent), environment(self.settings)), status.feed, ended)

    def _show_skill(self, status: SkillStatus) -> None:
        subtitle, icon, colour, button = SKILL_STATES.get(status.state, SKILL_STATES[""])
        self.skill_row.set_subtitle(_(subtitle))
        self.skill_image.set_from_icon_name(icon)
        self.skill_image.set_css_classes([colour])
        self.skill_icon.set_visible_child_name("state")
        self.skill_button.set_label(_(button) if button else "")
        self.skill_button.set_visible(bool(button))
        self.account_row.set_visible(status.account)

    def _size(self, row, _param, cube: str, key: str) -> None:
        sizes = self.settings["cubes"].setdefault(cube, {"edge": 100.0, "marker": 75.0})
        sizes[key] = round(row.get_value(), 2)
        if sizes == {"edge": 100.0, "marker": 75.0}:
            del self.settings["cubes"][cube]
        self.on_change()
