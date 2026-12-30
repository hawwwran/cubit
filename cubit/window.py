"""The window: projects on the left, the conversation on the right."""

from __future__ import annotations

import shutil
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from . import agents, archive, detect, settings as settings_store, toolbox
from .chat import ChatView, day
from .composer import Composer
from .exporting import export
from .gallery import GalleryPage, Tool
from .i18n import _
from .importing import add_model
from .onphoto import PhotoMeasure
from .overlay import ModelTool
from .pins import PinTool
from .preferences import Preferences
from .projects import ADDED_TYPES, Pin, Project, Size, Store, split_question
from .room import Rooms
from .session import Session
from .setup_dialog import SetupDialog, check
from .toolbox import Status
from .widgets import save_as
from .zero import Zero


def when(stamp: float) -> str:
    name = day(stamp)
    return time.strftime("%H:%M", time.localtime(stamp)) if name == _("Today") else name


class ProjectRow(Gtk.ListBoxRow):
    def __init__(self, project: Project, menu: Gio.Menu):
        super().__init__()
        self.project = project
        box = Gtk.Box(spacing=8, margin_top=8, margin_bottom=8, margin_start=6, margin_end=2)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, hexpand=True)
        self.name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.time = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption", "dim-label"])
        below = Gtk.Box(spacing=5)
        below.append(self.time)
        self.counts = {}
        for kind, icon in (("photos", "image-x-generic-symbolic"), ("models", "cubit-model-symbolic")):
            pill = self.counts[kind] = Gtk.Box(spacing=3, css_classes=["count"], valign=Gtk.Align.CENTER)
            pill.append(Gtk.Image(icon_name=icon, pixel_size=11))
            pill.append(Gtk.Label())
            below.append(pill)
        text.append(self.name)
        text.append(below)
        box.append(text)
        self.spinner = Gtk.Spinner(visible=False)
        box.append(self.spinner)
        self.more = Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu, css_classes=["flat", "circular"], valign=Gtk.Align.CENTER,
                                   tooltip_text=_("Project menu"), opacity=0)
        hover = Gtk.EventControllerMotion()
        hover.connect("enter", lambda *_a: self.more.set_opacity(1))
        hover.connect("leave", lambda *_a: self.more.set_opacity(0))
        self.add_controller(hover)
        focus = Gtk.EventControllerFocus()
        focus.connect("enter", lambda *_a: self.more.set_opacity(1))
        focus.connect("leave", lambda *_a: self.more.set_opacity(0))
        self.more.add_controller(focus)
        box.append(self.more)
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
        self.name.set_label(self.project.name)
        waiting = self.project.waiting and not running
        self.time.set_label(_("Working…") if running else _("Waiting for your answer") if waiting else when(self.project.updated))
        self.time.set_css_classes(["caption", "waiting" if waiting else "dim-label"])
        self.spinner.set_visible(running)
        self.spinner.set_spinning(running)
        for kind, words, count in (("photos", _("Photos: {count}"), len(self.project.photos())), ("models", _("Models: {count}"), len(self.project.models()))):
            pill = self.counts[kind]
            pill.set_visible(count > 0)
            pill.set_tooltip_text(words.format(count=count))
            pill.get_last_child().set_label(str(count))


class Window(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, store: Optional[Store] = None):
        self.settings = settings_store.load()
        super().__init__(application=app, title="Cubit", default_width=self.settings["width"], default_height=self.settings["height"],
                         width_request=360, height_request=420)
        self.store = store or Store()
        self.sessions: Dict[str, Session] = {}
        self.status: Optional[Status] = None
        self.current: Optional[Session] = None
        self._closing = False

        self.toasts = Adw.ToastOverlay()
        self.split = Adw.OverlaySplitView(min_sidebar_width=230, max_sidebar_width=290, sidebar_width_fraction=.26)
        self.main = Adw.NavigationPage(title="Cubit", child=self.split)
        self.views = Adw.NavigationView()  # a model opens over everything else
        self.views.add(self.main)
        self.views.connect("popped", lambda *_a: self.current and self._count(self.current.project))  # models may have come or gone
        self.toasts.set_child(self.views)
        self.set_content(self.toasts)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 720sp"))
        narrow.add_setter(self.split, "collapsed", True)
        self.add_breakpoint(narrow)

        self.split.set_sidebar(self._sidebar())
        self.split.set_content(self._content())
        self.connect("close-request", self._close)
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
        brand.append(Gtk.Image(icon_name="com.hawwwran.cubit", pixel_size=22))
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
        self.list = Gtk.ListBox(css_classes=["navigation-sidebar"])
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
        self.composer.connect("photos", lambda *_a: self.current and self._count(self.current.project))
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

    def _drop_area(self) -> Gtk.Widget:
        area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["area"], hexpand=True, vexpand=True)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.CENTER, vexpand=True)
        inner.append(Gtk.Image(icon_name="image-x-generic-symbolic", pixel_size=64, css_classes=["accent"]))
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

    # --- projects
    def _load(self) -> None:
        projects = self.store.list()
        for project in projects:
            self.list.append(ProjectRow(project, self.row_menu))
        last = next((p for p in projects if p.id == self.settings["last_project"]), projects[0] if projects else None)
        if last:
            self.open(last)

    def _row(self, project: Project) -> Optional[ProjectRow]:
        return next((row for row in self.list if row.project.id == project.id), None)

    def _count(self, project: Project) -> None:
        """Its photos or models may be others now."""
        row = self._row(project)
        if row:
            row.refresh(self.session(project).running)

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
        self.views.pop_to_page(self.main)
        self.current = self.session(project)
        self.settings["last_project"] = project.id
        self.title.set_title(project.name)
        self.folder.set_visible(True)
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
            self.list.remove(self._row(project))
            shutil.rmtree(project.path, ignore_errors=True)
        dialog.connect("response", answered)
        dialog.present(self)

    def look_at(self, path: Path) -> None:
        """A photo among the others of the project, a picture among the other results."""
        if self.views.get_visible_page() is self.main:  # not the second half of a double click
            project = self.current.project
            among = [project.path / name for name in (project.photos() if path.parent.name == "photos" else project.pictures())]
            self.views.push(GalleryPage(among if path in among else [path], path, *((self._photo_tools(), export) if path.parent.name == "photos" else ())))

    def look_at_model(self, model: Path) -> None:
        """A model over the photos of the project."""
        project = self.current.project
        photos = [project.path / name for name in project.photos()]
        if not photos:
            self.toast(_("This project has no photos"))
        elif self.views.get_visible_page() is self.main:
            self.views.push(GalleryPage(photos, photos[0], self._photo_tools(model), export))

    def _photo_tools(self, model: Optional[Path] = None) -> List[Tool]:
        project = self.current.project
        rooms = Rooms(project.path / ".scene.json")
        over = ModelTool(project, Zero(project, rooms), self._find_place, model)
        return [over, PhotoMeasure(project, rooms, self._write_sizes, over), self._pin_tool(over.shown)]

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
        dialog = Preferences(self.settings, agents.current(self.settings, self.status), self._changed)
        dialog.connect("closed", lambda *_a: check(self.settings, self._checked))
        dialog.present(self)

    def _changed(self) -> None:
        settings_store.save(self.settings)
        toolbox.sync(self.settings["cubes"])
        detect.forget_cameras()

    # --- window
    def toast(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text), timeout=4))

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
