"""What the lists on the right of the window share: a section whose heading folds it and holds what can
be done with all of its rows, and the menu behind the ⋯ of one row."""

from __future__ import annotations

from typing import Callable, List, Optional, Sequence, Tuple, Union

from gi.repository import Adw, Gio, GLib, Gtk

from .i18n import _

# What a menu offers: (the words, what it does), or (the words, the same again) for a choice
# inside it, or None where the next group begins.
Entry = Optional[Tuple[str, Union[Callable[[], None], Sequence[Tuple[str, Callable[[], None]]]]]]


class Section(Gtk.Box):
    def __init__(self, title: str, empty: str):
        """`empty` is said while there is nothing in it."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["listing"])
        self._empty = empty
        head = Gtk.Box(spacing=2)
        self.arrow = Gtk.Image(icon_name="pan-down-symbolic")
        self.count = Gtk.Label(css_classes=["count"], valign=Gtk.Align.CENTER, visible=False)
        name = Gtk.Box(spacing=6)
        for widget in (self.arrow, Gtk.Label(label=title, xalign=0, css_classes=["heading"]), self.count):
            name.append(widget)
        self.fold = Gtk.ToggleButton(child=name, active=True, css_classes=["flat", "fold"], focus_on_click=False, tooltip_text=_("Hide or show this part"))
        self.fold.connect("toggled", self._folded)
        head.append(self.fold)
        head.append(Gtk.Box(hexpand=True))
        self.actions = Gtk.Box()
        head.append(self.actions)
        self.append(head)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.note = Gtk.Label(xalign=0, wrap=True, css_classes=["caption", "dim-label"], margin_start=4)
        self.unfolded = Gtk.Revealer(child=self.body, reveal_child=True, transition_duration=120)
        self.append(self.unfolded)

    def action(self, icon: str, tip: str, do: Callable[[], None]) -> Gtk.Button:
        """A button in the heading, for the whole section."""
        button = Gtk.Button(icon_name=icon, tooltip_text=tip, css_classes=["flat"], focus_on_click=False)
        button.connect("clicked", lambda *_a: do())
        self.actions.append(button)
        return button

    def fill(self, rows: Gtk.Widget) -> None:
        """Puts the rows in, and under them the line that says something about them."""
        self.body.append(rows)
        self.body.append(self.note)  # below, so that the rows stay under the pointer when it comes and goes

    def tell(self, count: int, note: str = "") -> None:
        self.count.set_label(str(count))
        self.count.set_visible(count > 0)
        said = note or ("" if count else self._empty)
        self.note.set_label(said)
        self.note.set_visible(bool(said))

    def _folded(self, *_args) -> None:
        self.unfolded.set_reveal_child(self.fold.get_active())
        self.arrow.set_from_icon_name("pan-down-symbolic" if self.fold.get_active() else "pan-end-symbolic")

    def bring(self, row: Gtk.Widget) -> None:
        """Scrolls a row that was added into sight, once it has its place."""
        def look() -> bool:
            scroll = self.get_ancestor(Gtk.ScrolledWindow)
            inside = scroll and scroll.get_child()
            found, bounds = row.compute_bounds(inside) if inside and row.get_parent() else (False, None)
            if found:
                lines = scroll.get_vadjustment()
                top, bottom = bounds.get_y(), bounds.get_y() + bounds.get_height()
                if bottom > lines.get_value() + lines.get_page_size():
                    lines.set_value(bottom - lines.get_page_size() + 8)
                elif top < lines.get_value():
                    lines.set_value(top - 8)
            return False
        GLib.idle_add(look)


def more(tip: str, entries: Callable[[], List[Entry]]) -> Gtk.MenuButton:
    """The ⋯ of a row. What it offers is asked for as it opens, since that depends on what the row is like then."""
    button = Gtk.MenuButton(icon_name="view-more-symbolic", css_classes=["flat", "circular"], valign=Gtk.Align.CENTER, tooltip_text=tip, focus_on_click=False)
    actions = Gio.SimpleActionGroup()
    button.insert_action_group("row", actions)

    def offered(*_args) -> None:
        for name in actions.list_actions():
            actions.remove_action(name)

        def item(menu: Gio.Menu, words: str, do: Callable[[], None]) -> None:
            action = Gio.SimpleAction.new(f"a{len(actions.list_actions())}", None)
            action.connect("activate", lambda *_a: do())
            actions.add_action(action)
            menu.append(words, f"row.{action.get_name()}")
        whole, group = Gio.Menu(), Gio.Menu()
        whole.append_section(None, group)
        for entry in entries():
            if entry is None:
                group = Gio.Menu()
                whole.append_section(None, group)
            elif callable(entry[1]):
                item(group, *entry)
            else:
                inside = Gio.Menu()
                for words, do in entry[1]:
                    item(inside, words, do)
                group.append_submenu(entry[0], inside)
        button.set_menu_model(whole)
    button.set_create_popup_func(offered)
    return button


def confirm(over: Gtk.Widget, heading: str, body: str, done: Callable[[], None]) -> None:
    """Asks before something is deleted for good."""
    dialog = Adw.AlertDialog(heading=heading, body=body)
    dialog.add_response("cancel", _("Cancel"))
    dialog.add_response("delete", _("Delete"))
    dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.set_close_response("cancel")
    dialog.connect("response", lambda _d, response: response == "delete" and done())
    dialog.present(over.get_root())
