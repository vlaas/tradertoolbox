"""The released pairs that the connection still holds (SUB-04). Pure.

Decided 2026-12-02 (owner; requirements, section 3, "The subscription demand by need", items 6,
8 and 9) and 2026-12-03 with the plan of WP-1.4D, part 1:

- **The feed holds them, not each service.** A pair that left every demand stays subscribed for
  ``hold_s`` seconds. Asked for again in that time it costs no subscription change, and the
  market state has its value, the newest: the connection went on delivering it.
- **They have a bound,** ``most``. The time alone would not bound them when things move fast.
- **They have no claim on the budget.** They take what the grant leaves over, so no consumer of
  any class is cut while one of them is held.
- **The order in which they go:** the oldest release first. Inside one release the least
  important first, the mirror of the budget's rule: the lowest class, the consumer registered
  last, the end of its order. Of an underlying that is larger than the bound, what was asked
  for first stays.

It is called "released" in code and in the reports: "pool" is the process pool there.
"""

from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass

from s3t.broker.interface import EventType, Sub


@dataclass(frozen=True)
class ReleasedUse:
    """The released pairs that the connection still holds (SUB-04, SUB-07)."""

    pairs: int
    bound: int
    hold_s: float
    """Seconds a released pair is held. 0, or a bound of 0: nothing is held."""
    taken_again: int
    """Pairs that a consumer asked for again while they were held, since the start. Each saved
    a removal and an addition."""
    aged: int
    """Pairs that went because they were older than the hold."""
    over_bound: int
    for_budget: int
    """Pairs that went because the grant needed their room."""
    dropped: int
    """Pairs that a lost session took with it, or that were not held for certain any more."""


class Released:
    """The pairs, the oldest first. The caller gives the time: seconds of a monotonic clock."""

    def __init__(self, hold_s: float, most: int) -> None:
        self.hold_s, self.most = hold_s, most
        self._at: dict[Sub, float] = {}
        self._candles = 0
        self.taken_again = self.aged = self.over_bound = self.for_budget = self.dropped = 0

    @property
    def on(self) -> bool:
        return self.hold_s > 0 and self.most > 0

    def __len__(self) -> int:
        return len(self._at)

    def __contains__(self, sub: object) -> bool:
        return sub in self._at

    def __iter__(self) -> Iterator[Sub]:
        return iter(self._at)

    def add(self, subs: Collection[Sub], now: float) -> None:
        """Pairs released now, the most important first. They go behind the ones held already,
        the least important of them first: that is the order in which they are given up."""
        if not self.on:
            return
        for sub in reversed(tuple(subs)):
            if self._at.pop(sub, None) is None:
                self._candles += sub.event is EventType.CANDLE
            self._at[sub] = now

    def take(self, subs: Iterable[Sub]) -> int:
        """These pairs are asked for again. Returns how many of them were held."""
        taken = self._remove(subs)
        self.taken_again += taken
        return taken

    def drop(self, subs: Iterable[Sub]) -> int:
        """These pairs are not held for certain any more."""
        dropped = self._remove(subs)
        self.dropped += dropped
        return dropped

    def clear(self) -> None:
        """The session is gone, and all it held with it."""
        self.dropped += len(self._at)
        self._at.clear()
        self._candles = 0

    def due(self) -> float | None:
        """The time at which the oldest pair is older than the hold; None when none is held."""
        for at in self._at.values():
            return at + self.hold_s
        return None

    def trim(self, now: float, room: int, candle_room: int) -> list[Sub]:
        """The pairs that go now, in the order in which they go: the ones older than the hold,
        then the oldest over the bound, then the oldest that the grant needs the room of.
        ``room`` and ``candle_room`` are what the grant leaves of the budget."""
        gone: list[Sub] = []
        for sub, at in self._at.items():
            if at + self.hold_s > now:  # the same sum as in `due`, so that the two agree
                break
            gone.append(sub)
        self.aged += len(gone)
        over = len(self._at) - len(gone) - max(self.most, 0)
        if over > 0:
            gone += self._oldest(over, skip=len(gone))
            self.over_bound += over
        short = len(self._at) - len(gone) - max(room, 0)
        if short > 0:
            gone += self._oldest(short, skip=len(gone))
            self.for_budget += short
        self._remove(gone)
        short = self._candles - max(candle_room, 0)
        if short > 0:
            candles = [sub for sub in self._at if sub.event is EventType.CANDLE][:short]
            self._remove(candles)
            self.for_budget += short
            gone += candles
        return gone

    def use(self) -> ReleasedUse:
        return ReleasedUse(
            pairs=len(self._at),
            bound=self.most,
            hold_s=self.hold_s,
            taken_again=self.taken_again,
            aged=self.aged,
            over_bound=self.over_bound,
            for_budget=self.for_budget,
            dropped=self.dropped,
        )

    def _oldest(self, count: int, *, skip: int) -> list[Sub]:
        found: list[Sub] = []
        for n, sub in enumerate(self._at):
            if n >= skip + count:
                break
            if n >= skip:
                found.append(sub)
        return found

    def _remove(self, subs: Iterable[Sub]) -> int:
        removed = 0
        for sub in subs:
            if self._at.pop(sub, None) is not None:
                removed += 1
                self._candles -= sub.event is EventType.CANDLE
        return removed
