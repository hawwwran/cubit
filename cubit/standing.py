"""One model over the photos: what it looks like, and where it stands in each of them. That is where
the agent found it or, in a photo the agent knows nothing of, where the user puts it."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from gi.repository import Gdk, GLib, Graphene, Gtk

from . import mesh, picking
from .i18n import _
from .placing import Anchor, Body, Camera, Placement, Rect, Shot, Spot, Stand, View, beside, placement, placement_file, seen_the_same
from .projects import Project
from .scene import Hit
from .sceneview import SceneView
from .shapes import Shapes, Vector, dot
from .widgets import in_background
from .zero import Zero


class ModelLayer(SceneView):
    """The model as the camera of the photo saw it. Lies exactly over the photo's canvas."""

    def __init__(self, model: mesh.Model, on_failure: Callable[[], None], on_drawn: Callable[[], None]):
        """`on_drawn` is told once, when the model is first seen."""
        super().__init__(model, on_failure, can_target=False, visible=False)
        self.drawn, self._on_drawn = False, on_drawn
        self.view: Optional[View] = None
        self.outlined = self.lit = False
        self._contour_from = None

    def prepare(self) -> None:
        self._contour_from = None

    def see(self, view: Optional[View], outlined: bool) -> None:
        self.view, self.outlined = view, outlined
        self.set_visible(view is not None)
        self.queue_render()

    def light(self, lit: bool) -> None:
        """Its edges, lightly: it is the chosen one, or the pointer is over it."""
        if lit != self.lit:
            self.lit = lit
            self.queue_render()

    def draw_on(self, snapshot: Gtk.Snapshot, view: View, width: int, height: int, scale: float) -> None:
        """The same in another size, piece by piece: a whole photo would take hundreds of megabytes."""
        if not self.scene:
            return
        self.make_current()
        for y in range(0, height, PIECE):
            for x in range(0, width, PIECE):
                w, h = min(PIECE, width - x), min(PIECE, height - y)
                self.scene.camera = _InWidget(View(view.camera, (view.frame[0] - x, view.frame[1] - y, *view.frame[2:]), self.model.low, self.model.high), w, h)
                if self.outlined:
                    self._find_contour(view.camera.eye)
                pixels = self.scene.picture(w, h, (lambda: self.scene.outline(w, h, scale)) if self.outlined else None)
                piece = Gdk.MemoryTexture.new(w, h, Gdk.MemoryFormat.R8G8B8A8_PREMULTIPLIED, GLib.Bytes.new(pixels), w * 4)
                snapshot.append_texture(piece, Graphene.Rect().init(x, y, w, h))
        self.queue_render()

    def hit(self, view: View, x: float, y: float) -> Optional[Hit]:
        """What of the model is seen at that place of the widget."""
        if not self.scene:
            return None
        self.make_current()
        self.scene.camera = _InWidget(view, self.get_width(), self.get_height())
        return self.scene.hit(x, y, self.get_width(), self.get_height())

    def _find_contour(self, eye) -> None:
        if eye != self._contour_from:
            self.scene.contour(eye)
            self._contour_from = eye

    def paint(self, width: int, height: int) -> None:
        if not self.view:
            return
        if not self.drawn:
            self.drawn = True
            GLib.idle_add(lambda: self._on_drawn() and False)
        self.scene.camera = _InWidget(self.view, self.get_width(), self.get_height())
        if self.outlined or self.lit:
            self._find_contour(self.view.camera.eye)
        if self.outlined:
            self.scene.outline(width, height, self.get_scale_factor(), self.lit)
        else:
            self.scene.draw(width, height, self.get_scale_factor() if self.lit else 0)


class _InWidget:
    """The scene asks for a size in pixels of the screen; the view knows the photo's place in those of the widget."""

    def __init__(self, view: View, width: int, height: int):
        self.view, self.bend, self.size = view, view.bend, (width, height)
        self.pose = view.camera, view.frame

    def matrices(self, _width: int, _height: int):
        return self.view.matrices(*self.size)


OPACITY = .6
PIECE = 1024  # pixels


@dataclass(frozen=True)
class Kept:
    """What the user did with a model, to go back to."""
    anchors: Tuple
    old: Tuple
    opacity: float
    outlined: bool
    rough: Tuple = field(compare=False)


class Standing:
    def __init__(self, project: Project, zero: Zero, path: Path, on_change: Callable[[], None]):
        self.project, self.zero, self.path, self.on_change = project, zero, path, on_change
        self.visible, self.opacity, self.outlined = False, OPACITY, False
        self.layer: Optional[ModelLayer] = None
        self.body: Optional[Body] = None
        self.found: Optional[Placement] = None
        self.trouble, self._stamp, self._unsaved = "", None, 0
        self._shapes: Optional[Shapes] = None  # its corners and edges, once someone has pointed at it
        self._shapes_of: Optional[mesh.Model] = None
        kept = project.stands(path.name)
        self.anchors: Dict[str, Anchor] = {photo: anchor for photo, values in kept.items() if (anchor := Anchor.read(values))}  # "" for all the photos, a name for one that differs
        self._old: Dict[str, Stand] = {photo: stand for photo, values in kept.items() if (stand := Stand.read(values))}  # the same from before there were anchors
        self._rough: Dict[str, Path] = {}  # anchors that only one photo, this one, has told so far

    @property
    def own(self) -> bool:
        """The user's, not a result of the agent."""
        return self.path.parent.name == "models"

    @property
    def ready(self) -> bool:
        return self.layer is not None and not self.trouble

    @property
    def put(self) -> bool:
        """The user placed it in some photo."""
        return bool(self.anchors or self._old)

    # --- the model
    def load(self) -> None:
        """Once; and again when the file or the place found by the agent has changed."""
        stamp = [file.stat().st_mtime_ns if file.exists() else None for file in (self.path, placement_file(self.project.path, self.path))]
        if stamp == self._stamp:
            return
        self._stamp = stamp

        def read():
            model = mesh.load(self.path)
            return model, Body.of(model), placement(self.project.path, self.path)
        in_background(read, lambda result: self._loaded(result) if self._stamp is stamp else None)

    def _loaded(self, result) -> None:
        self._unload()
        self.trouble = "" if result else _("This model cannot be read")
        if result:
            model, self.body, self.found = result
            self.layer = ModelLayer(model, self._failed, self.on_change)
        self.on_change()

    def _failed(self) -> None:
        self.trouble = _("This computer cannot show 3D models")
        self.on_change()

    def _unload(self) -> None:
        if self.layer:
            self.layer.see(None, False)
            if self.layer.get_parent():
                self.layer.get_parent().remove_overlay(self.layer)
            self.layer.model = self.layer = None
        self._shapes = self._shapes_of = None

    def close(self) -> None:
        self.save()
        self._stamp = None
        self._unload()

    # --- where it stands
    def _name(self, photo: Path) -> str:
        return str(photo.relative_to(self.project.path)) if self.project.path in photo.parents else ""

    def known(self, photo: Path) -> bool:
        """The agent found its place there."""
        return bool(self.found) and self._name(photo) in self.found.cameras

    def anywhere(self, photo: Path) -> bool:
        return self.known(photo) or bool(self.anchors) or self._name(photo) in self._old

    def _anchor(self, photo: Path) -> Optional[Anchor]:
        return self.anchors.get(self._name(photo)) or self.anchors.get("")

    def stand(self, photo: Path) -> Optional[Stand]:
        """Where the user put it, as this photo has it."""
        shot, anchor = self.zero.shot(photo), self._anchor(photo)
        if not anchor or not shot or not shot.camera or not shot.cubes or self.known(photo):
            return None
        return anchor.within(shot, self.zero.level(photo))

    def begin(self, photo: Path) -> None:
        """Beside the cube, upright."""
        cube = self.zero.cube(photo)
        self.zero.choose(photo, cube)
        shot = self.zero.shot(photo)
        self.move(photo, beside(shot.cubes[cube], shot.camera, self.layer.model.low, self.layer.model.high))

    def move(self, photo: Path, stand: Stand) -> None:
        shot, name = self.zero.shot(photo), self._name(photo)
        # A photo that the common place does not reach gets one of its own.
        key = name if name in self.anchors or "" in self.anchors and not self.anchors[""].within(shot, 0.) else ""
        cube = self.zero.cube(photo)
        self.anchors[key] = Anchor.at(stand, cube, shot.cubes[cube])
        self._rough.pop(key, None)
        if shot is self.zero.alone(photo):
            self._rough[key] = photo
        self._keep()

    def only_in(self, photo: Path) -> bool:
        return self._name(photo) in self.anchors

    def keep_only_in(self, photo: Path, only: bool) -> None:
        name = self._name(photo)
        if only:
            self.anchors[name] = self._anchor(photo)
            if "" in self._rough:
                self._rough[name] = self._rough[""]
        elif "" in self.anchors:
            self.anchors.pop(name, None)
            self._rough.pop(name, None)
        else:
            self.anchors[""] = self.anchors.pop(name)
            if name in self._rough:
                self._rough[""] = self._rough.pop(name)
        self._keep()

    def state(self) -> Optional[Kept]:
        """None for a model as it was added."""
        kept = Kept(tuple(sorted(self.anchors.items())), tuple(sorted(self._old.items())), self.opacity, self.outlined, tuple(self._rough.items()))
        return None if kept == Kept((), (), OPACITY, False, ()) else kept

    def restore(self, kept: Optional[Kept]) -> None:
        kept = kept or Kept((), (), OPACITY, False, ())
        self.anchors, self._old, self._rough = dict(kept.anchors), dict(kept.old), dict(kept.rough)
        self.opacity, self.outlined = kept.opacity, kept.outlined
        if self.zero.together:
            self.joined()
        self._keep()

    def unsettled(self, photo: Path) -> bool:
        """The photo has what it had before there were anchors."""
        shot = self.zero.alone(photo)
        return self._name(photo) in self._old and bool(shot and shot.camera)

    def settle(self, photo: Path) -> None:
        """Makes an anchor of that. The first such photo tells for all."""
        name = self._name(photo)
        shot, stand = self.zero.alone(photo), self._old.pop(name)
        cube = self.zero.cube(photo)
        if cube in shot.cubes:
            key = name if "" in self.anchors else ""
            self.anchors[key], self._rough[key] = Anchor.at(stand, cube, shot.cubes[cube]), photo

    def joined(self) -> None:
        """The cameras are known better now. Where the user put the model it must still look the same."""
        for key, photo in self._rough.items():
            anchor, old, new = self.anchors[key], self.zero.alone(photo), self.zero.shot(photo)
            if not old or not old.camera or new is old:
                continue
            before = anchor.within(old, 0.)
            cube = new.cubes.get(anchor.cube)
            if before and cube and cube.down == anchor.down:
                level = old.cubes[anchor.cube].base[2]
                same = seen_the_same(before._replace(lift=anchor.stand.lift), old.camera, level, new.camera, cube.base[2])
                if same:
                    self.anchors[key] = Anchor.at(same, anchor.cube, cube)
                    self._keep()
        self._rough = {}

    def _keep(self) -> None:
        if self._unsaved:
            GLib.source_remove(self._unsaved)
        self._unsaved = GLib.timeout_add(500, self.save)

    def save(self) -> bool:
        if self._unsaved:
            GLib.source_remove(self._unsaved)
            self._unsaved = 0
            self.project.keep_stands(self.path.name, {**{photo: list(stand[:4]) for photo, stand in self._old.items()},
                                                       **{photo: anchor.write() for photo, anchor in self.anchors.items()}})
        return False

    def forget(self) -> None:
        """The model is to be deleted, so there is nothing to save."""
        if self._unsaved:
            GLib.source_remove(self._unsaved)
            self._unsaved = 0
        self.close()

    # --- in a photo
    def coming(self, photo: Path) -> bool:
        """It is to be seen there in a moment: it is being read, or its place worked out, or drawn for the first time."""
        if self.trouble or not self.visible:
            return False
        return not self.layer or not (self.known(photo) or self.zero.known(photo)) or self.layer.get_visible() and not self.layer.drawn

    def _camera(self, photo: Path) -> Optional[Camera]:
        """That of the photo, for points of the model."""
        if not self.ready:
            return None
        if self.known(photo):
            return self.found.cameras[self._name(photo)].of(self.found.place)
        stand, shot = self.stand(photo), self.zero.shot(photo)
        return shot.camera.of(stand._replace(lift=stand.lift + self.zero.level(photo)).place(self.body)) if stand else None

    def view(self, photo: Path, frame: Optional[Rect]) -> Optional[View]:
        camera = self._camera(photo) if frame else None
        return View(camera, frame, self.layer.model.low, self.layer.model.high) if camera else None

    def touch(self, photo: Path, frame: Optional[Rect], x: float, y: float) -> Optional[Vector]:
        """The point of the model meant at that place of the widget: a corner or an edge close by, or else
        the place on the face. None where the model is not seen."""
        view = self.view(photo, frame) if self.visible else None
        hit = self.layer.hit(view, x, y) if view else None
        if not hit:
            return None
        model = self.layer.model
        if self._shapes_of is not model:
            self._shapes_of = model

            def found(shapes: Optional[Shapes]) -> None:
                if self._shapes_of is model:
                    self._shapes = shapes
            in_background(lambda: Shapes(model), found)
        return picking.place(self._shapes, model, view.look(), hit)

    def seen(self, photo: Path, point: Vector) -> Optional[Tuple[Spot, float]]:
        """Where in the photo, 0 to 1 across it, a point of the model is, and how far from the camera."""
        camera = self._camera(photo)
        if not camera or dot(camera.turn[2], point) + camera.shift[2] < 1:
            return None
        x, y = camera.spot(point)
        return (x / camera.size[0], y / camera.size[1]), math.dist(camera.eye, point)

    def box(self) -> List:
        """The edges of the box around it, for `view`."""
        corners = Body.box(self.body.low, self.body.high).feet
        return [(a, b) for i, a in enumerate(corners) for b in corners[i + 1:] if sum(p != q for p, q in zip(a, b)) == 1]
