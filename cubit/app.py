from __future__ import annotations

import logging
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import __version__  # noqa: E402
from .i18n import _  # noqa: E402
from .paths import APP_ID, shipped  # noqa: E402


class CubitApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        for name, action, keys in (("quit", self._quit, ["<Control>q"]), ("about", self._about, [])):
            entry = Gio.SimpleAction.new(name, None)
            entry.connect("activate", action)
            self.add_action(entry)
            self.set_accels_for_action(f"app.{name}", keys)

    def do_startup(self):
        Adw.Application.do_startup(self)
        display = Gdk.Display.get_default()
        provider = Gtk.CssProvider()
        provider.load_from_path(str(Path(__file__).with_name("style.css")))
        Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        # The accent as a text colour has to be light on dark; GTK 4 before 4.16 has no media queries.
        shade = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(display, shade, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        style = Adw.StyleManager.get_default()

        def follow(*_args):
            shade.load_from_data("@define-color accent_color #74d3c8;" if style.get_dark() else "", -1)
        style.connect("notify::dark", follow)
        follow()
        Gtk.IconTheme.get_for_display(display).add_search_path(str(shipped("icons")))
        Gtk.Window.set_default_icon_name(APP_ID)

    def do_activate(self):
        window = self.get_active_window()
        if not window:
            from .window import Window
            window = Window(self)
        window.present()

    def _quit(self, *_args):
        window = self.get_active_window()
        window.close() if window else self.quit()

    def _about(self, *_args):
        Adw.AboutDialog(application_name="Cubit", application_icon=APP_ID, version=__version__, developer_name="hawwwran",
                        license_type=Gtk.License.GPL_3_0, comments=_("Real dimensions, 3D models and plans from photos with a measuring cube."),
                        website="https://github.com/hawwwran/cubit", issue_url="https://github.com/hawwwran/cubit/issues").present(self.get_active_window())


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(name)s: %(message)s")
    GLib.set_application_name("Cubit")
    GLib.set_prgname(APP_ID)
    return CubitApp().run(sys.argv)
