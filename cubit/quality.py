"""How good a photo is for measuring, as toolbox/measuring-cube/scripts/cube.py grades it: what the
grade means, what lowers it, and what to do better next time. No GTK."""

from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Tuple

from .i18n import _, number

GOOD, FAIR, BAD = "good", "fair", "bad"
FINE = 7  # from this grade on nothing has to be done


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
