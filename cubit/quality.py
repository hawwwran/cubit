"""How good a photo is for measuring, as toolbox/measuring-cube/scripts/cube.py grades it: what the
grade means, what lowers it, and what to do better next time. And what a set of photos is good for
together. No GTK."""

from __future__ import annotations

import math
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from .i18n import _, number

GOOD, FAIR, BAD = "good", "fair", "bad"
FINE = 7  # from this grade on nothing has to be done
APART, WIDE = 12., 35.  # degrees between two views of a cube: less than the first tells little of depths, from the second on they are exact


class Check(NamedTuple):
    name: str
    score: int
    value: object

    @property
    def level(self) -> str:
        return GOOD if self.score >= FINE else FAIR if self.score >= 4 else BAD


class Row(NamedTuple):
    level: str
    label: str
    value: str
    tip: str  # "" while there is nothing to do better


_LABELS = {"cube": _("Cube"), "faces": _("Sides of the cube in sight"), "size": _("Size of the cube in the photo"), "sharp": _("Sharpness"),
           "light": _("Light"), "focal": _("Data from the camera"), "fit": _("Reading of the cube"), "exact": _("One metre beside the cube")}
_TIPS = {"cube": _("Put the cube beside what you want to measure, so that its pattern can be seen."),
         "faces": _("Take it from a corner of the cube and from above, so that two or three of its sides can be seen."),
         "size": _("Come closer, or put the cube closer to the camera."),
         "sharp": _("Hold still, tap the cube to focus on it, and send the original, not a reduced copy."),
         "light": _("Turn on more light, and mind reflections on the cube."),
         "focal": _("Send the original file. Chat apps and editors remove the data that tell how wide the lens sees."),
         "fit": _("The pattern does not look as it should: nothing may cover it, and the photo must not be blurred or edited."),
         "exact": _("Come closer to the cube, with more of its sides in sight.")}


class Quality(NamedTuple):
    score: int  # 1 to 10
    use: bool  # else the agent leaves it out
    checks: Tuple[Check, ...]

    @classmethod
    def read(cls, data: Dict) -> Optional[Quality]:
        try:
            return cls(int(data["score"]), bool(data["use"]), tuple(Check(name, int(check["score"]), check["value"]) for name, check in data["checks"].items() if name in _LABELS))
        except (KeyError, TypeError, ValueError, AttributeError):
            return None

    @property
    def level(self) -> str:
        return BAD if not self.use else GOOD if self.score >= FINE else FAIR

    @property
    def verdict(self) -> str:
        if any(check.name == "cube" for check in self.checks):
            return _("There is no cube in it, so it can only be used for looking, not for measuring.")
        return {GOOD: _("Good for measuring."), FAIR: _("It can be used, but dimensions from it may be less exact."),
                BAD: _("Too bad for measuring. The agent does not measure in it, as it would spoil the results.")}[self.level]

    def rows(self) -> List[Row]:
        """The worst first."""
        return [Row(check.level, _LABELS[check.name], _value(check), "" if check.level == GOOD else _TIPS[check.name])
                for check in sorted(self.checks, key=lambda check: check.score)]


def _value(check: Check) -> str:
    if check.name == "faces":
        return str(check.value)
    if check.name == "size":
        return _("{count} pixels").format(count=check.value)
    if check.name == "exact":
        return f"± {number(10 * float(check.value), 0)} mm" if float(check.value) < 50 else "?"
    return {GOOD: _("good"), FAIR: _("poor"), BAD: _("bad")}[check.level] if check.name != "cube" else _("No cube")


class Advice(NamedTuple):
    """What a set of photos is good for, and what would make it better."""
    level: str
    title: str
    tips: Tuple[str, ...]


def _spread(eyes: Sequence[Dict[str, Tuple[float, ...]]]) -> Optional[float]:
    """The widest angle between two views of the same cube, in degrees; None when no cube is in two photos."""
    widest = None
    for i, first in enumerate(eyes):
        for second in eyes[i + 1:]:
            for a, b in ((first[name], second[name]) for name in first.keys() & second.keys()):
                size = math.hypot(*a) * math.hypot(*b)
                if size:
                    angle = math.degrees(math.acos(max(-1., min(1., sum(p * q for p, q in zip(a, b)) / size))))
                    widest = angle if widest is None else max(widest, angle)
    return widest


def advice(found: Sequence) -> Optional[Advice]:
    """For photos, each as detect.Found tells of it (its `quality` and `eyes`), or None for one that could not be
    examined. None when there is nothing to say. Single photos are told by the colour of their grade, which each one shows."""
    known = [one for one in found if one and one.quality]
    if not known:
        return None
    measured = [one for one in known if one.quality.use and one.eyes]
    without = [one for one in known if not one.eyes]
    weak = [one for one in known if one.eyes and not one.quality.use]
    poor = [one for one in measured if one.quality.level == FAIR]
    tips: List[str] = []
    if not measured:
        if not weak:
            return Advice(BAD, _("No photo shows the cube"), (_TIPS["cube"],))
        level, title = BAD, _("No photo is good enough to measure in")
    elif len(measured) == 1:
        level, title = FAIR, _("One photo to measure in")
        tips.append(_("It is enough for what lies in the plane of a side of the cube, like the floor it stands on. For heights, depths and models "
                      "add a photo from another side, about a quarter of the way around."))
    else:
        spread = _spread([one.eyes for one in measured])
        level, title = GOOD, _("Photos to measure in: {count}").format(count=len(measured))
        if spread is None:
            level, title = FAIR, _("The photos do not show the same cube")
            tips.append(_("A cube that stays where it is and is in every photo ties the photos together most reliably."))
        elif spread < APART:
            level, title = FAIR, _("The photos are taken from almost the same place")
            tips.append(_("Depths show only when the views differ. Take one more from the side, about a quarter of the way around what you measure."))
        elif spread < WIDE:
            tips.append(_("A wider turn around what you measure, up to a quarter circle, would make depths more exact."))
        else:
            tips.append(_("They show the cube from different sides, so what two of them show can be measured anywhere."))
    if weak:
        tips.append(_("Photos with a red grade ({count}) are too bad to measure in. {tip}").format(count=len(weak), tip=weak[0].quality.rows()[0].tip))
    if poor:
        tips.append(_("Photos with an orange grade ({count}) may make the results less exact. {tip}").format(count=len(poor), tip=poor[0].quality.rows()[0].tip))
    if without and measured:
        tips.append(_("Photos without the cube ({count}) are only for looking.").format(count=len(without)))
    return Advice(level, title, tuple(tips))
