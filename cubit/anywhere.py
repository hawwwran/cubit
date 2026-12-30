"""Measuring between any two places that at least two photos show. A place in one photo is only a
direction; where it is seen in another photo tells how far away it is. The app looks for it there
itself, shows what it found, and asks when it is not sure."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

from gi.repository import Gtk

from .gallery import SOON, WHOLE, Canvas, Hand
from .i18n import number
from .marks import Mark, Marks
from .placing import Spot
from .room import Room, Seen
from .shapes import Curve, Point
from .widgets import load_texture

FOUND = 2.  # pixels, how exactly the app finds a place
AWAY = .008  # of the width of a photo: a place this far from its line is another place
ROUGH = .03  # of a size
CLOSE = .16  # of a photo, shown around a place that was found


@dataclass
class End:
    first: Path
    seen: Dict[Path, Seen]
    lines: Dict[Path, List[Spot]] = field(default_factory=dict)  # where it has to be in the other photos, the best one to look at first
    hints: Dict[Path, Spot] = field(default_factory=dict)  # where it seems to be
    skipped: Set[Path] = field(default_factory=set)
    spots: Dict[Path, Spot] = field(default_factory=dict)  # once it is known where it is
    searched: bool = False


@dataclass
class Taken:
    ends: Tuple[End, End]
    text: str = ""
    rough: bool = False  # it could be known much better


class Beside(Gtk.Overlay, Hand):
    """The other photo."""
    busy = True

    def __init__(self, on_click: Callable[[Spot], None], on_moved: Callable[[], None]):
        super().__init__(visible=False, css_classes=["beside"], overflow=Gtk.Overflow.HIDDEN)
        self.canvas, self.marks, self.on_click = Canvas(), Marks(), on_click
        self.canvas.hand = self
        self.canvas.connect("moved", lambda *_a: on_moved())
        self.photo: Optional[Path] = None
        self._around: Optional[Spot] = None  # to be shown from near once there is a picture
        self.name = Gtk.Label(css_classes=["osd", "over", "name"], halign=Gtk.Align.START, valign=Gtk.Align.START)
        self.set_child(self.canvas)
        self.add_overlay(self.marks)
        self.add_overlay(self.name)

    def show(self, photo: Path, name: str, around: Optional[Spot]) -> None:
        """`around` is a place of the photo, 0 to 1; None for all of it."""
        self.name.set_label(name)
        if photo != self.photo:
            self.photo, self._around = photo, around
            self.canvas.show(None)
            for size in (SOON, WHOLE):
                load_texture(photo, size, lambda texture, p=photo: self._loaded(p, texture))
        elif around != self._around:
            self._around = around
            self._look()

    def _loaded(self, photo: Path, texture) -> None:
        shown = self.canvas.texture
        if photo != self.photo or not texture or shown and shown.get_width() >= texture.get_width():
            return
        self.canvas.show(texture, keep_view=shown is not None)
        if not shown:
            self._look()

    def _look(self) -> None:
        if self._around:
            self.canvas.show_around(*self._around, CLOSE)
        else:
            self.canvas.reset()

    def click(self, x: float, y: float) -> None:
        frame = self.canvas.frame()
        if frame:
            spot = (x - frame[0]) / frame[2], (y - frame[1]) / frame[3]
            if all(0 <= p < 1 for p in spot):
                self.on_click(spot)


class Anywhere:
    def __init__(self, keep: Path, on_change: Callable[[], None]):
        self.keep, self.on_change = keep, on_change
        self.room: Optional[Room] = None
        self.done: List[Taken] = []
        self.start: Optional[End] = None  # of the next measurement
        self.pending: Optional[End] = None  # an end that is being looked for
        self.last: Optional[End] = None  # may still be put right in the other photo
        self.missed = self.nowhere = False

    # --- the photos
    def open(self, photos: List[Path]) -> None:
        if self.room and self.room.photos == photos:
            return
        self.close()
        self.forget()
        self.room = Room(photos, self.keep, self.on_change)

    def close(self) -> None:
        if self.room:
            self.room.close()
            self.room = None

    def ready(self, photo: Path) -> bool:
        return bool(self.room and self.room.known and len(self.room.sizes) > 1 and photo in self.room.sizes)

    def other(self, photo: Path) -> Optional[Path]:
        """The photo to show beside this one."""
        if not self.ready(photo):
            return None
        end = self.pending or self.last
        if end and photo != end.first and end is self.pending:
            return end.first
        of_end = [p for p in end.lines if p not in end.skipped] if end else []
        if end and end is not self.pending:
            of_end.sort(key=lambda p: p not in end.seen)
        return next((p for p in (*of_end, *([end.first] if end else ()), *self.room.sizes) if p != photo), None)

    # --- what the user does; places are 0 to 1 of a photo, `reading` how exactly one points (pixels)
    def click(self, photo: Path, at: Spot, reading: float) -> None:
        if not self.ready(photo):
            return
        if self.pending and photo != self.pending.first:
            self.same(photo, at, reading)
            return
        end = self.pending = End(photo, {photo: (*self._pixel(photo, at), reading)})
        self.missed = self.nowhere = False

        def found(answer: Optional[Dict]) -> None:
            if end is not self.pending:
                return
            end.searched = True
            for seen in answer["seen"] if answer else ():
                end.lines[seen["photo"]] = [tuple(place) for place in seen["line"]]
                if seen["spot"]:
                    end.hints[seen["photo"]] = tuple(seen["spot"])
            if answer and answer["sure"]:
                end.seen.update({p: (*spot, FOUND) for p, spot in end.hints.items()})
                self._settle(end)
            elif not end.lines:
                self.pending, self.nowhere = None, True
            self.on_change()
        self.room.find(photo, end.seen[photo][:2], found)
        self.on_change()

    def same(self, photo: Path, at: Spot, reading: float) -> None:
        """The place that is being looked for, or was found last, is there in the other photo."""
        end = self.pending or self.last
        if not end or not end.searched or photo == end.first:
            return
        seen = {end.first: end.seen[end.first], photo: (*self._pixel(photo, at), reading)}

        def checked(answer: Optional[Dict]) -> None:
            if end is not (self.pending or self.last):
                return
            self.missed = not answer or answer["off"][0] > max(AWAY * self.room.sizes[photo][0], 2 * max(one[2] for one in seen.values()))
            if not self.missed:
                end.seen = seen
                self._settle(end)
            self.on_change()
        self.room.ends([seen], checked)

    def agree(self, photo: Path) -> None:
        if self.pending and photo in self.pending.hints:
            size = self.room.sizes[photo]
            self.same(photo, tuple((p + .5) / s for p, s in zip(self.pending.hints[photo], size)), FOUND)

    def skip(self, photo: Path) -> None:
        end = self.pending
        if end:
            end.skipped.add(photo)
            self.missed = False
            if not set(end.lines) - end.skipped:
                self.pending, self.nowhere = None, True
            self.on_change()

    def _settle(self, end: End) -> None:
        self.pending, self.last = None, end
        taken = next((t for t in self.done if end in t.ends), None)
        if not taken and self.start and self.start is not end:
            taken = Taken((self.start, end))
            self.done.append(taken)
            self.start = None
        elif not taken:
            self.start = end
        ends = taken.ends if taken else (end,)

        def known(answer: Optional[Dict]) -> None:
            if not answer:
                if taken in self.done:
                    self.done.remove(taken)
            else:
                for one, spots in zip(ends, answer["spots"]):
                    one.spots = spots
                if taken:
                    taken.text = written(answer["size"], answer["give"])
                    taken.rough = answer["give"] > ROUGH * answer["size"]
            self.on_change()
        self.room.ends([one.seen for one in ends], known)

    def back(self) -> bool:
        """One step; False when there is nothing to take back."""
        if not (self.pending or self.start or self.done):
            return False
        if self.pending:
            self.pending = None
        elif self.start:
            self.start = None
        else:
            self.done.pop()
        self.last, self.missed, self.nowhere = self.start, False, False
        self.on_change()
        return True

    def forget(self) -> None:
        self.done, self.start, self.pending, self.last, self.missed, self.nowhere = [], None, None, None, False, False

    # --- showing it
    def _pixel(self, photo: Path, at: Spot) -> Spot:
        return tuple(p * size - .5 for p, size in zip(at, self.room.sizes[photo]))

    def around(self, photo: Path) -> Optional[Spot]:
        """The place that is worth a closer look in the other photo."""
        end = self.pending or self.last
        spot = end and (end.seen.get(photo, end.hints.get(photo)) or (None if end is self.pending else end.spots.get(photo)))
        return tuple((p + .5) / size for p, size in zip(spot, self.room.sizes[photo])) if spot else None

    def marks(self, photo: Path, canvas: Canvas, helping: bool) -> List[Mark]:
        """`helping`: the photo beside, which also shows where the place has to be."""
        frame = canvas.frame()
        if not frame or not self.ready(photo):
            return []
        scale = frame[2] / self.room.sizes[photo][0]
        place = lambda spot: (frame[0] + (spot[0] + .5) * scale, frame[1] + (spot[1] + .5) * scale, 0.)  # noqa: E731
        out = []
        end = self.pending or (self.last if helping else None)
        if end and photo in end.lines and len(end.lines[photo]) > 1:
            out.append(Mark((Curve(tuple(map(place, end.lines[photo]))),), (), "", None, None, quiet=end is not self.pending))
        for taken in self.done:
            ends = [place(one.spots[photo]) for one in taken.ends if photo in one.spots]
            out.append(Mark(tuple(map(Point, ends)), tuple(ends) if len(ends) == 2 else (), taken.text if len(ends) == 2 else "", None))
        for one in (self.start, self.pending):
            spot = one and (one.spots.get(photo) or one.seen.get(photo) or (one.hints.get(photo) if helping or photo != one.first else None))
            if spot:
                out.append(Mark((Point(place(spot)),), (), "", None, one is self.start or photo in one.seen))
        return out


def written(size: float, sure: float) -> str:
    """No more digits than the measurement has."""
    places = 1 if sure < 1 else 0
    return f"{number(size, places)} ± {number(max(sure, .1), places)} mm"

