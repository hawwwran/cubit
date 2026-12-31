"""The four sizes of the interface: which one the settings mean, and what happens to a stylesheet."""

import re
import unittest
from pathlib import Path

try:
    import gi
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk", "4.0")
    from cubit import zoom
except (ImportError, ValueError) as missing:
    raise unittest.SkipTest(f"GTK is not here: {missing}")

SHEETS = Path(__file__).resolve().parent.parent / "cubit"


class Steps(unittest.TestCase):
    def test_the_usual_step_is_the_second_of_four(self):
        self.assertEqual(len(zoom.PERCENTS), 4)
        self.assertEqual((zoom.USUAL, zoom.PERCENTS[zoom.USUAL]), (1, 100))
        self.assertEqual(sorted(zoom.PERCENTS), list(zoom.PERCENTS))

    def test_the_settings_may_hold_anything(self):
        for percent, step in ((90, 0), (100, 1), (125, 2), (150, 3), (110, 1), (113, 2), (140, 3), (-5, 0), (1e9, 3), (99.6, 1)):
            self.assertEqual(zoom.step_of(percent), step, percent)
        for percent in (None, "125", True, [], float("nan")):
            self.assertEqual(zoom.step_of(percent), zoom.USUAL, percent)


class Sheets(unittest.TestCase):
    def test_at_the_usual_size_a_sheet_is_left_as_it_is(self):
        sheet = (SHEETS / "style.css").read_text(encoding="utf-8")
        self.assertIs(zoom.scaled(sheet, 1), sheet)

    def test_lengths_are_multiplied_to_whole_pixels(self):
        self.assertEqual(zoom.scaled("a { margin: 6px 22px 2px; min-width: 112px; }", 1.5), "a { margin: 9px 33px 3px; min-width: 168px; }")
        self.assertEqual(zoom.scaled("a { min-width: 112px; padding: 5px; }", .9), "a { min-width: 101px; padding: 4px; }")
        self.assertEqual(zoom.scaled("a { margin: -8px; top: -1px; }", 1.25), "a { margin: -10px; top: -1px; }")

    def test_a_thin_line_stays_thin_and_never_goes(self):
        for factor in (.9, 1.25, 1.5):
            self.assertEqual(zoom.scaled("a { border: 1px solid; }", factor), "a { border: 1px solid; }", factor)
        self.assertEqual(zoom.scaled("a { border-width: 2px; }", 1.5), "a { border-width: 3px; }")
        self.assertEqual(zoom.scaled("a { letter-spacing: .5px; }", 1.5), "a { letter-spacing: 0.75px; }")

    def test_what_is_no_length_stays(self):
        for rule in ("a { color: #1a2px; }", "a { opacity: .5; font-size: 1.2em; }", ".icon-12px { transition: 200ms; }", "a { flex: 2 }"):
            self.assertEqual(zoom.scaled(rule, 1.5), rule)

    def test_the_sizes_in_the_code_have_their_rule(self):
        """A class the code gives for a size must be in the stylesheet, or the widget has none at all."""
        sheet = (SHEETS / "style.css").read_text(encoding="utf-8")
        code = "\n".join(path.read_text(encoding="utf-8") for path in SHEETS.glob("*.py"))
        for name in sorted(set(re.findall(r'"(icon-\d+|size-\d+)"', code)) | {f"size-{size}" for size in re.findall(r"Photo\([^)]*?, (\d+)|LEAST = (\d+)", code) for size in size if size}):
            self.assertIn(f".{name}", sheet, name)

    def test_the_sheet_for_the_toolkit_holds_only_lengths_to_multiply(self):
        """Each rule there overrides libadwaita whatever its selector, so it may set nothing but sizes."""
        rules = re.sub(r"/\*.*?\*/", "", (SHEETS / "zoom.css").read_text(encoding="utf-8"), flags=re.S)
        for name, value in re.findall(r"([\w-]+)\s*:\s*([^;}]+)", rules):
            self.assertRegex(value.strip(), r"^(-?\d+px\s*)+$", name)


if __name__ == "__main__":
    unittest.main()
