"""A widget with an OpenGL scene of a model in it."""

from __future__ import annotations

import sys
from typing import Callable, Optional

from gi.repository import GLib, Gtk

from .mesh import Model
from .scene import Scene, Unavailable


class SceneView(Gtk.GLArea):
    def __init__(self, model: Model, on_failure: Callable[[], None], **more):
        super().__init__(hexpand=True, vexpand=True, **more)
        self.model, self.on_failure = model, on_failure
        self.scene: Optional[Scene] = None
        self.connect("realize", self._realized)
        self.connect("unrealize", self._unrealized)
        self.connect("render", self._render)

    def prepare(self) -> None:
        """The scene is new; gives it what it has to show besides the model."""

    def paint(self, width: int, height: int) -> None:
        self.scene.draw(width, height)

    def _failed(self, error: Unavailable) -> None:
        print(f"viewer: {error}", file=sys.stderr)
        self.scene = None
        GLib.idle_add(lambda: self.on_failure() and False)

    def _realized(self, *_args) -> None:
        self.make_current()
        try:
            if self.get_error():
                raise Unavailable(self.get_error().message)
            self.scene = Scene(self.model)
            self.prepare()
        except Unavailable as error:
            self._failed(error)

    def _unrealized(self, *_args) -> None:
        if self.scene:
            self.make_current()
            self.scene.free()
            self.scene = None

    def _render(self, *_args) -> bool:
        if self.scene:
            factor = self.get_scale_factor()
            try:
                self.paint(self.get_width() * factor, self.get_height() * factor)
            except Unavailable as error:
                self._failed(error)
        return True
