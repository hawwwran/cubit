"""The window: projects on the left, the conversation in the middle, and on the right what the open
project holds. Photos and models open over the first two; the list on the right stays."""

from __future__ import annotations

import shutil
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango

from . import agents, archive, detect, settings as settings_store, toolbox
from .chat import ChatView, day
from .composer import Composer
from .exporting import export
from .gallery import GalleryPage, Tool
from .i18n import _
from .importing import add_model, preview
from .listing import confirm
from .onphoto import PhotoMeasure
from .overlay import ModelTool
from .pins import PinTool
from .preferences import Preferences
from .projects import ADDED_TYPES, CONVERTED, IMAGE_TYPES, Pin, Project, Size, Store, measured_in, split_question
from .quality import BAD, FAIR, GOOD, advice
from .room import Rooms
from .session import Session
from .setup_dialog import SetupDialog, check
from .shelf import Shelf, Ways
from .toolbox import Status
from .viewer import ModelPage
from .widgets import choose_models, choose_photos, save_as
from .zero import Zero
from .zoom import sp, step_of

LEVELS = {GOOD: _("Good for measuring."), FAIR: _("They can be measured in, with limits. The note under the photos says more."),
          BAD: _("Not enough to measure in. The note under the photos says what is missing.")}


def when(stamp: float) -> str:
    name = day(stamp)
    return time.strftime("%H:%M", time.localtime(stamp)) if name == _("Today") else name


class ProjectRow(Gtk.ListBoxRow):
    """A project as a card: its name, what goes on in it, and how much of what it holds."""
    COUNTS = (("photos", "image-x-generic-symbolic", _("Photos: {count}")), ("models", "cubit-model-symbolic", _("Models: {count}")),
              ("measurements", "cubit-ruler-symbolic", _("Measurements: {count}")))

    def __init__(self, project: Project, menu: Gio.Menu):
        super().__init__(css_classes=["project"])
        self.project = project
        self.name = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, css_classes=["heading"])
        self.spinner = Gtk.Spinner(visible=False)
        self.more = Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu, css_classes=["flat", "circular"], valign=Gtk.Align.CENTER,
                                   tooltip_text=_("Project menu"), opacity=0)
        top = Gtk.Box(spacing=6)
        for widget in (self.name, self.spinner, self.more):
            top.append(widget)
        self.time = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption", "dim-label"])
        pills = Gtk.Box(spacing=6, margin_top=6)
        self.counts = {}
        for kind, icon, _words in self.COUNTS:
            pill = self.counts[kind] = Gtk.Box(spacing=4, css_classes=["count"], valign=Gtk.Align.CENTER)
            pill.append(Gtk.Image(icon_name=icon, css_classes=["icon-12"]))
            pill.append(Gtk.Label())
            pills.append(pill)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=6, margin_bottom=10, margin_start=12, margin_end=6)
        for widget in (top, self.time, pills):
            box.append(widget)
        hover = Gtk.EventControllerMotion()
        hover.connect("enter", lambda *_a: self.more.set_opacity(1))
        hover.connect("leave", lambda *_a: self.more.set_opacity(0))
        self.add_controller(hover)
        focus = Gtk.EventControllerFocus()
        focus.connect("enter", lambda *_a: self.more.set_opacity(1))
        focus.connect("leave", lambda *_a: self.more.set_opacity(0))
        self.more.add_controller(focus)
        self.set_child(box)
        actions = Gio.SimpleActionGroup()
        for name in ("rename", "folder", "export", "delete"):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, n=name: getattr(self.get_root(), f"project_{n}")(self.project))
            actions.add_action(action)
        self.insert_action_group("project", actions)
        right = Gtk.GestureClick(button=3)
        right.connect("pressed", lambda *_a: self.more.popup())
        self.add_controller(right)
        self.refresh()

    def refresh(self, running: bool = False) -> None:
        project = self.project
        self.name.set_label(project.name)
        waiting = project.waiting and not running
        self.time.set_label(_("Working…") if running else _("Waiting for your answer") if waiting else when(project.updated))
        self.time.set_css_classes(["caption", "waiting" if waiting else "dim-label"])
        self.spinner.set_visible(running)
        self.spinner.set_spinning(running)
        level = project.photos_level()
        counts = {"photos": len(project.photos()), "models": len(project.model_sets()), "measurements": len(project.measurements())}
        for kind, _icon, words in self.COUNTS:
            pill = self.counts[kind]
            pill.set_visible(counts[kind] > 0)
            pill.set_tooltip_text(words.format(count=counts[kind]))
            pill.get_last_child().set_label(str(counts[kind]))
        # What the photos are good for together: on their pill, and on the whole card when they are not enough.
        self.counts["photos"].set_css_classes(["count", level] if level else ["count"])
        if level:
            self.counts["photos"].set_tooltip_text(f"{self.COUNTS[0][2].format(count=counts['photos'])}. {LEVELS[level]}")
        (self.add_css_class if level == BAD else self.remove_css_class)("poor")


class Window(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, store: Optional[Store] = None):
        self.settings = settings_store.load()
        super().__init__(application=app, title="Cubit", default_width=self.settings["width"], default_height=self.settings["height"])
        self.store = store or Store()
        self.sessions: Dict[str, Session] = {}
        self.status: Optional[Status] = None
        self.current: Optional[Session] = None
        self._closing = False
        self._grading: set = set()  # the projects whose photos are being looked at for their cards

        self.toasts = Adw.ToastOverlay()
        self.split = Adw.OverlaySplitView(min_sidebar_width=230, max_sidebar_width=290, sidebar_width_fraction=.26)
        self.main = Adw.NavigationPage(title="Cubit", child=self.split)
        self.views = Adw.NavigationView()  # photos and models open over the projects and the conversation
        self.views.add(self.main)
        self.views.connect("notify::visible-page", self._landed)
        self.outer = Adw.OverlaySplitView(content=self.views, sidebar=self._shelf(), sidebar_position=Gtk.PackType.END, show_sidebar=False,
                                          min_sidebar_width=300, max_sidebar_width=300, enable_show_gesture=False, enable_hide_gesture=False)
        self.outer.connect("notify::show-sidebar", self._listed)
        self.toasts.set_child(self.outer)
        self.set_content(self.toasts)
        # The last one that fits counts. Where the list on the right has no room beside the rest, it comes over it when asked for.
        for width, narrow in (("1000sp", False), ("720sp", True)):
            less = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(f"max-width: {width}"))
            less.add_setter(self.outer, "collapsed", True)
            less.add_setter(self.outer, "show-sidebar", False)
            if narrow:
                less.add_setter(self.split, "collapsed", True)
            self.add_breakpoint(less)

        self.split.set_sidebar(self._sidebar())
        self.split.set_content(self._content())
        self.connect("close-request", self._close)
        self.zoom = app.zoom
        self.zoom.props.step = step_of(self.settings["zoom"])
        self.zoom.serve(self)
        self.zoom.connect("notify::step", self._zoomed)
        self._zoomed()
        for name, action, keys in (("new-project", self.new_project, "<Control>n"), ("import-project", self.import_project, ""), ("preferences", self.show_preferences, "<Control>comma"),
                                   ("setup", self.show_setup, ""), ("add-photos", lambda: self.current and self.composer.choose(), "<Control>o")):
            entry = Gio.SimpleAction.new(name, None)
            entry.connect("activate", lambda _a, _p, f=action: f())
            self.add_action(entry)
            if keys:
                app.set_accels_for_action(f"win.{name}", [keys])

        try:
            toolbox.sync(self.settings["cubes"])
        except OSError as error:
            self.toast(_("Could not prepare the tools: {error}").format(error=error))
        self._load()
        check(self.settings, self._checked)

    # --- layout
    def _sidebar(self) -> Gtk.Widget:
        view = Adw.ToolbarView()
        header = Adw.HeaderBar(show_title=False)
        brand = Gtk.Box(spacing=8, margin_start=4)
        brand.append(Gtk.Image(icon_name="com.hawwwran.cubit", css_classes=["icon-22"]))
        brand.append(Gtk.Label(label="Cubit", css_classes=["sidebar-title"]))
        header.pack_start(brand)
        menu = Gio.Menu()
        menu.append(_("Import project"), "win.import-project")
        menu.append(_("Preferences"), "win.preferences")
        menu.append(_("Setup"), "win.setup")
        menu.append(_("About Cubit"), "app.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text=_("Menu"), primary=True))
        view.add_top_bar(header)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        new = Gtk.Button(child=Adw.ButtonContent(icon_name="list-add-symbolic", label=_("New project"), halign=Gtk.Align.START),
                         margin_start=10, margin_end=10, margin_top=4, margin_bottom=8, action_name="win.new-project")
        box.append(new)
        self.list = Gtk.ListBox(css_classes=["cards"])
        self.list.connect("row-activated", lambda _l, row: self.open(row.project))
        box.append(Gtk.ScrolledWindow(child=self.list, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        box.add_css_class("projects")
        target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)  # a project from a file
        target.connect("drop", lambda _t, files, _x, _y: self._import([Path(f.get_path()) for f in files.get_files() if f.get_path()]) or True)
        box.add_controller(target)
        view.set_content(box)
        self.row_menu = Gio.Menu()
        self.row_menu.append(_("Rename"), "project.rename")
        self.row_menu.append(_("Open folder"), "project.folder")
        self.row_menu.append(_("Export"), "project.export")
        self.row_menu.append(_("Delete"), "project.delete")
        return view

    def _content(self) -> Gtk.Widget:
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        show = Gtk.ToggleButton(icon_name="sidebar-show-symbolic", tooltip_text=_("Projects"))
        self.split.bind_property("show-sidebar", show, "active", 1 | 2)
        header.pack_start(show)
        self.title = Adw.WindowTitle(title="Cubit")
        header.set_title_widget(self.title)
        self.listed = Gtk.ToggleButton(icon_name="sidebar-show-right-symbolic", tooltip_text=_("Photos, models and measurements"), visible=False)
        self.outer.bind_property("show-sidebar", self.listed, "active", GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
        header.pack_end(self.listed)
        self.folder = Gtk.Button(icon_name="folder-open-symbolic", tooltip_text=_("Open the project's folder"), visible=False)
        self.folder.connect("clicked", lambda *_a: self.project_folder(self.current.project))
        header.pack_end(self.folder)
        view.add_top_bar(header)
        self.banner = Adw.Banner(button_label=_("Setup"), action_name="win.setup")
        view.add_top_bar(self.banner)

        self.composer = Composer()
        self.chat = ChatView(self.composer.set_words, self.show_setup, self.look_at, self.look_at_model)
        self.composer.connect("send", self._send)
        self.composer.connect("stop", lambda *_a: self.current and self.current.stop())
        self.composer.connect("photos", lambda *_a: self._changed_contents())
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        column.append(self.chat)
        column.append(Adw.Clamp(child=self.composer, maximum_size=804, tightening_threshold=640, margin_start=12, margin_end=12, margin_bottom=14))

        start = Adw.StatusPage(icon_name="com.hawwwran.cubit", title=_("Measure the world from photos"),
                               description=_("Put a cube in the picture, take photos, and get real dimensions, 3D models and plans."))
        button = Gtk.Button(label=_("New project"), halign=Gtk.Align.CENTER, css_classes=["suggested-action", "pill"], action_name="win.new-project")
        start.set_child(button)

        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.pages.add_named(start, "start")
        self.pages.add_named(column, "project")
        overlay = Gtk.Overlay(child=self.pages)
        overlay.add_overlay(self._drop_area())
        target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        target.connect("enter", self._drag_in)
        target.connect("leave", lambda *_a: self.drop.set_reveal_child(False))
        target.connect("drop", self._dropped)
        overlay.add_controller(target)
        view.set_content(overlay)
        return view

    def _shelf(self) -> Gtk.Widget:
        self.shelf = Shelf(Ways(photo=self.look_at, delete_photo=self.delete_photo, add_photos=self.add_photos, model=self.view_model, over=self.look_at_model,
                                add_models=lambda: choose_models(self, lambda paths: self._add_models(paths, show=True)), measurement=self.look_at_measurement,
                                write=self._write_sizes, changed=self._changed_contents, gone=self._gone, told=self.toast))
        view = Adw.ToolbarView(content=self.shelf)
        view.add_top_bar(Adw.HeaderBar(title_widget=Adw.WindowTitle(title=_("In the project"))))
        return view

    def _listed(self, *_args) -> None:
        """Whether the list on the right is shown is kept, as the user left it where it has room beside the rest."""
        if self.current and not self.outer.get_collapsed():
            self.settings["shelf"] = self.outer.get_show_sidebar()

    def _drop_area(self) -> Gtk.Widget:
        area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["area"], hexpand=True, vexpand=True)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.CENTER, vexpand=True)
        inner.append(Gtk.Image(icon_name="image-x-generic-symbolic", css_classes=["accent", "icon-64"]))
        inner.append(Gtk.Label(label=_("Drop photos or models here"), css_classes=["title-2"]))
        area.append(inner)
        cover = Gtk.Box(css_classes=["drop"])
        cover.append(area)
        self.drop = Gtk.Revealer(child=cover, transition_type=Gtk.RevealerTransitionType.CROSSFADE, transition_duration=120, can_target=False)
        return self.drop

    # --- dropping
    def _drag_in(self, *_args):
        self.drop.set_reveal_child(True)
        return Gdk.DragAction.COPY

    def _dropped(self, _target, files, _x, _y) -> bool:
        self.drop.set_reveal_child(False)
        paths = [Path(f.get_path()) for f in files.get_files() if f.get_path()]
        if not paths:
            self.toast(_("These files cannot be read. Try the + button."))
            return False
        packed = [path for path in paths if path.name.lower().endswith(archive.SUFFIX)]
        if packed:
            self._import(packed)
            paths = [path for path in paths if path not in packed]
            if not paths:
                return True
        if not self.current:
            self.open(self._create(_("New project")))
        models = [path for path in paths if path.suffix.lower() in ADDED_TYPES]
        others = [path for path in paths if path not in models]
        if others:
            self.composer.add_files(others)
        if models:
            self._add_models(models, show=not others)
        return True

    def _add_models(self, models: List[Path], show: bool) -> None:
        """Over the photos, or only into the project when there are none yet."""
        project = self.current.project
        photos = project.photos()
        if photos and show:
            self.look_at(project.path / photos[0])
            self.views.get_visible_page().dropped(models)
            return
        for model in models:
            def added(_made, trouble, name=model.name):
                self.toast(f"{name}: {trouble}" if trouble else _("{name} is added").format(name=name))
                self._count(project)
            add_model(project, model, added)

    def add_photos(self) -> None:
        """Into the photos that are open, or else to the message that is being written."""
        page = self.views.get_visible_page()
        if isinstance(page, GalleryPage) and page.tools:
            choose_photos(self, page.dropped)
        elif self.current:
            self.composer.choose()

    # --- projects
    def _load(self) -> None:
        projects = self.store.list()
        for project in projects:
            self.list.append(ProjectRow(project, self.row_menu))
        last = next((p for p in projects if p.id == self.settings["last_project"]), projects[0] if projects else None)
        if last:
            self.open(last)
        self._grade_all(sorted(projects, key=lambda project: project is not last))

    def _row(self, project: Project) -> Optional[ProjectRow]:
        return next((row for row in self.list if row.project.id == project.id), None)

    def _count(self, project: Project) -> None:
        """Its photos, models or measurements may be others now."""
        row = self._row(project)
        if row:
            row.refresh(self.session(project).running)
        if self.current and self.current.project is project:
            self.shelf.refresh()
        self._grade(project)

    def _changed_contents(self) -> None:
        if self.current:
            self._count(self.current.project)

    def _grade(self, project: Project, then: Optional[Callable[[], None]] = None) -> bool:
        """Has its photos looked at, for its card to tell what they are good for together. That is kept with the project,
        so the cube is looked for in each photo only once. False when there is nothing to look at; else `then` follows."""
        photos = project.photos()
        if not photos or project.photos_level() or project.id in self._grading:
            return False
        self._grading.add(project.id)

        def known(found: list) -> None:
            self._grading.discard(project.id)
            said = advice(found)
            # Not from a part of them: one that could not be examined now may be later, after the setup.
            if said and all(one and one.quality for one in found) and project.path.is_dir() and project.photos() == photos:
                project.keep_photos_level(said.level)
                row = self._row(project)
                if row:
                    row.refresh(self.session(project).running)
            if then:
                then()
        detect.examine_all([project.path / name for name in photos], known)
        return True

    def _grade_all(self, projects: List[Project]) -> None:
        """One project after another, so that the photos someone is looking at do not wait behind all the others."""
        waiting = list(projects)

        def step() -> None:
            while waiting and not self._closing:
                if self._grade(waiting.pop(0), step):
                    return
        step()

    def _create(self, name: str) -> Project:
        project = self.store.create(name)
        self.list.prepend(ProjectRow(project, self.row_menu))
        return project

    def session(self, project: Project) -> Session:
        if project.id not in self.sessions:
            session = Session(project, self.settings, lambda: agents.program(self.settings, self.status))
            session.connect("state", self._state)
            self.sessions[project.id] = session
        return self.sessions[project.id]

    def open(self, project: Project) -> None:
        self._leave()
        self.views.pop_to_page(self.main)
        self.current = self.session(project)
        self.settings["last_project"] = project.id
        self.title.set_title(project.name)
        self.folder.set_visible(True)
        self.listed.set_visible(True)
        self.shelf.show(project)
        if not self.outer.get_collapsed():
            self.outer.set_show_sidebar(self.settings["shelf"])
        self.pages.set_visible_child_name("project")
        self.chat.show_session(self.current)
        self.composer.show_project(self.current.project, self.current.running)
        self.composer.set_asked(project.waiting)
        self.list.select_row(self._row(project))
        if self.split.get_collapsed():
            self.split.set_show_sidebar(False)
        self.composer.text.grab_focus()

    def _ask_name(self, title: str, name: str, button: str, done) -> None:
        dialog = Adw.AlertDialog(heading=title)
        entry = Gtk.Entry(text=name, placeholder_text=_("Kitchen table"), activates_default=True, max_length=80)
        dialog.set_extra_child(entry)
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("ok", button)
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("ok")
        dialog.set_close_response("cancel")
        dialog.set_response_enabled("ok", bool(name))
        entry.connect("changed", lambda e: dialog.set_response_enabled("ok", bool(e.get_text().strip())))
        dialog.connect("response", lambda _d, response: response == "ok" and entry.get_text().strip() and done(entry.get_text().strip()))
        dialog.present(self)
        entry.grab_focus()

    def new_project(self) -> None:
        self._ask_name(_("New project"), "", _("Create"), lambda name: self.open(self._create(name)))

    def project_rename(self, project: Project) -> None:
        def rename(name):
            project.name = name
            project.save()
            self._row(project).refresh(self.session(project).running)
            if self.current and self.current.project is project:
                self.title.set_title(name)
                self.chat.hero.set_label(name)
        self._ask_name(_("Rename project"), project.name, _("Rename"), rename)

    def project_folder(self, project: Project) -> None:
        Gtk.FileLauncher.new(Gio.File.new_for_path(str(project.path))).launch(self, None, None)

    def project_export(self, project: Project) -> None:
        def write(target: Path, done: Callable[[str], None]) -> None:
            def work():
                try:
                    archive.pack(project, target)
                    trouble = ""
                except (OSError, ValueError, RuntimeError) as error:  # the last two are what zipfile raises for a file it cannot hold
                    trouble = getattr(error, "strerror", None) or str(error)
                GLib.idle_add(lambda: done(trouble) and False)
            threading.Thread(target=work, daemon=True).start()
        save_as(self, archive.file_name(project), _("Export the project"), write)

    def import_project(self) -> None:
        kinds = Gtk.FileFilter(name=_("Cubit projects (zip)"))
        kinds.add_suffix("zip")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(kinds)

        def chosen(source, result):
            try:
                files = source.open_multiple_finish(result)
            except GLib.Error:
                return  # closed
            self._import([Path(f.get_path()) for f in files if f.get_path()])
        Gtk.FileDialog(title=_("Import project"), filters=filters).open_multiple(self, None, chosen)

    def _import(self, files: List[Path]) -> None:
        """Each file becomes a new project; the last one is opened."""
        def taken(projects: List[Optional[Project]]) -> None:
            for file, project in zip(files, projects):
                if project:
                    self.list.prepend(ProjectRow(project, self.row_menu))
                self.toast(_("“{name}” is imported").format(name=project.name) if project else _("{name} is not a Cubit project").format(name=file.name))
            came = [project for project in projects if project]
            if came:
                self.open(came[-1])

        def work():
            projects = []
            for file in files:
                try:
                    projects.append(archive.unpack(file, self.store))
                except archive.Unfit:
                    projects.append(None)
            GLib.idle_add(lambda: taken(projects) and False)
        if files:
            threading.Thread(target=work, daemon=True).start()

    def project_delete(self, project: Project) -> None:
        dialog = Adw.AlertDialog(heading=_("Delete “{name}”?").format(name=project.name),
                                 body=_("Its photos, conversation and results will be deleted for good."))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("delete", _("Delete"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("cancel")

        def answered(_dialog, response):
            if response != "delete":
                return
            session = self.sessions.pop(project.id, None)
            if session and session.running:
                session.stop()
            if self.current and self.current.project.id == project.id:
                self.composer.show_project(None, False)
                self.current = None
                self.chat.show_session(None)
                self.pages.set_visible_child_name("start")
                self.title.set_title("Cubit")
                self.folder.set_visible(False)
                self.listed.set_visible(False)
                self.shelf.show(None)
                self.outer.set_show_sidebar(False)
            self.list.remove(self._row(project))
            shutil.rmtree(project.path, ignore_errors=True)
        dialog.connect("response", answered)
        dialog.present(self)

    # --- over the conversation: photos, models
    def _leave(self) -> None:
        """What is open over the conversation is about to go: its tools write down what they have, and the list is the shelf's again."""
        page = self.views.get_visible_page()
        if isinstance(page, GalleryPage):
            page.shut()
            self.shelf.settle(page.tools)

    def _show(self, page: Adw.NavigationPage) -> None:
        """Over the conversation, in place of what may be there. Back leads to the conversation."""
        if self.views.get_visible_page() is self.main:
            self.views.push(page)
        else:
            self.views.replace([self.main, page])
        self._aside()

    def _aside(self) -> None:
        """Where the list on the right lies over the rest, it goes out of the way of what was chosen in it."""
        if self.outer.get_collapsed():
            self.outer.set_show_sidebar(False)

    def _landed(self, *_args) -> None:
        page = self.views.get_visible_page()
        self.shelf.viewing = page.path if isinstance(page, ModelPage) else None
        self.shelf.photos.mark(page.photo if isinstance(page, GalleryPage) else None)
        self._changed_contents()

    def _gallery(self, photos: List[Path], first: Path, model: Optional[Path] = None, measurement: Optional[int] = None) -> GalleryPage:
        """The project's photos with the tools over them, which answer for the list on the right until the page is gone."""
        page = GalleryPage(photos, first, self._photo_tools(model, measurement), export)
        count = len(photos)

        def went() -> None:
            nonlocal count
            self.shelf.photos.mark(page.photo)
            if len(page.photos) != count:  # one was added there
                count = len(page.photos)
                self._changed_contents()
        page.went.append(went)
        page.connect("hidden", lambda *_a: self._left(page))
        self.outer.bind_property("show-sidebar", page.listed, "active", GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
        return page

    def _left(self, page: GalleryPage) -> None:
        """Its tools have written down what they had."""
        self.shelf.settle(page.tools)
        self._changed_contents()

    def look_at(self, path: Path) -> None:
        """A photo among the others of the project, a picture among the other results."""
        page = self.views.get_visible_page()
        if isinstance(page, GalleryPage) and path in page.photos:  # also the second half of a double click
            page.go_to(path)
            self._aside()
            return
        project = self.current.project
        own = path.parent.name == "photos"
        among = [project.path / name for name in (project.photos() if own else project.pictures())]
        self._leave()
        self._show(self._gallery(among, path) if own and path in among else GalleryPage(among if path in among else [path], path))

    def look_at_model(self, model: Path) -> None:
        """A model over the photos of the project."""
        project, page = self.current.project, self.views.get_visible_page()
        over = next((tool for tool in page.tools if isinstance(tool, ModelTool)), None) if isinstance(page, GalleryPage) else None
        photos = [project.path / name for name in project.photos()]
        if over:
            over.over(model)
        elif not photos:
            self.toast(_("This project has no photos"))
        else:
            self._leave()
            self._show(self._gallery(photos, photos[0], model=model))

    def look_at_measurement(self, place: int) -> None:
        """One of those kept in the project, highlighted in the photos, with the tool that measures on."""
        project = self.current.project
        kept, photos = project.measurements(), [project.path / name for name in project.photos()]
        first = next((project.path / name for name in measured_in(kept[place]) if project.path / name in photos), None) if place < len(kept) else None
        if not first:
            self.toast(_("The photo it was measured in is gone"))
            return
        self._leave()
        self._show(self._gallery(photos, first, measurement=place))

    def view_model(self, model: Path) -> None:
        """A model in 3D: one of another kind than 3MF as soon as a 3MF is made of it. What is no 3D model shows its picture."""
        page = self.views.get_visible_page()
        if isinstance(page, ModelPage) and page.path == model:
            self._aside()
            return
        kind = model.suffix.lower()
        if kind != ".3mf" and kind not in CONVERTED:
            drawn = next((model.with_suffix(ext) for ext in sorted(IMAGE_TYPES) if model.with_suffix(ext).is_file()), None)
            if drawn:
                self.look_at(drawn)
            else:
                self.toast(_("Cubit cannot show this kind of file. Its menu saves a copy or opens it in another application."))
            return
        page = ModelPage(model, wait=kind != ".3mf")
        self._leave()
        self._show(page)
        if kind != ".3mf":
            preview(self.current.project, model, lambda shown, trouble: page.load(shown) if shown else page.fail(trouble))

    def delete_photo(self, photo: Path) -> None:
        project = self.current.project
        if self.current.running:
            self.toast(_("The agent is still working. Try it when it is done."))
            return
        relative = str(photo.relative_to(project.path))
        count = sum(relative in measured_in(one) for one in project.measurements())
        body = _("It will be deleted from this project for good.") + (" " + _("What was measured in it goes with it: {count}.").format(count=count) if count else "")
        confirm(self, _("Delete {name}?").format(name=photo.name), body, lambda: self._delete_photo(project, photo, relative))

    def _delete_photo(self, project: Project, photo: Path, relative: str) -> None:
        if not self.current or self.current.project is not project or self.current.running:
            return
        page = self.views.get_visible_page()
        shown = isinstance(page, GalleryPage) and photo in page.photos
        place, seen = (page.photos.index(photo), page.photo) if shown else (0, None)
        if shown:
            self._leave()  # before the photo goes, so that what was measured in it does not come back
        project.remove_photo(relative)
        self.composer.forget(relative)
        self.chat.show_session(self.current)
        if shown:
            rest = [project.path / name for name in project.photos()]
            if rest and page.tools:
                self.views.replace([self.main, self._gallery(rest, seen if seen in rest else rest[min(place, len(rest) - 1)])])
            else:
                self.views.pop_to_page(self.main)
        self._changed_contents()

    def _gone(self) -> None:
        """A model was deleted: the conversation showed it, and it may be the one that is open."""
        page = self.views.get_visible_page()
        if isinstance(page, ModelPage) and not page.path.is_file():
            self.views.pop_to_page(self.main)
        self.chat.show_session(self.current)
        self._changed_contents()

    def _photo_tools(self, model: Optional[Path] = None, measurement: Optional[int] = None) -> List[Tool]:
        project = self.current.project
        rooms = Rooms(project.path / ".scene.json")
        zero = Zero(project, rooms)
        over = ModelTool(project, zero, self._find_place, self.shelf.models, model)
        return [over, PhotoMeasure(project, rooms, zero, self._write_sizes, self.shelf.measurements, over, measurement), self._pin_tool(over.shown)]

    def _pin_tool(self, over: Callable[[], str]) -> PinTool:
        return PinTool(self.current.project.path, self.composer.pins, self.composer.set_pins, self._write, over)

    def _write(self) -> None:
        self.views.pop_to_page(self.main)
        self.composer.text.grab_focus()

    def _write_sizes(self, sizes: List[Size]) -> None:
        self.composer.set_sizes(sizes)
        self._write()

    def _find_place(self, model: Path, photo: str) -> None:
        if self.current.running:
            self.toast(_("The agent is still working. Try it when it is done."))
            return
        self.views.pop_to_page(self.main)
        if self.status and not self.status.ready:
            self.show_setup()
            return
        text = _("Find where the model {name} stands in the photo {photo} too, so that I can see it over it.") if photo else \
            _("Find where the model {name} stands in the photos, so that I can see it over them.")
        self._send(None, text.format(name=model.name, photo=photo), [])

    # --- talking
    def _send(self, _composer, text: str, photos: list, pins: Sequence[Pin] = (), sizes: Sequence[Size] = ()) -> None:
        if self.status and not self.status.ready:
            self.composer.set_words(text)
            for photo in photos:
                self.composer._show_photo(photo)
            self.composer.set_pins(list(pins))
            self.composer.set_sizes(list(sizes))
            self.show_setup()
            return
        self.current.send(text, photos, pins, sizes)

    def _state(self, session: Session) -> None:
        row = self._row(session.project)
        if row:
            row.refresh(session.running)
            if session.running and row.get_index() > 0:  # the newest work on top
                self.list.remove(row)
                self.list.prepend(row)
                self.list.select_row(self._row(self.current.project))
        if session is self.current:
            self.composer.set_running(session.running)
            self.composer.set_asked(session.project.waiting)
            if not session.running:
                self.shelf.refresh()  # there may be new models
            page = self.views.get_visible_page()
            for tool in page.tools if isinstance(page, GalleryPage) and not session.running else ():
                if isinstance(tool, ModelTool):
                    tool.offer()  # there may be a new one
        if not session.running and not self.is_active() and not self._closing:
            note = Gio.Notification.new(session.project.name)
            message = session.messages[-1]
            note.set_body(_("The work was not finished") if message.get("error") else split_question(message)[1] or _("The result is ready"))
            self.get_application().send_notification(session.project.id, note)

    # --- setup, preferences
    def _checked(self, status: Status) -> None:
        self.status = status
        self.banner.set_title(_("A few things are needed before Cubit can work"))
        self.banner.set_revealed(not status.ready)
        if status.checks.get("python"):
            detect.forget_unknown()

    def show_setup(self) -> None:
        SetupDialog(self.status, self.settings, self._checked).present(self)

    def show_preferences(self) -> None:
        dialog = Preferences(self.settings, agents.current(self.settings, self.status), self._changed, self.zoom)
        dialog.connect("closed", lambda *_a: check(self.settings, self._checked))
        dialog.present(self)

    def _zoomed(self, *_args) -> None:
        self.set_size_request(max(360, sp(360)), max(420, sp(420)))  # the least it is of use at grows with the text; libadwaita's dialogs need the 360
        if step_of(self.settings["zoom"]) != self.zoom.props.step:
            self.settings["zoom"] = self.zoom.percent
            settings_store.save(self.settings)

    def _changed(self) -> None:
        settings_store.save(self.settings)
        toolbox.sync(self.settings["cubes"])
        detect.forget_cameras()

    # --- window
    def toast(self, text: str, undo: Optional[Callable[[], None]] = None) -> None:
        """`undo` takes back what the line tells of, for as long as it is there."""
        toast = Adw.Toast(title=GLib.markup_escape_text(text), timeout=6 if undo else 4)
        if undo:
            toast.set_button_label(_("Undo"))
            toast.connect("button-clicked", lambda *_a: undo())
        self.toasts.add_toast(toast)

    def _close(self, *_args) -> bool:
        running = [s for s in self.sessions.values() if s.running]
        if running and not self._closing:
            dialog = Adw.AlertDialog(heading=_("The agent is still working"), body=_("If you close Cubit now, the work stops. What is finished stays in the project."))
            dialog.add_response("cancel", _("Keep working"))
            dialog.add_response("close", _("Stop and close"))
            dialog.set_response_appearance("close", Adw.ResponseAppearance.DESTRUCTIVE)
            dialog.set_close_response("cancel")

            def answered(_dialog, response):
                if response == "close":
                    self._closing = True
                    for session in running:
                        session.stop()
                    self._wait_and_close(20)
            dialog.connect("response", answered)
            dialog.present(self)
            return True
        if not self.is_maximized():
            self.settings["width"], self.settings["height"] = self.get_width(), self.get_height()
        settings_store.save(self.settings)
        return False

    def _wait_and_close(self, tries: int) -> None:
        """Lets the stopped runs write down what they had."""
        def look():
            nonlocal tries
            tries -= 1
            if tries and any(s.running for s in self.sessions.values()):
                return True
            self.close()
            return False
        GLib.timeout_add(300, look)
