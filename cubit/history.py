"""Undo and redo for the tools over the photos. A tool tells its state as something that can be compared
and that it can go back to. No GTK here."""

from __future__ import annotations

from typing import Any, Dict, List, NamedTuple, Optional, Protocol, Sequence

MOST = 200  # steps


class Keeper(Protocol):
    def state(self) -> Any: ...
    def restore(self, state: Any) -> None: ...


class Step(NamedTuple):
    keeper: Keeper
    where: Any  # the photo in which it was done
    before: Any
    after: Any


class History:
    def __init__(self, keepers: Sequence[Keeper]):
        self._last: Dict[Keeper, Any] = {keeper: keeper.state() for keeper in keepers}
        self._done: List[Step] = []
        self._undone: List[Step] = []

    def note(self, where: Any) -> None:
        """What the user changed since the last time is one step."""
        for keeper, before in self._last.items():
            after = keeper.state()
            if after != before:
                self._done = [*self._done, Step(keeper, where, before, after)][-MOST:]
                self._undone = []
            self._last[keeper] = after

    def accept(self, keeper: Keeper) -> None:
        """What changed was not the user's doing."""
        self._last[keeper] = keeper.state()

    @property
    def can_undo(self) -> bool:
        return bool(self._done)

    @property
    def can_redo(self) -> bool:
        return bool(self._undone)

    def undo(self) -> Optional[Step]:
        return self._go(self._done, self._undone, "before")

    def redo(self) -> Optional[Step]:
        return self._go(self._undone, self._done, "after")

    def _go(self, steps: List[Step], others: List[Step], to: str) -> Optional[Step]:
        """The step it went over. Those that change nothing any more, as their model was deleted, are left out."""
        while steps:
            step = steps.pop()
            was = step.keeper.state()
            step.keeper.restore(getattr(step, to))
            self.accept(step.keeper)
            if self._last[step.keeper] != was:
                others.append(step)
                return step
        return None
