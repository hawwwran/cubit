"""The size of the whole interface, in four steps of which the second is the usual one.

Text follows GTK's own text scale, and with it all that libadwaita counts in `sp`: the widths of the
side panels and of the columns, and the window widths at which the panels fold away. The app's
stylesheet has its pixel lengths multiplied. Away from the usual step, zoom.css brings the toolkit's
own controls along; at the usual step nothing of this is in force, so the app looks as the system
says."""

from __future__ import annotations

import math
import re
import time
from pathlib import Path
from typing import Any

from gi.repository import Gdk, GObject, Gtk

PERCENTS = (90, 100, 125, 150)
USUAL = PERCENTS.index(100)

_PX = re.compile(r"(?<![\w.#-])(-?)(\d*\.?\d+)px\b")
_DPI = 96 * 1024  # what gtk-xft-dpi holds where the text is of its usual size
_PAUSE = .2  # seconds between two steps of a wheel that turns smoothly, or fingers on a touchpad would fly through all four
_KEYS = ((1, ("plus", "equal", "KP_Add")), (-1, ("minus", "KP_Subtract")), (0, ("0", "KP_0")))  # with Ctrl: steps up, steps down, 0 for the usual size


def step_of(percent: Any) -> int:
    """The step nearest to what the settings hold, whatever that is."""
    if isinstance(percent, bool) or not isinstance(percent, (int, float)) or percent != percent:
        return USUAL
    return min(range(len(PERCENTS)), key=lambda step: abs(PERCENTS[step] - percent))


def scaled(sheet: str, factor: float) -> str:
    """A stylesheet with every pixel length multiplied, to whole pixels. A half goes down, so a thin line stays thin."""
    def grown(length: re.Match) -> str:
        was = float(length[2])
        return f"{length[1]}{max(1, math.ceil(was * factor - .5)) if was >= 1 else round(was * factor, 2):g}px"
    return sheet if factor == 1 else _PX.sub(grown, sheet)


def sp(length: float) -> int:
    """Pixels for a length that grows with the text, counted as libadwaita counts its own."""
    dpi = Gtk.Settings.get_default().props.gtk_xft_dpi
    return round(length * dpi / _DPI) if dpi > 0 else round(length)


class Zoom(GObject.Object):
    """`step` is a place in PERCENTS. Setting it shows at once, in every window of the display."""

    def __init__(self, display: Gdk.Display):
        super().__init__()
        self._step = USUAL
        self._settings = Gtk.Settings.get_for_display(display)
        folder = Path(__file__).parent
        self._sheets = [(Gtk.CssProvider(), (folder / name).read_text(encoding="utf-8"), always)
                        for name, always in (("zoom.css", False), ("style.css", True))]
        for place, (provider, _sheet, _always) in enumerate(self._sheets):  # the app's own rules win over those for the toolkit
            Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION - 1 + place)
        self._turned, self._stepped = 0., 0.
        self._own = False  # whether the text scale is ours now
        self._show()

    @GObject.Property(type=int)
    def step(self) -> int:
        return self._step

    @step.setter
    def step(self, step: int) -> None:
        step = max(0, min(len(PERCENTS) - 1, step))
        if step != self._step:
            self._step = step
            self._show()

    @property
    def percent(self) -> int:
        return PERCENTS[self._step]

    def _show(self) -> None:
        factor, settings = self.percent / 100, self._settings
        if self._own:  # back to what the system says first: its text scale counts too, and GTK reads it anew once ours is gone
            settings.reset_property("gtk-xft-dpi")
        self._own = factor != 1
        if self._own:
            dpi = settings.props.gtk_xft_dpi
            settings.props.gtk_xft_dpi = round((dpi if dpi > 0 else _DPI) * factor)
        for provider, sheet, always in self._sheets:
            provider.load_from_data(scaled(sheet, factor) if always or factor != 1 else "", -1)

    def serve(self, window: Gtk.Window) -> None:
        """Ctrl with the wheel, and Ctrl with plus, minus and zero, in this window."""
        # No limit: a dialog keeps what happens in it from the window (GTK 4.18 and later), and the size is set from one.
        everywhere = {"propagation_phase": Gtk.PropagationPhase.CAPTURE, "propagation_limit": Gtk.PropagationLimit.NONE}
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL, **everywhere)
        wheel.connect("scroll", self._wheel)
        window.add_controller(wheel)
        keys = Gtk.ShortcutController(**everywhere)
        for by, names in _KEYS:
            keys.add_shortcut(Gtk.Shortcut(trigger=Gtk.ShortcutTrigger.parse_string("|".join(f"<Control>{key}" for key in names)),
                                           action=Gtk.CallbackAction.new(lambda *_a, by=by: self._go(by) or True)))
        window.add_controller(keys)

    def _go(self, by: int) -> None:
        self.props.step = self._step + by if by else USUAL

    def _wheel(self, controller: Gtk.EventControllerScroll, _dx: float, dy: float) -> bool:
        if not controller.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
            return False
        now = time.monotonic()
        if abs(dy) >= 1 and controller.get_unit() == Gdk.ScrollUnit.WHEEL:  # a click of a wheel
            self._turned = dy
        elif now - self._stepped < _PAUSE:
            return True
        else:
            self._turned += dy if controller.get_unit() == Gdk.ScrollUnit.WHEEL else dy / 60
        if abs(self._turned) >= 1:
            self.props.step = self._step - (1 if self._turned > 0 else -1)
            self._turned, self._stepped = 0., now
        return True
