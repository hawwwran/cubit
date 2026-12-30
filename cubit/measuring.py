"""What is being measured on photos, and what has been. A place in one photo is only a direction:
where it is seen in another photo tells how far away it is, or that it lies in the plane of a side of
a cube. The app looks for it in the other photos itself, shows what it found, and asks when it is not
sure. No widgets here."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from .i18n import number
from .placing import Rect, Spot
from .marks import Mark
from .projects import Size
from .room import Room, Rooms, Seen, Side
from .shapes import Curve, Line, Point

FOUND = 2.  # pixels, how exactly the app finds a place
TWICE = .4  # seconds between the two clicks of a double one, at most
AWAY = .008  # of the width of a photo: a place this far from its line is another place
ROUGH, USELESS = .03, .25  # of a size, how exact it is
NEEDED = {"distance": 2, "height": 2, "angle": 3}  # places


@dataclass(eq=False)
class End:
    first: Path
    seen: Dict[Path, Seen]
    on: Optional[Side] = None  # the side in whose plane it lies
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
        return cls(next(iter(seen)), seen, on, searched=True, apart=bool(data["apart"]), guessed=bool(data["guessed"]), sure=bool(data["sure"]))

    def write(self, folder: Path) -> Dict:
        photos = [self.first, *(photo for photo in self.seen if photo != self.first)]
        return {"seen": {str(photo.relative_to(folder)): [round(v, 2) for v in self.seen[photo]] for photo in photos}, "on": list(self.on) if self.on else None,
                "apart": self.apart, "guessed": self.guessed, "sure": self.sure}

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
    wrong: str = ""  # why there is no number: "apart" (an end is not on the surface), "beside" (not over the foot), "unsure"
    known: bool = False
    said: str = ""  # the last time, for as long as it is not known again
    hidden: bool = False

    @classmethod
    def read(cls, data: Dict, folder: Path) -> Optional[Taken]:
        """None when a photo is gone, or it was not written by `write`."""
        try:
            ends = [End.read(end, folder) for end in data["ends"]]
            if len(ends) != NEEDED[data["kind"]] or not all(photo.is_file() for end in ends for photo in end.seen):
                return None
            return cls(data["kind"], ends, None, said=str(data["text"]), hidden=bool(data["hidden"]))
        except (KeyError, TypeError, ValueError, AttributeError, StopIteration):
            return None

    def write(self, folder: Path) -> Dict:
        return {"kind": self.kind, "text": self.said if self.text == "?" else self.text, "hidden": self.hidden, "ends": [end.write(folder) for end in self.ends]}

    @property
    def text(self) -> str:
        if not self.known:
            return self.said
        if self.wrong:
            return "?"
        return ("≈ " if self.assumed else "") + written(self.kind, self.value, self.give)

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
        self.value, self.give = (answer or {}).get("value"), (answer or {}).get("give")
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
        return cls(taken, tuple(tuple(sorted(end.seen.items())) for end in taken.ends), tuple((dict(end.hints), end.apart, end.guessed, end.sure) for end in taken.ends))

    def back(self) -> bool:
        """False when it is so already."""
        if Kept.of(self.taken) == self:
            return False
        for end, seen, rest in zip(self.taken.ends, self.seen, self.rest):
            end.seen = dict(seen)
            end.hints, end.apart, end.guessed, end.sure = dict(rest[0]), *rest[1:]
        return True


class Measuring:
    def __init__(self, rooms: Rooms, on_change: Callable[[], None]):
        self._rooms, self.on_change = rooms, on_change
        self.room: Optional[Room] = None  # of all the photos
        self._alone: Dict[Path, Room] = {}  # of those that do not go together with the rest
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
        for room in self._alone.values():
            room.close()
        self.room, self._alone = None, {}

    def of(self, photo: Path) -> Optional[Room]:
        """The room this photo is measured in."""
        if not self.room or self.room.known is None or photo in self.room.sizes or len(self.room.photos) < 2:
            return self.room
        if photo not in self._alone:
            self._alone[photo] = Room([photo], None, self.on_change)
        return self._alone[photo]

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

    def _end(self, photo: Path, at: Spot, reading: float) -> End:
        """`on` where nothing else is needed to know the place."""
        flat = self.on_surface and not (self.kind == "height" and self.ends)
        return End(photo, {photo: (*self._pixel(photo, at), reading)}, self.of(photo).surface if flat else None)

    def click(self, photo: Path, at: Spot, reading: float) -> None:
        if not self.ready(photo):
            return
        if self.pending and photo != self.pending.first:
            self.same(photo, at, reading)
            return
        if self.ends and self.of(self.ends[0].first) is not self.of(photo):
            self._unfinished()
        end = self._end(photo, at, reading)
        spot, now = end.seen[photo][:2], time.monotonic()
        before, self._clicked = self._clicked, (photo, spot, now)
        if before[0] == photo and now - before[2] < TWICE and math.dist(spot, before[1]) < 3 * reading:
            return  # the second click of two quick ones
        if self.ends and photo in self.ends[-1].seen and math.dist(spot, self.ends[-1].seen[photo][:2]) < 3 * reading:
            return
        self.missed = self.nowhere = self.outside = False
        self.chosen = self.trying = None
        if self.pending and self.to_come:
            self.waiting.append(end)
        elif self.waiting:
            self.waiting[-1] = end
        elif end.on or self.kind == "height" and self.ends:
            self._place(end)
        elif self.pairs(photo):
            self._look_for(end)
        self.on_change()

    @property
    def to_come(self) -> int:
        """How many places are still to be clicked."""
        return NEEDED[self.kind] - len(self.ends) - len(self.waiting) - bool(self.pending)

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
        if not end or end.on and not end.assumed or not end.searched or photo == end.first:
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
        self.of(photo).measure("distance", [(seen, None)], checked)

    def click_beside(self, photo: Path, at: Spot, reading: float) -> None:
        """In the photo beside: the place that was found is another one, or a new one."""
        end = self._asked_about
        right = end and end.searched and (not end.on or end.assumed) and photo != end.first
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
        if len(self.ends) < NEEDED[self.kind]:
            self._partly()
            if self.waiting:
                following = self.waiting.pop(0)
                (self._place if self.kind == "height" else self._look_for)(following)
            return
        taken = Taken(self.kind, self.ends, self.of(end.first))
        self.done.append(taken)
        self.ends, self.guide = [], {}
        self._next_doubt(end)
        self._work_out(taken)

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
        def known(answer: Optional[Dict]) -> None:
            taken.take(answer)
            self.on_change()
        taken.room.measure(taken.kind, [known_by(one) for one in taken.ends], known)

    # --- while the pointer moves
    def hover(self, photo: Path, at: Optional[Spot], reading: float) -> None:
        """Shows the last end where the pointer is, when no search is needed for that."""
        last = len(self.ends) == NEEDED[self.kind] - 1 and not self.pending
        if not at or not last or not (self.on_surface or self.kind == "height") or not self.ready(photo) or self.of(photo) is not self.of(self.ends[0].first):
            if self.trying:
                self.trying = None
                self.on_change()
            return
        if self._asked:
            return
        self._asked, trying = True, Taken(self.kind, [*self.ends, self._end(photo, at, reading)], self.of(photo))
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
    def read(self, kept: List[Dict], folder: Path) -> None:
        self.done = [taken for data in kept if (taken := Taken.read(data, folder))]

    def write(self, folder: Path) -> List[Dict]:
        return [taken.write(folder) for taken in self.done]

    def sizes(self, folder: Path) -> List[Size]:
        return [Size(n, taken.kind, taken.text, tuple({str(photo.relative_to(folder)): (round(seen[0], 1), round(seen[1], 1)) for photo, seen in end.seen.items()} for end in taken.ends))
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
        return out

    @staticmethod
    def _mark(taken: Taken, places: Sequence, bright: Optional[Taken]) -> Mark:
        lines = [Line(a, b) for a, b in zip(places, places[1:]) if a and b]
        strong, quiet = taken is bright, bool(bright) and taken is not bright
        at = None
        if len(lines) == len(places) - 1 and not quiet:
            at = lines[0].at if taken.kind != "angle" else places[1]
        if taken.kind == "angle" and len(lines) == 2:
            lines.append(_arc(*places))
        return Mark((*lines, *(Point(p) for p in places if p)), (), taken.text if at else "", at, strong, quiet, taken)


def known_by(end: End) -> Tuple[Dict[Path, Seen], Optional[Side]]:
    return end.seen, end.on


def _arc(a, corner, b) -> Curve:
    """Between the arms of an angle, near its corner."""
    first, second = (math.atan2(p[1] - corner[1], p[0] - corner[0]) for p in (a, b))
    turn = (second - first + math.pi) % math.tau - math.pi
    radius = min(26., *(math.dist(p, corner) * .6 for p in (a, b)))
    return Curve(tuple((corner[0] + radius * math.cos(first + turn * i / 16), corner[1] + radius * math.sin(first + turn * i / 16), 0.) for i in range(17)))


def written(kind: str, size: float, sure: float) -> str:
    """No more digits than the measurement has."""
    places = 1 if sure < 1 else 0
    unit = "°" if kind == "angle" else " mm"
    return f"{number(size, places)} ± {number(max(sure, .1), places)}{unit}"
