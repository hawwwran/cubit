#!/usr/bin/env python3
"""Pictures of the app without a person at it: tools/shots.py OUTDIR SCENE...

Runs the real window under Xvfb against tests/fake-claude (or fake-codex with
SHOT_AGENT=codex) and a scratch data folder. SHOT_ZOOM is the size of the interface in percent.
Needs python3-gi, Xvfb, xdotool and ImageMagick's `import`."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
out, scenes = Path(sys.argv[1]).resolve(), sys.argv[2:]
if not os.environ.get("CUBIT_SHOTS"):
    home = tempfile.mkdtemp(prefix="cubit-shots-")
    env = {**os.environ, "CUBIT_SHOTS": "1", "XDG_DATA_HOME": f"{home}/data", "XDG_CONFIG_HOME": f"{home}/config", "GSK_RENDERER": "cairo",
           "LANGUAGE": os.environ.get("SHOT_LANG", "cs"), "GTK_A11Y": "none", "GTK_USE_PORTAL": "0", "GDK_DEBUG": "no-portals", "GDK_BACKEND": "x11", "PYTHONPATH": str(ROOT)}
    # The plain look, not the theme of the computer the pictures are taken on.
    env["GSETTINGS_BACKEND"] = "keyfile"
    os.makedirs(f"{home}/config/glib-2.0/settings")
    Path(f"{home}/config/glib-2.0/settings/keyfile").write_text("[org/gnome/desktop/interface]\ngtk-theme='Adwaita'\nicon-theme='Adwaita'\n")
    venv = os.environ.get("CUBIT_VENV")
    if venv:
        os.makedirs(f"{home}/data/cubit")
        os.symlink(venv, f"{home}/data/cubit/venv")
    size = os.environ.get("SHOT_SIZE", "1180x820")
    sys.exit(subprocess.call(["xvfb-run", "-a", "-s", f"-screen 0 {size}x24", "dbus-run-session", "--", sys.executable, __file__, *sys.argv[1:]], env=env))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from cubit import app as app_module, settings  # noqa: E402
from cubit.viewer import ModelPage  # noqa: E402

width, height = map(int, os.environ.get("SHOT_SIZE", "1180x820").split("x"))
settings.save({**settings.load(), "agent": os.environ.get("SHOT_AGENT", ""), "zoom": int(os.environ.get("SHOT_ZOOM", "100")),
               "claude_path": str(ROOT / "tests/fake-claude"), "codex_path": str(ROOT / "tests/fake-codex"), "width": width, "height": height})
app = app_module.CubitApp()
if os.environ.get("SHOT_DARK"):
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
photos = [Path(p) for p in os.environ.get("SHOT_PHOTOS", "").split(":") if p]


def spin(seconds):
    loop, end = GLib.MainContext.default(), time.time() + seconds
    while time.time() < end:
        if not loop.iteration(False):
            time.sleep(.005)


def shot(name):
    subprocess.run(["xdotool", "mousemove", "0", "0"], check=False)
    spin(.4)
    spin(.6)
    subprocess.run(["import", "-window", "root", str(out / f"{name}.png")], check=True)
    print(name)


def run(_app):
    window = app.get_active_window()
    spin(2.5)
    if "start" in scenes:
        shot("start")
    english = os.environ["LANGUAGE"].startswith("en")
    for name in (("Workshop shelf", "Living room") if english else ("Police v dílně", "Obývací pokoj")) if "chat" in scenes else ():
        window._create(name)
    if set(scenes) - {"start", "setup", "preferences"}:
        window.open(window._create("Kitchen table" if english else "Kuchyňský stůl"))
    if "empty" in scenes:
        shot("empty")
    if "drop" in scenes:
        window.drop.set_reveal_child(True)
        shot("drop")
        window.drop.set_reveal_child(False)
    if "compose" in scenes or "chat" in scenes:
        window.composer.add_files(photos)
        window.composer.set_words("Make me a 3D model of this table, please." if english else "Udělej mi 3D model toho stolu, prosím.")
        spin(float(os.environ.get("SHOT_WAIT", "9")))
        if "compose" in scenes:
            shot("compose")
        window.composer.submit()
        spin(3)
        shot("working")
        while window.current.running:
            spin(.3)
        spin(1.5)
        shot("chat")
        adjustment = window.chat.scroll.get_vadjustment()
        adjustment.set_value(max(0, adjustment.get_upper() - 2 * adjustment.get_page_size() + 40))
        shot("chat-up")
        adjustment.set_value(adjustment.get_value() + 340)
        shot("result")
    if "model" in scenes:  # needs a 3MF in FAKE_RESULTS and the scene compose or chat
        folder = window.current.project.path / "results"
        window.views.push(ModelPage(next(folder.glob("*.3mf"))))
        spin(3)
        shot("model")
        page = window.views.get_visible_page()
        page.view.tools.measure.set_active(True)
        page.view.tools.cutting.set_active(True)
        shot("model-cut")
        window.views.pop()
    if "question" in scenes:
        window.current.send("Now add a shelf under the top, please." if english else "Přidej tam prosím ještě polici pod desku.", [])
        while window.current.running:
            spin(.3)
        spin(1)
        shot("question")
    if "error" in scenes:
        window.current.send("FAIL", [])
        spin(1.5)
        shot("error")
    if "setup" in scenes:
        window.show_setup()
        shot("setup")
    if "preferences" in scenes:
        window.show_preferences()
        shot("preferences")
    window._closing = True
    app.quit()


app.connect_after("activate", lambda a: GLib.idle_add(run, a))
app.run([])
shutil.rmtree(Path(os.environ["XDG_DATA_HOME"]).parent, ignore_errors=True)
