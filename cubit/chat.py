"""The conversation of one project."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Dict, Optional

from gi.repository import Adw, GLib, Gtk, Pango

from . import agent, detect
from .i18n import _, steps
from .projects import IMAGE_TYPES
from .session import Session
from .widgets import FileCard, Photo, PhotoGrid, Preview, RichText

IDEAS = (
    ("cubit-model-symbolic", "3D model of an object", "Make a 3D model of the object in the photos, with its real dimensions."),
    ("cubit-ruler-symbolic", "Measure something", "Measure the main dimensions of what is in the photos."),
    ("cubit-plan-symbolic", "Floor plan of a room", "Draw a floor plan of the room in the photos, with windows, doors and dimensions."),
)


def duration(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes} min {rest:02d} s" if minutes else f"{rest} s"


class UserMessage(Gtk.Box):
    def __init__(self, message: Dict, folder: Path):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.END, margin_start=24)
        photos = message.get("photos") or []
        if photos:
            grid = Gtk.Box(layout_manager=PhotoGrid(), halign=Gtk.Align.END)
            for relative in photos:
                photo = Photo(folder / relative, PhotoGrid.LEAST)
                detect.cubes_in(folder / relative, photo.set_cubes)
                grid.append(photo)
            self.append(grid)
        if message.get("text"):
            label = Gtk.Label(label=message["text"], wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, selectable=True,
                              focusable=False, css_classes=["bubble"], halign=Gtk.Align.END)
            self.append(label)


class Answer(Gtk.Box):
    """What Claude says and makes. Steps between two texts fold into one line."""

    def __init__(self, message: Dict, folder: Path, on_setup: Callable):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14, css_classes=["answer"], margin_end=24)
        self.message, self.folder, self.on_setup = message, folder, on_setup
        self.parts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.append(self.parts)
        self._shown: list = []
        self.status = Gtk.Box(spacing=10, css_classes=["activity"], visible=False)
        self.spinner = Gtk.Spinner()
        self.status.append(self.spinner)
        self.status_label = Gtk.Label(xalign=0)
        self.status.append(self.status_label)
        self.append(self.status)

    def _groups(self) -> list:
        groups: list = []
        for block in self.message["blocks"]:
            if block["t"] == "text":
                if block["text"].strip():
                    groups.append(["text", block["text"]])
            elif groups and groups[-1][0] == "steps":
                groups[-1][1].append(block["text"])
            else:
                groups.append(["steps", [block["text"]]])
        return groups

    def refresh(self) -> None:
        groups = self._groups()
        children = list(self.parts)
        for i, (kind, content) in enumerate(groups):
            if i < len(self._shown) and self._shown[i][0] == kind:
                if self._shown[i][1] != content:
                    children[i].set_text(content) if kind == "text" else self._fill(children[i], content)
            else:
                self.parts.append(RichText(content) if kind == "text" else self._fill(Gtk.Expander(css_classes=["steps"]), content))
        self._shown = [[k, list(c) if isinstance(c, list) else c] for k, c in groups]

    @staticmethod
    def _fill(expander: Gtk.Expander, lines: list) -> Gtk.Expander:
        expander.set_label(steps(len(lines)))
        box = expander.get_child()
        if not box:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, margin_top=6, margin_start=18)
            expander.set_child(box)
        for line in lines[len(list(box)):]:
            box.append(Gtk.Label(label=line, xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["step"], tooltip_text=line))
        return expander

    def working(self, activity: str, since: float) -> None:
        self.status.set_visible(True)
        self.spinner.start()
        self.status_label.set_label(f"{_(activity)}…  {duration(time.time() - since)}")

    def finish(self) -> None:
        self.refresh()
        self.spinner.stop()
        self.status.set_visible(False)
        pictures = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        cards = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=10, row_spacing=10, max_children_per_line=2,
                            min_children_per_line=1, homogeneous=True)
        for relative in self.message.get("files") or []:
            path = self.folder / relative
            if not path.exists():
                continue
            if path.suffix.lower() in IMAGE_TYPES:
                pictures.append(Preview(path))
            else:
                card = FileCard(path)
                card.set_size_request(290, -1)
                cards.append(card)
                card.get_parent().set_focusable(False)
        for box in (pictures, cards):
            if box.get_first_child():
                self.append(box)
        if self.message.get("stopped"):
            self.append(Gtk.Label(label=_("Stopped"), xalign=0, css_classes=["dim-label", "caption"]))
        elif self.message.get("error"):
            self.append(self._problem(self.message["error"]))
        elif self.message.get("seconds"):
            self.append(Gtk.Label(label=_("Done in {time}").format(time=duration(self.message["seconds"])), xalign=0,
                                  css_classes=["dim-label", "caption"]))

    def _problem(self, error: str) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["card"])
        inner = Gtk.Box(spacing=12, margin_top=12, margin_bottom=12, margin_start=14, margin_end=14)
        inner.append(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"], valign=Gtk.Align.START))
        known = agent.explain(error)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        text.append(Gtk.Label(label=_(known) if known else _("Claude could not finish"), xalign=0, wrap=True, css_classes=["heading"]))
        text.append(Gtk.Label(label=error[:600], xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True, focusable=False,
                              css_classes=["caption", "dim-label"]))
        inner.append(text)
        if "Setup" in known:
            button = Gtk.Button(label=_("Setup"), valign=Gtk.Align.CENTER)
            button.connect("clicked", lambda *_a: self.on_setup())
            inner.append(button)
        box.append(inner)
        return box


class ChatView(Gtk.Stack):
    def __init__(self, on_idea: Callable[[str], None], on_setup: Callable):
        super().__init__(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.on_setup = on_setup
        self.session: Optional[Session] = None
        self._handlers: list = []
        self._live: Optional[Answer] = None
        self._timer = 0
        self._pending = 0

        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=26, css_classes=["chat"])
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         child=Adw.Clamp(child=self.column, maximum_size=780, tightening_threshold=620))
        self._stick, self._value = True, 0.0
        adjustment = self.scroll.get_vadjustment()
        adjustment.connect("changed", self._grown)
        adjustment.connect("value-changed", self._scrolled)
        self.add_named(self._welcome(on_idea), "empty")
        self.add_named(self.scroll, "chat")

    def _welcome(self, on_idea) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, valign=Gtk.Align.CENTER, margin_start=18, margin_end=18,
                      margin_top=18, margin_bottom=18)
        box.append(Gtk.Image(icon_name="com.hawwwran.cubit", pixel_size=104))
        self.hero = Gtk.Label(css_classes=["hero"], wrap=True, justify=Gtk.Justification.CENTER)
        box.append(self.hero)
        box.append(Gtk.Label(label=_("Drop in photos that show a measuring cube and say what you need."), wrap=True,
                             justify=Gtk.Justification.CENTER, css_classes=["dim-label"], margin_bottom=14))
        ideas = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, min_children_per_line=1, column_spacing=10,
                            row_spacing=10, homogeneous=True)
        for icon, title, text in IDEAS:
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            inner.append(Gtk.Image(icon_name=icon, pixel_size=22, halign=Gtk.Align.START, css_classes=["accent"]))
            inner.append(Gtk.Label(label=_(title), xalign=0, css_classes=["heading"], wrap=True))
            button = Gtk.Button(child=inner, css_classes=["card", "idea"])
            button.connect("clicked", lambda _b, t=text: on_idea(_(t)))
            ideas.append(button)
            button.get_parent().set_focusable(False)
        box.append(ideas)
        tip = Gtk.Expander(label=_("How to take the photos"), margin_top=14, halign=Gtk.Align.CENTER, css_classes=["steps"])
        tip.set_child(Gtk.Label(label="\n".join("•  " + _(line) for line in (
            "Take 8 to 12 photos from different sides, with the same lens and no zoom.",
            "Every photo must show a cube, best with two or three of its faces.",
            "Do not move the cubes while you take photos.",
            "In a room, put three cubes on the floor in a triangle.",
            "Use the original files; messengers shrink photos.")), xalign=0, wrap=True, margin_top=8))
        box.append(tip)
        return Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=Adw.Clamp(child=box, maximum_size=680))

    def show_session(self, session: Optional[Session]) -> None:
        for handler in self._handlers:
            self.session.disconnect(handler)
        self._handlers = []
        self._stop_timer()
        self._live = None
        self.session = session
        for child in list(self.column):
            self.column.remove(child)
        if not session:
            return
        self.hero.set_label(session.project.name)
        for message in session.messages:
            self._add(message)
        self._stick = True
        self.set_visible_child_name("chat" if session.messages else "empty")
        self._handlers = [session.connect("message", self._added), session.connect("progress", self._progress), session.connect("state", self._state)]

    def _add(self, message: Dict) -> None:
        folder = self.session.project.path
        if message["role"] == "user":
            self.column.append(UserMessage(message, folder))
            return
        answer = Answer(message, folder, self.on_setup)
        self.column.append(answer)
        if message is self.session.answer:
            self._live = answer
            answer.refresh()
            self._tick()
            self._timer = GLib.timeout_add(1000, self._tick)
        else:
            answer.finish()

    def _added(self, _session, message) -> None:
        self._stick = True
        self.set_visible_child_name("chat")
        self._add(message)

    def _tick(self) -> bool:
        if self._live and self.session.running:
            self._live.working(self.session.activity, self.session.started)
        return True

    def _stop_timer(self) -> None:
        for source in ("_timer", "_pending"):
            if getattr(self, source):
                GLib.source_remove(getattr(self, source))
                setattr(self, source, 0)

    def _progress(self, _session) -> None:
        """Text comes in many small pieces; drawing ten times a second is enough."""
        if self._live and not self._pending:
            def draw():
                self._pending = 0
                if self._live:
                    self._live.refresh()
                    self._tick()
                return False
            self._pending = GLib.timeout_add(100, draw)

    def _state(self, session) -> None:
        if not session.running and self._live:
            self._stop_timer()
            self._live.finish()
            self._live = None

    def _grown(self, _adjustment) -> None:
        if self._stick:
            GLib.idle_add(self._to_end)  # not while GTK is still laying out

    def _to_end(self) -> bool:
        adjustment = self.scroll.get_vadjustment()
        if self._stick:
            adjustment.set_value(adjustment.get_upper() - adjustment.get_page_size())
        return False

    def _scrolled(self, adjustment) -> None:
        """Follows the end of the answer until the user scrolls up, and again once back down."""
        value = adjustment.get_value()
        if value >= adjustment.get_upper() - adjustment.get_page_size() - 40:
            self._stick = True
        elif value < self._value - 1:
            self._stick = False
        self._value = value
