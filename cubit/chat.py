"""The conversation of one project, as in a messenger: the user's bubbles on the right, the
agent's on the left, the days between them."""

from __future__ import annotations

import datetime
import time
from pathlib import Path
from typing import Callable, Dict, Optional

from gi.repository import Adw, GLib, Gtk, Pango

from . import agent, detect
from .i18n import _, steps
from .pins import PinnedPhoto, numbered
from .projects import IMAGE_TYPES, pins_of, sizes_of, split_answers, split_question
from .session import INTERRUPTED, Session
from .setnote import SetNote
from .takenlist import SizeList
from .viewer import VIEWED, ModelCard
from .widgets import FileCard, PhotoGrid, Preview, RichText, hug

IDEAS = (
    ("cubit-model-symbolic", "3D model of an object", "Make a 3D model of the object in the photos, with its real dimensions."),
    ("cubit-ruler-symbolic", "Measure something", "Measure the main dimensions of what is in the photos."),
    ("cubit-plan-symbolic", "Floor plan of a room", "Draw a floor plan of the room in the photos, with windows, doors and dimensions."),
)


def duration(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes} min {rest:02d} s" if minutes else f"{rest} s"


def day(stamp: float) -> str:
    date = datetime.date.fromtimestamp(stamp)
    days = (datetime.date.today() - date).days
    if days in (0, 1):
        return _("Yesterday") if days else _("Today")
    return f"{date.day}. {date.month}. {date.year}" if _("DATE") == "cs" else date.strftime("%-d %b %Y")


def clock(stamp: float) -> str:
    return time.strftime("%H:%M", time.localtime(stamp))


class UserMessage(Gtk.Box):
    def __init__(self, message: Dict, folder: Path, on_look: Callable[[Path], None]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=56)
        pins = pins_of(message)
        photos = [name for name in dict.fromkeys([*(message.get("photos") or []), *(pin.photo for pin in pins)]) if (folder / name).is_file()]  # not those deleted since
        self._photos = None
        if photos:
            grid = self._photos = Gtk.Box(layout_manager=PhotoGrid(), halign=Gtk.Align.END)
            for relative in photos:
                photo = PinnedPhoto(folder / relative, PhotoGrid.LEAST, numbered(pins, relative), on_open=on_look)
                detect.examine(folder / relative, photo.set_found)
                grid.append(photo)
            self.append(grid)
        if sizes := sizes_of(message):
            self.append(hug(SizeList(sizes), end=True))
        if message.get("text"):
            label = Gtk.Label(label=message["text"], wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, selectable=True,
                              focusable=False, css_classes=["bubble", "mine"])
            self.append(hug(label, end=True))
        self.append(Gtk.Label(label=clock(message.get("ts", 0)), xalign=1, css_classes=["stamp"]))

    def take_note(self, note: Gtk.Widget) -> bool:
        """Puts the note about the project's photos under its own; False when it has none."""
        if not self._photos:
            return False
        if note.get_parent():
            note.get_parent().remove(note)
        self.insert_child_after(note, self._photos)
        return True


class Answer(Gtk.Box):
    """What the agent says and makes: a bubble for each text, the steps between two of them in
    one line, the files, and a closing question in a bubble of its own."""

    def __init__(self, message: Dict, folder: Path, chat: ChatView):
        super().__init__(spacing=10, css_classes=["answer"], margin_end=40)
        self.message, self.folder, self.chat = message, folder, chat
        self.asked = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.again: Optional[Gtk.Widget] = None
        self.append(Gtk.Image(icon_name="com.hawwwran.cubit", css_classes=["icon-32"], valign=Gtk.Align.START))
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        self.append(self.body)
        self.parts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.body.append(self.parts)
        self._shown: list = []
        self.question = ""
        self.status = Gtk.Box(spacing=10, visible=False)
        dots = Gtk.Box(spacing=4, css_classes=["bubble", "theirs", "typing"])
        for _n in range(3):
            dots.append(Gtk.Box(css_classes=["dot"], valign=Gtk.Align.CENTER))
        self.status.append(dots)
        self.status_label = Gtk.Label(xalign=0, css_classes=["stamp"])
        self.status.append(self.status_label)
        self.body.append(self.status)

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
        if self.question:
            last = next(g for g in reversed(groups) if g[0] == "text")
            last[1] = split_question(self.message)[0]
            groups = [g for g in groups if g[1]]
        return groups

    @staticmethod
    def _bubble(text: str, *classes: str) -> Gtk.Widget:
        bubble = RichText(text)
        bubble.set_css_classes(["bubble", "theirs", *classes])
        return hug(bubble)

    def refresh(self) -> None:
        groups = self._groups()
        children = list(self.parts)
        for i, (kind, content) in enumerate(groups):
            if i < len(self._shown) and self._shown[i][0] == kind:
                if self._shown[i][1] != content:
                    children[i].get_first_child().set_text(content) if kind == "text" else self._fill(children[i], content)
            else:
                self.parts.append(self._bubble(content) if kind == "text" else self._fill(Gtk.Expander(css_classes=["steps"]), content))
        for child in children[len(groups):]:
            self.parts.remove(child)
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
        self.status_label.set_label(f"{_(activity)}…  {duration(time.time() - since)}")

    def finish(self) -> None:
        self.question = split_question(self.message)[1]
        self.refresh()
        self.status.set_visible(False)
        pictures = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        cards = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=10, row_spacing=10, max_children_per_line=2,
                            min_children_per_line=1, homogeneous=True)
        for relative in self.message.get("files") or []:
            path = self.folder / relative
            if not path.exists():
                continue
            if path.suffix.lower() in IMAGE_TYPES:
                pictures.append(Preview(path, self.chat.on_look))
            elif path.suffix.lower() in VIEWED:
                pictures.append(ModelCard(path, self.chat.on_model))
            else:
                card = FileCard(path)
                card.add_css_class("wide")
                cards.append(card)
                card.get_parent().set_focusable(False)
        for box in (pictures, cards):
            if box.get_first_child():
                self.body.append(box)
        if self.question:
            self.asked.append(self._bubble(self.question, "question"))
            self.body.append(self.asked)
        seconds = self.message.get("seconds") or 0
        stamp = [clock(self.message.get("ts", 0) + seconds)]
        if self.message.get("stopped"):
            stamp.append(_("Stopped"))
        elif self.message.get("error"):
            self.body.append(self._problem(self.message["error"]))
        elif seconds and not self.question:
            stamp.append(_("Done in {time}").format(time=duration(seconds)))
        self.body.append(Gtk.Label(label=" · ".join(stamp), xalign=0, css_classes=["stamp"]))

    def offer(self) -> None:
        """What can be clicked under the last answer: the answers to its question, or another try."""
        question, answers = split_answers(self.question)
        if answers:
            self._ask(question)
            for answer in answers:
                button = Gtk.Button(child=Gtk.Label(label=answer, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0),
                                    halign=Gtk.Align.START, css_classes=["choice"])
                button.connect("clicked", lambda _b, a=answer: self.chat.on_words(a))
                self.asked.append(button)
        if self.message.get("error") or self.message.get("stopped"):
            self.again = Gtk.Button(label=_("Try again"), halign=Gtk.Align.START, margin_top=2)
            self.again.connect("clicked", lambda *_a: self.chat.session.again())
            self.body.append(self.again)

    def withdraw(self) -> None:
        if self.question:
            self._ask(self.question)
        if self.again:
            self.body.remove(self.again)
            self.again = None

    def _ask(self, question: str) -> None:
        for child in list(self.asked):
            self.asked.remove(child)
        self.asked.append(self._bubble(question, "question"))

    def _problem(self, error: str) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["card"])
        inner = Gtk.Box(spacing=12, margin_top=12, margin_bottom=12, margin_start=14, margin_end=14)
        inner.append(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"], valign=Gtk.Align.START))
        known = agent.explain(error)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        text.append(Gtk.Label(label=_(known) if known else _("The work was not finished"), xalign=0, wrap=True, css_classes=["heading"]))
        detail = _(error) if error == INTERRUPTED else error[:600]
        text.append(Gtk.Label(label=detail, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True, focusable=False,
                              css_classes=["caption", "dim-label"]))
        inner.append(text)
        if "Setup" in known:
            button = Gtk.Button(label=_("Setup"), valign=Gtk.Align.CENTER)
            button.connect("clicked", lambda *_a: self.chat.on_setup())
            inner.append(button)
        box.append(inner)
        return box


class ChatView(Gtk.Stack):
    def __init__(self, on_words: Callable[[str], None], on_setup: Callable, on_look: Callable[[Path], None], on_model: Callable[[Path], None]):
        """`on_words` puts words the user picked in the chat into the message being written,
        `on_look` shows a photo or picture large, `on_model` a model over the photos."""
        super().__init__(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.on_words, self.on_setup, self.on_look, self.on_model = on_words, on_setup, on_look, on_model
        self.session: Optional[Session] = None
        self._handlers: list = []
        self._live: Optional[Answer] = None
        self._last: Optional[Answer] = None
        self._timer = 0
        self._pending = 0
        self._day = ""
        self.note = SetNote(halign=Gtk.Align.END)  # under the photos that were sent last, about all the project's photos

        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, css_classes=["chat"])
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         child=Adw.Clamp(child=self.column, maximum_size=780, tightening_threshold=620))
        self._stick, self._value = True, 0.0
        adjustment = self.scroll.get_vadjustment()
        adjustment.connect("changed", self._grown)
        adjustment.connect("value-changed", self._scrolled)
        self.add_named(self._welcome(), "empty")
        self.add_named(self.scroll, "chat")

    def _welcome(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, valign=Gtk.Align.CENTER, margin_start=18, margin_end=18,
                      margin_top=18, margin_bottom=18)
        box.append(Gtk.Image(icon_name="com.hawwwran.cubit", css_classes=["icon-104"]))
        self.hero = Gtk.Label(css_classes=["hero"], wrap=True, justify=Gtk.Justification.CENTER)
        box.append(self.hero)
        box.append(Gtk.Label(label=_("Drop in photos that show a measuring cube and say what you need."), wrap=True,
                             justify=Gtk.Justification.CENTER, css_classes=["dim-label"], margin_bottom=14))
        ideas = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, min_children_per_line=1, column_spacing=10,
                            row_spacing=10, homogeneous=True)
        for icon, title, text in IDEAS:
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            inner.append(Gtk.Image(icon_name=icon, halign=Gtk.Align.START, css_classes=["accent", "icon-22"]))
            inner.append(Gtk.Label(label=_(title), xalign=0, css_classes=["heading"], wrap=True))
            button = Gtk.Button(child=inner, css_classes=["card", "idea"])
            button.connect("clicked", lambda _b, t=text: self.on_words(_(t)))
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
        cubes = Gtk.LinkButton(uri=_("https://github.com/hawwwran/cubit/blob/main/cube/README.md"), label=_("No cube yet? Print one"), halign=Gtk.Align.CENTER)
        cubes.add_css_class("caption")
        box.append(cubes)
        return Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=Adw.Clamp(child=box, maximum_size=760))

    def show_session(self, session: Optional[Session]) -> None:
        for handler in self._handlers:
            self.session.disconnect(handler)
        self._handlers = []
        self._stop_timer()
        self._live = self._last = None
        self.session = session
        for child in list(self.column):
            self.column.remove(child)
        self._day = ""
        if not session:
            return
        self.hero.set_label(session.project.name)
        for message in session.messages:
            self._add(message)
        self._note()
        if self._last and not session.running:
            self._last.offer()
        self._stick = True
        self.set_visible_child_name("chat" if session.messages else "empty")
        self._handlers = [session.connect("message", self._added), session.connect("progress", self._progress), session.connect("state", self._state)]

    def _add(self, message: Dict) -> None:
        folder = self.session.project.path
        name = day(message.get("ts", 0))
        if name != self._day:
            self._day = name
            self.column.append(Gtk.Label(label=name, halign=Gtk.Align.CENTER, css_classes=["day"]))
        if message["role"] == "user":
            mine = UserMessage(message, folder, self.on_look)
            self.column.append(mine)
            mine.take_note(self.note)
            return
        answer = self._last = Answer(message, folder, self)
        self.column.append(answer)
        if message is self.session.answer:
            self._live = answer
            answer.refresh()
            self._tick()
            self._timer = GLib.timeout_add(1000, self._tick)
        else:
            answer.finish()

    def _note(self) -> None:
        project = self.session.project
        self.note.show([project.path / name for name in project.photos()])

    def _added(self, _session, message) -> None:
        self._stick = True
        if self._last:
            self._last.withdraw()
        self.set_visible_child_name("chat")
        self._add(message)
        if message["role"] == "user":
            self._note()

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
            self._live.offer()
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
