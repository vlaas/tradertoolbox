"""What some cases ask of the broker, and how long a ticket waits for its first market-implied
number (WP-1.4D), for ``tools/timings.py demand``.

The demand follows the need since WP-1.4D: a pair is subscribed when something shown or computed
now needs it (requirements, section 3, "The subscription demand by need"). This counts the cases
of that block again, each in a backend of its own on the fake broker, with the real clock and
the real process pool: no call leaves the machine. The composition is the backend's own
(``s3t.system.backend``), and each case asks through the calls a page or a ticket uses:

- **a chain window** of SPY, the default 20 strikes each side of the money;
- **a ticket of four legs** (an iron condor of SPY) **with that window** open and settled before:
  the wait from the opening of the ticket to its first market-implied POP, then the pairs;
- **the same ticket with nothing open**;
- **the expiration list** of SPY with every row in view, and one expiration in use, then eight;
- **a closed list** of SPX: the rows of the list in view, as many as a view may hold, no window.

Per case: the pairs granted, by consumer; the pairs at the fake server; the subscription changes
the server got until the demand stood; and the seconds until it stood. The demand stands when
the feed has nothing to send and nothing resting, and no surface fills, for three seconds: the
seconds are counted to the start of those three.

The wait for the first number is taken ``runs`` times, each in a fresh backend. What the ticket
says of the number before it has a value is printed once: it has to be a reason, never a value
from a smile that is not whole. Of each wait, the part after the fit was back from its worker
is printed too (WP-1.5R): the review of 2026-12-05 found 1.5 s there on a moving market and
4.6 s on a closed one, because the chain took a fit at its next flush or timer.

**The wait of a newly chosen date** (WP-1.7R, part 1b): the same ticket shown and settled, then
the probability below a price is asked at a date before its expiration, between two expirations
that nothing uses yet (the selected date of the payoff panel). The question is asked every
``DATE_STEP_S`` until the date's column has its values; the seconds are counted from the first
question. It is first asked ``DATE_AFTER_FIT_S`` after a fit of the surface's timer, as a person
would at any moment between two turns: the review of 2026-12-14 found that the look which the
question wakes then fitted before the new quotes had come, and that the column waited for the
turn after that fit, 30 s. (Asked within 2 s of a fit, the look fits nothing and the fault did
not show: 1.66 s in three runs.)

``--closed`` takes the two waits of the first number alone, on a synthetic market that does not
move: it starts on a Friday at 17:00 in New York.

Nothing here keeps a price: the output is counts and seconds.
"""

import asyncio
import re
import tempfile
import time
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from s3t.analysis.chain import Asked, Window
from s3t.analysis.ticket import BelowRequest, Body, Leg, Ticket
from s3t.broker.fake.broker import FakeBroker
from s3t.config import Config
from s3t.system.backend import Backend, open_backend
from surface_timings import fake_config
from ticket_timings import _near  # pyright: ignore[reportPrivateUsage]

type Show = Callable[[str, list[float], str], None]

STAND_S = 3.0
"""The demand stands when nothing of it moved for this long."""
LIMIT_S = 300.0
STEP_S = 0.1
IN_USE_FROM_DAYS = 7
"""The expirations put in use for the list's cases start this many days ahead."""
_COUNTS = re.compile(r"\(\d+ of \d+\)")
DATE_STEP_S = 0.1
"""The question about a date is asked again this often until its column has its values."""
DATE_AFTER_FIT_S = 5.0
"""The first question about a date comes this long after a fit of the surface's timer."""
DATES, DATE_SHOWN = 5, 2
"""The date that is asked: the third of five instants from now to the expiration, half way."""


@dataclass(frozen=True)
class Count:
    case: str
    granted: int
    by_consumer: dict[str, int]
    at_server: int
    changes: int
    seconds: float

    def line(self) -> str:
        parts = ", ".join(f"{name} {n}" for name, n in sorted(self.by_consumer.items()))
        return (
            f"{self.case:58} pairs {self.granted:5d} ({parts})  at the server {self.at_server:5d}"
            f"  changes {self.changes:5d}  stood after {self.seconds:5.1f} s"
        )


def _fake(backend: Backend) -> FakeBroker:
    broker = backend.broker
    if not isinstance(broker, FakeBroker):
        raise SystemExit("the demand is counted on the fake broker only")
    return broker


def _moving(backend: Backend) -> bool:
    feed = backend.feed.status()
    if feed.pending or feed.resting or feed.changing or feed.stream.phase != "connected":
        return True
    return any(w.filling for w in backend.surface.status().watched)


async def stand(backend: Backend, started: float) -> float:
    """Wait until the demand stands. Returns the seconds from ``started`` to the moment from
    which nothing moved."""
    quiet_since: float | None = None
    seen = (-1, -1)
    while True:
        now = time.monotonic()
        figures = (backend.feed.status().granted, _fake(backend).dxlink.accepted_changes)
        if _moving(backend) or figures != seen:
            quiet_since, seen = None, figures
        elif quiet_since is None:
            quiet_since = now
        elif now - quiet_since >= STAND_S:
            return quiet_since - started
        if now - started > LIMIT_S:
            raise SystemExit(f"the demand did not stand within {LIMIT_S:.0f} s")
        await asyncio.sleep(STEP_S)


def count(backend: Backend, case: str, seconds: float) -> Count:
    feed = backend.feed.status()
    server = _fake(backend).dxlink
    return Count(
        case=case,
        granted=feed.granted,
        by_consumer={c.name: c.granted for c in feed.consumers},
        at_server=len(server.subscriptions()),
        changes=server.accepted_changes,
        seconds=seconds,
    )


CLOSED_AT = datetime(2026, 11, 20, 22, 0, tzinfo=UTC)
"""Friday 17:00 in New York: the synthetic market does not move outside the regular session."""
_start: datetime | None = None
"""Where the synthetic market of the next backends starts, when not at its usual moment."""


@asynccontextmanager
async def _backend(own: Config | None):
    with tempfile.TemporaryDirectory(prefix="s3t-timings-") as directory:
        config = fake_config(Path(directory), own)
        if _start is not None:
            broker = config.broker.model_copy(update={"fake_start": _start})
            config = config.model_copy(update={"broker": broker})
        if own is not None:
            sections = {"chain": own.chain, "subscriptions": own.subscriptions}
            config = config.model_copy(update={**sections, "ticket": own.ticket})
        async with open_backend(config) as backend:
            await asyncio.sleep(2)  # the stream is up and the first prices are there
            yield backend


async def _condor(backend: Backend) -> tuple[str, Ticket]:
    key, (p1, p2, c1, c2) = await _near(backend, "SPY", 20, "SPY", -6, -4, 4, 6)
    legs = (
        Leg(1, key, p1, "put"),
        Leg(-1, key, p2, "put"),
        Leg(-1, key, c1, "call"),
        Leg(1, key, c2, "call"),
    )
    return key, await backend.tickets.create("SPY", Body(legs))


def _after_fit(backend: Backend, symbol: str) -> float:
    """Seconds, on the clock of the data, from the moment the fit that the chain holds was back
    from its worker until now: what a number waited for after its smile was there."""
    book = backend.chain._books.get(symbol)  # type: ignore[attr-defined]  # a measuring tool
    fit = None if book is None else book.fit
    if fit is None:
        return float("nan")
    back = fit.at + timedelta(seconds=fit.gather_s + fit.took_s)
    return (backend.market.now() - back).total_seconds()


async def _first_number(backend: Backend, ticket: Ticket) -> tuple[float, list[str], float]:
    """Open the ticket and wait for its first market-implied POP. Returns the seconds, what
    the number said before it had a value, each reason once and with its counts left out, and
    the seconds of the wait that came after its fit was back. The view is left open: the caller
    counts with it."""
    started = time.monotonic()
    view = await backend.tickets.open(ticket.id)
    await view.ready()
    said: list[str] = []
    found = view.snapshot()
    while True:
        pop = next(
            (p for p in found.probabilities if p.model == "market_implied" and p.kind == "pop"),
            None,
        )
        if pop is not None and pop.value is not None:
            return time.monotonic() - started, said, _after_fit(backend, ticket.underlying)
        if pop is not None and pop.reason is not None:
            reason = _COUNTS.sub("(n of m)", pop.reason)
            if reason not in said:
                said.append(reason)
        if time.monotonic() - started > LIMIT_S:
            raise SystemExit(f"no market-implied POP within {LIMIT_S:.0f} s: {said}")
        found = await asyncio.wait_for(view.next(), LIMIT_S)


async def _keys(backend: Backend, symbol: str) -> list[tuple[str, int]]:
    """The keys of the listed expirations with their days ahead, in the broker's order."""
    chain = await backend.instruments.chain(symbol)
    today = backend.market.now().astimezone(ZoneInfo("America/New_York")).date()
    return [
        (f"{e.root}:{e.expiration_date.isoformat()}", (e.expiration_date - today).days)
        for e in chain.expirations
    ]


async def _window(own: Config | None) -> Count:
    async with _backend(own) as backend:
        key, _ = await _condor(backend)
        started = time.monotonic()
        view = backend.chain.open("SPY", Asked(windows=(Window(key),)))
        await view.ready()
        seconds = await stand(backend, started)
        found = count(backend, "a chain window of SPY, 20 strikes each side", seconds)
        view.close()
        return found


async def _ticket(own: Config | None, *, window: bool) -> tuple[float, list[str], Count, float]:
    async with _backend(own) as backend:
        key, ticket = await _condor(backend)
        view = None
        if window:
            view = backend.chain.open("SPY", Asked(windows=(Window(key),)))
            await view.ready()
            await stand(backend, time.monotonic())
        started = time.monotonic()
        wait, said, after = await _first_number(backend, ticket)
        seconds = await stand(backend, started)
        case = "a ticket of four legs of SPY" + (" with one chain window" if window else " alone")
        found = count(backend, case, seconds)
        if view is not None:
            view.close()
        return wait, said, found, after


async def _listed(own: Config | None, symbol: str, in_use: int, case: str) -> Count:
    async with _backend(own) as backend:
        keys = await _keys(backend, symbol)
        most = backend.config.chain.most_listed
        listed = tuple(key for key, _ in keys[:most])
        used = tuple(key for key, days in keys if days >= IN_USE_FROM_DAYS)[:in_use]
        started = time.monotonic()
        view = backend.chain.open(symbol, Asked(listed=listed, smiles=used))
        await view.ready()
        seconds = await stand(backend, started)
        text = f"{case}: {len(listed)} of {len(keys)} rows, {len(used)} in use"
        found = count(backend, text, seconds)
        view.close()
        return found


async def _new_date(own: Config | None) -> tuple[float, list[str]]:
    """The wait of a newly chosen date for its first probability, and what its column said until
    then. The ticket is shown and its demand stands; the first question comes between two turns
    of the surface's timer."""
    async with _backend(own) as backend:
        _, ticket = await _condor(backend)
        await _first_number(backend, ticket)
        await stand(backend, time.monotonic())
        watched = backend.surface.status().watched
        fits = next(w.fits for w in watched if w.underlying == ticket.underlying)
        began = time.monotonic()
        while True:  # the next fit of the timer
            watched = backend.surface.status().watched
            if next(w.fits for w in watched if w.underlying == ticket.underlying) > fits:
                break
            if time.monotonic() - began > LIMIT_S:
                raise SystemExit(f"no fit of the surface within {LIMIT_S:.0f} s")
            await asyncio.sleep(STEP_S)
        await asyncio.sleep(DATE_AFTER_FIT_S)
        spot = (await backend.tickets.evaluation(ticket.id)).spot
        request = BelowRequest(spot * 0.9, spot * 1.1, prices=5, dates=DATES, shown=DATE_SHOWN)
        said: list[str] = []
        started = time.monotonic()
        while True:
            column = (await backend.tickets.below(ticket.id, request)).columns[DATE_SHOWN]
            if column.values is not None:
                return time.monotonic() - started, said
            reason = _COUNTS.sub("(n of m)", column.reason or "no reason")
            if reason not in said:
                said.append(reason)
            if time.monotonic() - started > LIMIT_S:
                raise SystemExit(f"no probability at the date within {LIMIT_S:.0f} s: {said}")
            await asyncio.sleep(DATE_STEP_S)


async def _each(runs: int, work: Callable[[], Awaitable[tuple[float, list[str], Count, float]]]):
    waits: list[float] = []
    afters: list[float] = []
    said: list[str] = []
    last: Count | None = None
    for _ in range(runs):
        wait, reasons, last, after = await work()
        waits.append(wait)
        afters.append(after)
        said += [reason for reason in reasons if reason not in said]
    assert last is not None
    return waits, said, last, afters


async def demand(own: Config | None, runs: int, show: Show, *, closed: bool = False) -> int:
    global _start
    _start = CLOSED_AT if closed else None
    market = "that does not move (Friday 17:00 New York)" if closed else "that moves"
    print(f"the synthetic market {market}, the real clock and the real pool;")
    print("a backend of its own per case")
    counts = [] if closed else [await _window(own)]
    with_window, said_with, found, after_with = await _each(runs, lambda: _ticket(own, window=True))
    counts.append(found)
    alone, said_alone, found, after_alone = await _each(runs, lambda: _ticket(own, window=False))
    counts.append(found)
    if not closed:
        counts.append(await _listed(own, "SPY", 1, "the list of SPY"))
        counts.append(await _listed(own, "SPY", 8, "the list of SPY"))
        counts.append(await _listed(own, "SPX", 0, "a closed list of SPX"))
    dated: list[float] = []
    said_dated: list[str] = []
    if not closed:
        for _ in range(runs):
            wait, reasons = await _new_date(own)
            dated.append(wait)
            said_dated += [reason for reason in reasons if reason not in said_dated]
    for found in counts:
        print(found.line())
    show("first market-implied POP, a window open and settled", with_window, "s")
    show("  of it, after its fit was back from the worker", after_with, "s")
    show("first market-implied POP, nothing open", alone, "s")
    show("  of it, after its fit was back from the worker", after_alone, "s")
    for case, said in (("a window open", said_with), ("nothing open", said_alone)):
        print(f"until then, {case}, the number had no value and said:")
        for reason in said or ["nothing: it had its value in the first evaluation"]:
            print(f"  - {reason}")
    if not closed:
        show("first probability of a newly chosen date, the ticket shown and settled", dated, "s")
        print("until then the date's column had no values and said:")
        for reason in said_dated or ["nothing: it had its values at the first question"]:
            print(f"  - {reason}")
    return 0
