"""Saves a photo with what is seen over it in the gallery, in the photo's own size."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable, Optional, Sequence

from gi.repository import Gdk, GdkPixbuf, GLib, Graphene, Gsk, Gtk

from .gallery import GalleryPage, Tool
from .i18n import _
from .widgets import load_texture, save_as, toast

SCREEN = 1400.  # pixels: lines and labels look as in a photo this large on the screen


def export(page: GalleryPage) -> None:
    if page.coming:
        toast(page, _("Not everything is shown yet. Try it in a moment."))
        return
    path = page.photo

    def loaded(photo: Optional[Gdk.Texture]) -> None:
        if not page.get_native() or page.photo != path:
            return
        if not photo:
            toast(page, _("This picture cannot be shown"))
            return
        picture = drawn(photo, page.tools, page.get_native().get_renderer())
        save_as(page, f"{path.stem}-cubit.jpg", _("Save the photo"), lambda target, done: write(picture, target, done))
    load_texture(path, None, loaded)


def drawn(photo: Gdk.Texture, tools: Sequence[Tool], renderer: Gsk.Renderer) -> Gdk.Texture:
    width, height = photo.get_width(), photo.get_height()
    all_ = Graphene.Rect().init(0, 0, width, height)
    snapshot = Gtk.Snapshot()
    snapshot.append_texture(photo, all_)
    for tool in tools:
        tool.draw_on(snapshot, width, height, max(width, height) / SCREEN)
    return renderer.render_texture(snapshot.to_node(), all_)


def write(picture: Gdk.Texture, target: Path, done: Callable[[str], None]) -> None:
    """A JPEG, or a PNG when the name says so; done("" or what went wrong) on the main thread."""
    loader = Gdk.TextureDownloader.new(picture)
    loader.set_format(Gdk.MemoryFormat.R8G8B8)
    pixels, stride = loader.download_bytes()
    pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(pixels, GdkPixbuf.Colorspace.RGB, False, 8, picture.get_width(), picture.get_height(), stride)

    def work() -> None:
        said = ""
        try:
            if target.suffix.lower() == ".png":
                pixbuf.savev(str(target), "png", [], [])
            else:
                pixbuf.savev(str(target), "jpeg", ["quality"], ["92"])
        except GLib.Error as error:
            said = error.message
        GLib.idle_add(lambda: done(said) and False)
    threading.Thread(target=work, daemon=True).start()
