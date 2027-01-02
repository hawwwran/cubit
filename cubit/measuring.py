"""What is being measured on photos, and what has been. A place in one photo is only a direction:
where it is seen in another photo tells how far away it is, or that it lies in the plane of a side of
a cube. The app looks for it in the other photos itself, shows what it found, and asks when it is not
sure. No widgets here."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

from .i18n import _, number
from .placing import Rect, Spot
from .marks import Mark
from .projects import Size
from .room import Room, Rooms, Seen, Side
from .shapes import Curve, Line, Point, Vector

FOUND = 2.  # pixels, how exactly the app finds a place
TWICE = .4  # seconds between the two clicks of a double one, at most
AWAY = .008  # of the width of a photo: a place this far from its line is another place
ROUGH, USELESS = .03, .25  # of a size, how exact it is
NEEDED = {"distance": 2, "height": 2, "angle": 3, "area": 3}  # places
NAMES = {"distance": _("Line"), "height": _("Height"), "angle": _("Angle"), "area": _("Area")}  # of a new one, with its number
OPEN = ("area",)  # these take as many places as the user clicks, the needed ones at least
LONGEST = 60  # letters of a name
CLOSES = 8.  # times as far as one points exactly: a click this near the first corner closes an outline


class Held(NamedTuple):
    """A point of a model that stands in the photos, in the model's own millimetres."""
    model: str  # the name of its file
    point: Vector


Where = Callable[[Held, Path], Optional[Tuple[Spot, float]]]  # where in a photo, 0 to 1, such a point is now, and how far from the camera


@dataclass(eq=False)
class End:
    first: Path
    seen: Dict[Path, Seen]
    on: Optional[Side] = None  # the side in whose plane it lies
    held: Optional[Held] = None  # it is a point of a model: seen in `first` only, `far` from its camera
    far: float = 0.
    lines: Dict[Path, List[Spot]] = field(default_factory=dict)  # where it has to be in the other photos, the best one to look at first
    hints: Dict[Path, Spot] = field(default_factory=dict)  # where it seems to be
    skipped: Set[Path] = field(default_factory=set)
    spots: Dict[Path, Spot] = field(default_factory=dict)  # once it is known where it is
    searched: bool = False
    apart: bool = False  # it clearly is not in that plane
    guessed: bool = False  # the app found it in another photo, but something else may be there as well
    sure: bool = False  # another photo, or the user, says that it is where it seems

    @classmethod
    def read(cls, data: Dict, folder: Path) -> End:
        seen = {folder / photo: (float(x), float(y), float(reading)) for photo, (x, y, reading) in data["seen"].items()}
        on = data["on"] and (str(data["on"][0]), str(data["on"][1]))
        held = Held(str(data["model"][0]), tuple(map(float, data["model"][1:4]))) if data.get("model") else None
        if held and (len(seen) != 1 or len(held.point) != 3):
            raise ValueError
        return cls(next(iter(seen)), seen, on, held, float(data["far"]) if held else 0., searched=True, apart=bool(data["apart"]), guessed=bool(data["guessed"]), sure=bool(data["sure"]))

    def write(self, folder: Path) -> Dict:
        photos = [self.first, *(photo for photo in self.seen if photo != self.first)]
        return {"seen": {str(photo.relative_to(folder)): [round(v, 2) for v in self.seen[photo]] for photo in photos}, "on": list(self.on) if self.on else None,
                "apart": self.apart, "guessed": self.guessed, "sure": self.sure,
                **({"model": [self.held.model, *(round(v, 3) for v in self.held.point)], "far": round(self.far, 2)} if self.held else {})}

    @property
    def assumed(self) -> bool:
        """Only a guess, or the user's choice of the surface, tells where it is."""
        return not self.sure and (self.guessed or bool(self.on) and len(self.seen) == 1)


@dataclass(eq=False)
class Taken:
    kind: str
    ends: List[End]
    room: Optional[Room]  # None until the photos are known
    value: Optional[float] = None
    give: Optional[float] = None
    around: Optional[float] = None  # the length of an area's outline
    wrong: str = ""  # why there is no number: "apart" (an end is not on the surface), "beside" (not over the foot), "unsure"
    known: bool = False
    said: str = ""  # the last time, for as long as it is not known again
    hidden: bool = False
    name: str = ""

    @classmethod
    def read(cls, data: Dict, folder: Path) -> Optional[Taken]:
        """None when a photo is gone, or it was not written by `write`."""
        try:
            ends = [End.read(end, folder) for end in data["ends"]]
            if not enough(data["kind"], len(ends)) or not all(photo.is_file() for end in ends for photo in end.seen):
                return None
            return cls(data["kind"], ends, None, said=str(data["text"]), hidden=bool(data["hidden"]), name=_name(data))
        except (KeyError, TypeError, ValueError, AttributeError, StopIteration):
            return None

    def write(self, folder: Path) -> Dict:
        return {"kind": self.kind, "name": self.name, "text": self.said if self.text == "?" else self.text, "hidden": self.hidden, "ends": [end.write(folder) for end in self.ends]}

    @property
    def text(self) -> str:
        if not self.known:
            return self.said
        if self.wrong:
            return "?"
        return ("≈ " if self.assumed else "") + written(self.kind, self.value, self.give, self.around)

    @property
    def told(self) -> bool:
        """There is a number to tell others, and the user has not hidden it."""
        return self.text not in ("", "?") and not self.hidden

    @property
    def assumed(self) -> bool:
        return any(end.assumed for end in self.ends)

    @property
    def rough(self) -> bool:
        return self.known and not self.wrong and self.give > (3. if self.kind == "angle" else ROUGH * self.value)

    def take(self, answer: Optional[Dict]) -> None:
        self.known, self.wrong = True, ""
        self.value, self.give, self.around = ((answer or {}).get(name) for name in ("value", "give", "around"))
        for end, spots in zip(self.ends, answer["spots"] if answer else ()):
            end.spots = spots
        if any(end.apart for end in self.ends):
            self.wrong = "apart"
        elif self.value is None or self.give is None or self.give > (15. if self.kind == "angle" else max(USELESS * self.value, 2.)):
            self.wrong = "unsure"
        elif self.kind == "height":
            photo, (x, y, reading) = next(iter(self.ends[1].seen.items()))
            foot, top = self.ends[0].spots.get(photo), self.ends[1].spots.get(photo)
            if foot and top and math.dist(top, (x, y)) > .3 * math.dist(foot, top) + 3 * reading:
                self.wrong = "beside"


@dataclass(frozen=True)
class Kept:
    """A measurement as it is, to go back to. The user can change only where its ends are seen; the rest follows."""
    taken: Taken
    seen: Tuple
    rest: Tuple = field(compare=False)

    @classmethod
    def of(cls, taken: Taken) -> Kept:
        # Where a point of a model is seen follows the model, which has its own way back.
        return cls(taken, tuple(end.held or tuple(sorted(end.seen.items())) for end in taken.ends), tuple((dict(end.hints), end.apart, end.guessed, end.sure) for end in taken.ends))

    def back(self) -> bool:
        """False when it is so already."""
        if Kept.of(self.taken) == self:
            return False
        for end, seen, rest in zip(self.taken.ends, self.seen, self.rest):
            if not end.held:
                end.seen = dict(seen)
            end.hints, end.apart, end.guessed, end.sure = dict(rest[0]), *rest[1:]
        return True


class Measuring:
    def __init__(self, rooms: Rooms, on_change: Callable[[], None]):
        self._rooms, self.on_change = rooms, on_change
        self.room: Optional[Room] = None  # of all the photos
        self._apart: Dict[Tuple[Path, ...], Room] = {}  # of those that do not go together with the rest
        self.kind, self.on_surface = "distance", False
        self.done: List[Taken] = []
        self.ends: List[End] = []  # of the next one
        self.guide: Dict[Path, List[Spot]] = {}  # where the top of a height can be
        self.pending: Optional[End] = None  # an end that is being looked for
        self.waiting: List[End] = []  # clicked meanwhile, to be looked for next
        self.last: Optional[End] = None  # may still be put right in the other photo
        self.missed = self.nowhere = self.outside = False
        self.chosen: Optional[Taken] = None  # the one to be highlighted
        self.trying: Optional[Taken] = None  # with the pointer as its last end
        self._asked = False
        self._working: Dict[Taken, bool] = {}  # those being worked out, and whether they have changed since
        self._clicked: Tuple[Optional[Path], Spot, float] = (None, (0., 0.), 0.)
        self._side: Optional[Path] = None  # the other photo the user went to

    # --- the photos
    def open(self, photos: List[Path]) -> None:
        if self.room and self.room.photos == photos:
            return
        self.close()
        self._unfinished()
        self._asked = False
        self.room = self._rooms.open(photos, self._again)

    def _again(self) -> None:
        """Another photo may have come: what was measured before holds, a little more exactly."""
        self._fit(self.done)
        self.on_change()

    def _again_apart(self) -> None:
        """A room that turns out not to have a photo leaves what was measured in it to another one."""
        self._fit([taken for taken in self.done if taken.room is not self.of(taken.ends[0].first)])
        self.on_change()

    def _fit(self, measured: List[Taken]) -> None:
        for taken in measured if self.room and self.room.known else ():
            taken.room = self.of(taken.ends[0].first)
            if all(photo in taken.room.photos for end in taken.ends for photo in end.seen):
                self._work_out(taken)
            else:
                taken.take(None)  # its photos do not go together any more

    def close(self) -> None:
        if self.room:
            self.room.close(self._again)
        for room in self._apart.values():
            room.close()
        self.room, self._apart, self._working = None, {}, {}

    def of(self, photo: Path) -> Optional[Room]:
        """The room this photo is measured in. Those where the cubes stood elsewhere have one together, and
        so on with what does not go together there."""
        room = self.room
        while room and room.known is not None and photo not in room.sizes and len(room.photos) > 1:
            photos = tuple(room.moved) if photo in room.moved else (photo,)
            if photos not in self._apart:
                self._apart[photos] = self._rooms.apart(list(photos), self._again_apart)
            room = self._apart[photos]
        return room

    def ready(self, photo: Path) -> bool:
        room = self.of(photo)
        return bool(room and room.known and photo in room.sizes)

    def pairs(self, photo: Path) -> bool:
        """Whether another photo can tell where something in this one is."""
        return self.ready(photo) and len(self.of(photo).sizes) > 1

    # --- the photo beside this one
    @property
    def _asked_about(self) -> Optional[End]:
        """The place to be looked at in the other photo."""
        return self.pending if self.pending and (self.pending.searched or not self.last) else self.last

    def others(self, photo: Path) -> List[Path]:
        """Those that can be shown beside this one, the best first."""
        if not self.pairs(photo):
            return []
        end = self._asked_about
        if end and end is self.pending and photo != end.first:
            return [end.first]
        rest = [p for p in self.of(photo).sizes if p != photo]
        if end and end is self.pending and end.searched:
            return [p for p in end.lines if p != photo and p not in end.skipped]
        if end:
            rank = [*end.seen, *(p for p in end.lines if not end.on or p in end.spots), *end.spots]
            rest.sort(key=lambda p: rank.index(p) if p in rank else len(rank))
        return rest

    def other(self, photo: Path) -> Optional[Path]:
        others = self.others(photo)
        return self._side if self._side in others else next(iter(others), None)

    def turn(self, photo: Path, step: int) -> None:
        """To the next one beside, in the order of the gallery."""
        order = sorted(self.others(photo), key=self.room.photos.index)
        if order:
            self._side = order[(order.index(self.other(photo)) + step) % len(order)]
            self.missed = False
            self.on_change()

    def went(self) -> None:
        """The user went to another photo."""
        self._side, self.trying = None, None

    # --- what the user does; places are 0 to 1 of a photo, `reading` how exactly one points (pixels)
    def measure(self, kind: str) -> None:
        if kind != self.kind:
            self.kind = kind
            self._unfinished()
            self.on_change()

    def where(self, on_surface: bool) -> None:
        if on_surface != self.on_surface:
            self.on_surface = on_surface
            self._unfinished()
            self.on_change()

    def choose_surface(self, photo: Path, side: Side) -> None:
        self.of(photo).surface = side
        self.missed = self.nowhere = self.outside = False
        self.on_change()

    def _unfinished(self) -> None:
        self.ends, self.guide, self.pending, self.waiting, self.last, self.trying = [], {}, None, [], None, None
        self.missed = self.nowhere = self.outside = False

    def _end(self, photo: Path, at: Spot, reading: float, held: Optional[Held] = None, far: float = 0.) -> End:
        """`on` where nothing else is needed to know the place. A point of a model is known as it is;
        the top of a height is whatever is right above the foot."""
        top = self.kind == "height" and bool(self.ends)
        if held and not top:
            return End(photo, {photo: (*self._pixel(photo, at), reading)}, None, held, far, searched=True, sure=True)
        return End(photo, {photo: (*self._pixel(photo, at), reading)}, self.of(photo).surface if self.on_surface and not top else None)

    def click(self, photo: Path, at: Spot, reading: float, held: Optional[Held] = None, far: float = 0.) -> None:
        """`held` and `far` when a model is there: the point of it, and how far from the camera."""
        if not self.ready(photo):
            return
        if self.pending and photo != self.pending.first:
            self.same(photo, at, reading)
            return
        if self.ends and self.of(self.ends[0].first) is not self.of(photo):
            self._unfinished()
        end = self._end(photo, at, reading, held, far)
        spot, now = end.seen[photo][:2], time.monotonic()
        before, self._clicked = self._clicked, (photo, spot, now)
        if before[0] == photo and now - before[2] < TWICE and math.dist(spot, before[1]) < 3 * reading:
            return  # the second click of two quick ones
        first = self.ends[0].spots.get(photo) or self.ends[0].seen.get(photo) if self.ends else None
        if first and math.dist(spot, first[:2]) < CLOSES * reading and self.finish():
            return
        if self.ends and photo in self.ends[-1].seen and math.dist(spot, self.ends[-1].seen[photo][:2]) < 3 * reading:
            return
        self.missed = self.nowhere = self.outside = False
        self.chosen = self.trying = None
        if self.pending and self.to_come:
            self.waiting.append(end)
        elif self.waiting:
            self.waiting[-1] = end
        elif end.held:
            self._settle(end)
        elif end.on or self.kind == "height" and self.ends:
            self._place(end)
        elif self.pairs(photo):
            self._look_for(end)
        self.on_change()

    @property
    def to_come(self) -> int:
        """How many places are still to be clicked; an outline can always take one more."""
        return max(NEEDED[self.kind] - self.clicked, int(self.kind in OPEN))

    @property
    def clicked(self) -> int:
        """The places of the measurement that is not finished."""
        return len(self.ends) + len(self.waiting) + bool(self.pending)

    def _look_for(self, end: End) -> None:
        self.pending = end

        def found(answer: Optional[Dict]) -> None:
            if end is not self.pending:
                return
            self._found(end, answer)
            if end.hints:
                end.seen.update({p: (*spot, FOUND) for p, spot in end.hints.items()})
                end.guessed = not answer["sure"]
                self._settle(end)
            elif not end.lines:
                self.pending, self.waiting, self.nowhere = None, [], True
            self.on_change()
        self.of(end.first).find(end.first, end.seen[end.first][:2], None, found)

    @staticmethod
    def _found(end: End, answer: Optional[Dict]) -> None:
        end.searched = True
        for seen in answer["seen"] if answer else ():
            end.lines[seen["photo"]] = [tuple(place) for place in seen["line"]]
            if seen["spot"]:
                end.hints[seen["photo"]] = tuple(seen["spot"])

    def _place(self, end: End) -> None:
        """It is known where it is without another photo. Those that there are may know better."""
        room = self.of(end.first)

        def checked(answer: Optional[Dict]) -> None:
            if len(end.seen) > 1 or end.sure:
                return  # the user was faster
            self._found(end, answer)
            end.sure = bool(answer and answer["sure"] and not answer["apart"])
            if answer and answer["apart"]:
                end.apart = True
                if not self.pending and (end in self.ends or self.done and end in self.done[-1].ends and not self.ends):
                    self.last = end  # to be put right
                for taken in self.done:
                    if end in taken.ends:
                        self._work_out(taken)
            elif end.sure and end is self.last:
                self._next_doubt(end)
            self.on_change()

        def placed(answer: Optional[Dict]) -> None:
            if before != self.ends or self.pending:
                return
            if answer:
                self._settle(end)
                if end.on and self.pairs(end.first):
                    room.find(end.first, end.seen[end.first][:2], end.on, checked)
            else:
                self.outside = True
            self.on_change()
        before = list(self.ends)
        room.measure(self.kind, [known_by(one) for one in (*before, end)], placed)

    def same(self, photo: Path, at: Spot, reading: float) -> None:
        """The place that is being looked for, or was found last, is there in the other photo."""
        end = self._asked_about
        if not end or end.held or end.on and not end.assumed or not end.searched or photo == end.first:
            return
        seen = {end.first: end.seen[end.first], photo: (*self._pixel(photo, at), reading)}

        def checked(answer: Optional[Dict]) -> None:
            if end is not self.pending and not any(end in ends for ends in (self.ends, *(taken.ends for taken in self.done))):
                return  # removed meanwhile
            self.missed = not answer or answer["off"][0] > max(AWAY * self.of(photo).sizes[photo][0], 2 * max(one[2] for one in seen.values()))
            if not self.missed:
                end.seen, end.hints, end.apart, end.guessed = seen, {}, False, False
                if end is self.pending:
                    self._settle(end)
                else:
                    self._put_right(end)
                self._next_doubt(end)
            self.on_change()
        self.of(photo).measure("distance", [(seen, None, 0.)], checked)

    def click_beside(self, photo: Path, at: Spot, reading: float) -> None:
        """In the photo beside: the place that was found is another one, or a new one."""
        end = self._asked_about
        right = end and not end.held and end.searched and (not end.on or end.assumed) and photo != end.first
        (self.same if right else self.click)(photo, at, reading)

    def cancel(self) -> bool:
        """Leaves what is going on; False when nothing is."""
        if self.chosen and not self.pending and not self.ends:
            self.choose(None)
            return True
        return bool(self.pending or self.ends) and self.back()

    def _next_doubt(self, end: End) -> None:
        """If nothing confirms this one, it is asked about, else another end of the same measurement."""
        ends = next((taken.ends for taken in self.done if end in taken.ends), self.ends)
        self.last = next((one for one in sorted(ends, key=lambda one: (not one.apart, one is not end)) if one.assumed), end)

    def can_agree(self, photo: Optional[Path]) -> bool:
        """Whether that photo shows a place for the user to confirm."""
        last = self._asked_about
        return bool(last and last is not self.pending and last.assumed and last.searched and not last.apart and photo != last.first and photo in last.spots)

    def agree(self, photo: Path) -> None:
        if self.can_agree(photo):
            self.last.sure = True
            self._next_doubt(self.last)
            self.on_change()

    def skip(self, photo: Path) -> None:
        end = self.pending
        if end:
            end.skipped.add(photo)
            self.missed = False
            if not set(end.lines) - end.skipped:
                self.pending, self.waiting, self.nowhere = None, [], True
            self.on_change()

    def _settle(self, end: End) -> None:
        """One more end is known."""
        self.pending, self.last = None, end
        self.ends.append(end)
        if self.kind in OPEN or len(self.ends) < NEEDED[self.kind]:
            self._partly()
            if self.waiting:
                following = self.waiting.pop(0)
                (self._settle if following.held else self._place if self.kind == "height" else self._look_for)(following)
            return
        self._finish()

    def _finish(self) -> None:
        taken = Taken(self.kind, self.ends, self.of(self.ends[0].first), name=free_name(self.kind, [one.name for one in self.done]))
        self.done.append(taken)
        self.ends, self.guide, self.trying = [], {}, None
        self._next_doubt(taken.ends[-1])
        self._work_out(taken)

    def finish(self) -> bool:
        """Closes an outline; False when there is none that could be closed."""
        if self.kind not in OPEN or len(self.ends) < NEEDED[self.kind] or self.pending or self.waiting:
            return False
        self._finish()
        self.on_change()
        return True

    def _put_right(self, end: End) -> None:
        taken = next((t for t in self.done if end in t.ends), None)
        if taken:
            self._work_out(taken)
        else:
            self._partly()

    def _partly(self) -> None:
        ends = list(self.ends)

        def known(answer: Optional[Dict]) -> None:
            for one, spots in zip(ends, answer["spots"] if answer else ()):
                one.spots = spots
            if answer and ends == self.ends:
                self.guide = answer["guide"]
            self.on_change()
        self.of(ends[0].first).measure(self.kind, [known_by(one) for one in ends], known)

    def _work_out(self, taken: Taken) -> None:
        """One question at a time for each: a model that is being pulled changes it many times a second."""
        if taken in self._working:
            self._working[taken] = True
            return
        self._working[taken] = False

        def known(answer: Optional[Dict]) -> None:
            again = self._working.pop(taken, False)
            taken.take(answer)
            if again and taken in self.done and taken.room:
                self._work_out(taken)
            self.on_change()
        taken.room.measure(taken.kind, [known_by(one) for one in taken.ends], known)

    def follow(self, where: Where) -> None:
        """The ends that are points of models go where the models are now."""
        def moved(end: End) -> bool:
            now = end.held and self.ready(end.first) and where(end.held, end.first)
            if not now:
                return False
            x, y, reading = end.seen[end.first]
            spot = self._pixel(end.first, now[0])
            if math.dist(spot, (x, y)) < .02 and abs(now[1] - end.far) < .02:
                return False
            end.seen, end.far = {end.first: (*spot, reading)}, now[1]
            return True
        changed = [taken for taken in self.done if taken.room and [end for end in taken.ends if moved(end)]]
        for taken in changed:
            self._work_out(taken)
        if [end for end in self.ends if moved(end)]:
            self._partly()
        elif changed:
            self.on_change()

    # --- while the pointer moves
    def hover(self, photo: Path, at: Optional[Spot], reading: float, held: Optional[Held] = None, far: float = 0.) -> None:
        """Shows the last end where the pointer is, when no search is needed for that."""
        last = enough(self.kind, len(self.ends) + 1) and not self.pending
        if not at or not last or not (held or self.on_surface or self.kind == "height") or not self.ready(photo) or self.of(photo) is not self.of(self.ends[0].first):
            if self.trying:
                self.trying = None
                self.on_change()
            return
        if self._asked:
            return
        self._asked, trying = True, Taken(self.kind, [*self.ends, self._end(photo, at, reading, held, far)], self.of(photo))
        ends = list(self.ends)

        def known(answer: Optional[Dict]) -> None:
            self._asked = False
            if ends == self.ends and answer:
                trying.take(answer)
                self.trying = trying
                self.on_change()
        trying.room.measure(trying.kind, [known_by(one) for one in trying.ends], known)

    # --- the list
    def choose(self, taken: Optional[Taken]) -> None:
        self.chosen = taken
        if taken:
            taken.hidden = False
        self.on_change()

    def hide(self, taken: Taken, hidden: bool) -> None:
        taken.hidden = hidden
        if hidden and self.chosen is taken:
            self.chosen = None
        self.on_change()

    def rename(self, taken: Taken, name: str) -> None:
        taken.name = name.strip()[:LONGEST] or taken.name
        self.on_change()

    def remove(self, taken: Taken) -> None:
        self.done = [one for one in self.done if one is not taken]
        if self.chosen is taken:
            self.chosen = None
        if self.last in taken.ends:
            self.last = None
        self.on_change()

    def back(self) -> bool:
        """One step; False when there is nothing to take back."""
        if self.waiting:
            self.waiting.pop()
            self.on_change()
            return True
        if self.pending:
            self.pending = None
        elif self.ends:
            self.ends = self.ends[:-1]
            self.guide = {}
        elif self.done:
            self.remove(self.chosen or self.done[-1])
        else:
            return False
        self.last, self.trying, self.missed, self.nowhere, self.outside = None, None, False, False, False
        self.on_change()
        return True

    def forget(self) -> None:
        self._unfinished()
        self.done, self.chosen = [], None

    # --- from one time to the next
    def read(self, kept: List[Dict], folder: Path) -> List[Optional[Taken]]:
        """What became of each of them; None for one that cannot be read any more."""
        read = [Taken.read(data, folder) for data in named(kept)]
        self.done = [taken for taken in read if taken]
        return read

    def write(self, folder: Path) -> List[Dict]:
        return [taken.write(folder) for taken in self.done]

    def sizes(self, folder: Path) -> List[Size]:
        return [Size(n, taken.kind, taken.text, tuple({str(photo.relative_to(folder)): (round(seen[0], 1), round(seen[1], 1)) for photo, seen in end.seen.items()} for end in taken.ends), taken.name)
                for n, taken in enumerate(self.done, 1) if taken.told]

    # --- undo
    @property
    def unfinished(self) -> bool:
        """`back` would take back a click, not a measurement."""
        return bool(self.waiting or self.pending or self.ends)

    def state(self) -> Tuple[Kept, ...]:
        return tuple(map(Kept.of, self.done))

    def restore(self, state: Tuple[Kept, ...]) -> None:
        self._unfinished()
        before, self.done, self.chosen = self.done, [kept.taken for kept in state], None
        changed = [kept.taken for kept in state if kept.back() or kept.taken not in before]
        self._fit(changed)
        self.on_change()

    # --- showing it
    def _pixel(self, photo: Path, at: Spot) -> Spot:
        return tuple(p * size - .5 for p, size in zip(at, self.of(photo).sizes[photo]))

    def around(self, photo: Path) -> Optional[Spot]:
        """The place that is worth a closer look in the other photo."""
        end = self._asked_about
        if end and end.on:
            spot = end.spots.get(photo)
        else:
            spot = end and (end.seen.get(photo, end.hints.get(photo)) or (None if end is self.pending else end.spots.get(photo)))
        return tuple((p + .5) / size for p, size in zip(spot, self.of(photo).sizes[photo])) if spot else None

    def onto(self, photo: Path, frame: Rect) -> Callable[[Spot], Tuple[float, float, float]]:
        """Where a pixel of the photo is drawn."""
        scale = frame[2] / self.of(photo).sizes[photo][0]
        return lambda spot: (frame[0] + (spot[0] + .5) * scale, frame[1] + (spot[1] + .5) * scale, 0.)

    def helps(self, photo: Path, frame: Optional[Rect], beside: bool) -> List[Mark]:
        """Where a place can be. `beside`: in the photo beside, which also has it for the place found last."""
        if not frame or not self.ready(photo):
            return []
        place, out = self.onto(photo, frame), []
        end = self._asked_about if beside else self.pending
        if end and (not end.on or end.assumed) and len(end.lines.get(photo, ())) > 1:
            out.append(Mark((Curve(tuple(map(place, end.lines[photo]))),), (), "", None, None, quiet=end is not self.pending))
        if len(self.guide.get(photo, ())) > 1 and self.ends:
            out.append(Mark((Curve(tuple(map(place, self.guide[photo]))),), (), "", None, None, quiet=True))
        return out

    def marks(self, photo: Path, frame: Optional[Rect], bright: Optional[Taken]) -> List[Mark]:
        """The measurements. `bright` stands out among the rest, and is there even when it is hidden."""
        if not frame or not self.ready(photo):
            return []
        place = self.onto(photo, frame)
        shown = [taken for taken in self.done if not taken.hidden or taken is bright]
        return [self._mark(taken, [spot and place(spot) for spot in (end.spots.get(photo) for end in taken.ends)], bright)
                for taken in sorted((*shown, *filter(None, [self.trying])), key=lambda one: one is bright)]

    def next_ones(self, photo: Path, frame: Optional[Rect]) -> List[Mark]:
        """The places of the measurement that is not finished."""
        if not frame or not self.ready(photo):
            return []
        place, out = self.onto(photo, frame), []
        for one in (*self.ends, *filter(None, [self.pending]), *self.waiting):
            spot = one.spots.get(photo) or one.seen.get(photo)
            if spot:
                out.append(Mark((Point(place(spot)),), (), "", None, quiet=one in self.waiting))
        if self.kind in OPEN and not self.trying:
            known = [spot and place(spot) for spot in (one.spots.get(photo) for one in self.ends)]
            out.append(Mark(tuple(Line(a, b) for a, b in zip(known, known[1:]) if a and b), (), "", None, None))
        return out

    @staticmethod
    def _mark(taken: Taken, places: Sequence, bright: Optional[Taken]) -> Mark:
        outline = taken.kind in OPEN
        lines = [Line(a, b) for a, b in zip(places, (*places[1:], places[0]) if outline else places[1:]) if a and b]
        strong, quiet = taken is bright, bool(bright) and taken is not bright
        at = None
        if all(places) and not quiet:
            at = tuple(sum(axis) / len(places) for axis in zip(*places)) if outline else lines[0].at if taken.kind != "angle" else places[1]
        if taken.kind == "angle" and len(lines) == 2:
            lines.append(_arc(*places))
        return Mark((*lines, *(Point(p) for p in places if p)), (), taken.text if at else "", at, strong, quiet, taken)


def _name(data: Dict) -> str:
    name = data.get("name")
    return name.strip()[:LONGEST] if isinstance(name, str) else ""


def free_name(kind: str, taken: Sequence[str]) -> str:
    """Line 1, or the first number after it that no other has."""
    count = 1
    while f"{NAMES[kind]} {count}" in taken:
        count += 1
    return f"{NAMES[kind]} {count}"


def named(kept: Sequence[Dict]) -> List[Dict]:
    """Measurements as they were written, each with a name: those from before there were names get one."""
    names, out = [_name(one) for one in kept], []
    for place, one in enumerate(kept):
        if not names[place] and isinstance(one.get("kind"), str) and one["kind"] in NAMES:
            names[place] = free_name(one["kind"], names)
        out.append({**one, "name": names[place]})
    return out


def sizes_of(kept: Sequence[Dict]) -> List[Size]:
    """What `Measuring.sizes` tells, from measurements as they were written."""
    out = []
    for count, one in enumerate(named(kept), 1):
        try:
            places = tuple({str(photo): (round(float(x), 1), round(float(y), 1)) for photo, (x, y, _reading) in end["seen"].items()} for end in one["ends"])
            if not one["hidden"] and one["text"] not in ("", "?"):
                out.append(Size(count, str(one["kind"]), str(one["text"]), places, one["name"]))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out


def known_by(end: End) -> Tuple[Dict[Path, Seen], Optional[Side], float]:
    return end.seen, end.on, end.far


def _arc(a, corner, b) -> Curve:
    """Between the arms of an angle, near its corner."""
    first, second = (math.atan2(p[1] - corner[1], p[0] - corner[0]) for p in (a, b))
    turn = (second - first + math.pi) % math.tau - math.pi
    radius = min(26., *(math.dist(p, corner) * .6 for p in (a, b)))
    return Curve(tuple((corner[0] + radius * math.cos(first + turn * i / 16), corner[1] + radius * math.sin(first + turn * i / 16), 0.) for i in range(17)))


def enough(kind: str, count: int) -> bool:
    """Whether a measurement of this kind can have so many places."""
    return count >= NEEDED[kind] if kind in OPEN else count == NEEDED[kind]


def written(kind: str, size: float, sure: float, around: Optional[float] = None) -> str:
    """No more digits than the measurement has. An area with the length of its outline."""
    if kind == "area":
        unit, one = ("m²", 1e6) if size >= 1e5 else ("cm²", 100.)
        size, sure = size / one, max(sure / one, .001)
        places = min(3, max(0, math.ceil(-math.log10(sure))))
        area = f"{number(size, places)} ± {number(max(sure, 10 ** -places), places)} {unit}"
        return area if around is None else _("{area}, {length} around").format(area=area, length=f"{number(around, 0)} mm")
    places = 1 if sure < 1 else 0
    unit = "°" if kind == "angle" else " mm"
    return f"{number(size, places)} ± {number(max(sure, .1), places)}{unit}"
