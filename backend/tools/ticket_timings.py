"""The timings of a ticket's P/L grid and evaluation (PRF-01), for ``tools/timings.py grid``.

PRF-01: a P/L grid for a four-leg ticket (200 prices, 60 dates) is computed in under 50 ms of
server time. The grid and the evaluation of a ticket run on the event loop, so PRF-05's 50 ms
bound holds for them too. This runs the backend's own parts, the composition of
``s3t.system.backend`` with the chain, the surface and the ticket service, on the fake broker: no
call leaves the machine. It measures:

- **the grid of PRF-01:** an iron condor of SPY, 200 prices by 60 dates, by the service's own
  call, the gathering of the legs' marks included (``TicketService.grid_timings``); the pricing
  core's call alone on the same legs; and the route through the guard, with the answer made into
  JSON, as a browser gets it but for the network.
- **the largest grid a request may ask:** the most legs of the configuration, with as many
  prices and dates as its bound on the values of a grid lets them have, against the 50 ms of
  PRF-05.
- **the strikes among the prices** (WP-1.7R, part 2): the grid of PRF-01 asked with them, and
  the grid that gains the most by them: the most legs, each on a strike of its own, over the 61
  dates that the page asks, with as many prices as the bound lets them have, without the
  strikes and with them. They come on top of the bound, one price a leg at the most.
- **the evaluation** that is made again when a quote of a leg changes, while the synthetic market
  moves: of the condor (one expiration: a broken line) and of a calendar (two expirations: the
  payoff is scanned), with the lag of a 10 ms timer beside it.
- **the market-implied numbers** (WP-1.4, part 2): what they add to one evaluation, the same
  ticket on the same context evaluated without them and with them, for the condor, the largest
  ticket and the calendar; and the probability below a price over the grid's prices and dates
  (PRB-15), from the market-implied model and from the platform model.

``sized`` (``tools/timings.py sized``; WP-1.7R, part 1a) times one evaluation by the size of the
ticket: the iron condor at 1, 100 and 1,000 units, and at 300 units with a held short put of
1,000 contracts beside it, each on the context of the shown condor. The margin's pairing was
once made per contract and grew with the cube of the count, so every call runs under a cap of
wall time, and a call that takes a second or more is made once.

Nothing here keeps a price: the output is times, sizes and counts.
"""

import asyncio
import signal
import tempfile
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import numpy as np

from s3t.analysis import ticket as ticket_module
from s3t.analysis.surface import spot_of
from s3t.analysis.ticket import (
    BelowRequest,
    Body,
    Evaluation,
    GridRequest,
    Leg,
    Ticket,
    evaluate,
)
from s3t.analysis.tickets import TicketView
from s3t.api.app import create_app
from s3t.config import Config
from s3t.pricing.payoff import pnl_grid
from s3t.system.backend import Backend, open_backend
from s3t.system.login import set_password
from surface_timings import Lag, fake_config

type Show = Callable[[str, list[float], str], None]

PRICES, DATES = 200, 60
"""The grid of PRF-01."""
SIZES = ((1, 0), (100, 0), (1000, 0), (300, 1000))
"""For ``sized``: the units of the iron condor, and the contracts of a held short put beside it.
1,000 contracts a leg is the most a ticket allows."""
FILL_LIMIT_S = 300.0
PASSWORD = "only for the timing tool"
_NY = ZoneInfo("America/New_York")


async def _near(backend: Backend, symbol: str, days: int, root: str, *offsets: int):
    """The key of the first expiration that far ahead and its strikes at these steps from the
    money."""
    chain = await backend.instruments.chain(symbol)
    today = backend.market.now().astimezone(_NY).date()
    e = next(
        e for e in chain.expirations if e.root == root and (e.expiration_date - today).days >= days
    )
    spot = np.median(e.strikes)  # the synthetic chains are listed around the money
    security = await backend.instruments.security(symbol)
    for _ in range(100):
        found = spot_of(backend.market, security)[0]
        if found == found:
            spot = found
            break
        await asyncio.sleep(0.1)
    at = min(range(len(e.strikes)), key=lambda i: abs(e.strikes[i] - spot))
    key = f"{e.root}:{e.expiration_date.isoformat()}"
    return key, [e.strikes[min(max(at + o, 0), len(e.strikes) - 1)] for o in offsets]


async def _valued(view: TicketView, what: str) -> Evaluation:
    """The ticket's evaluation once every leg has its own IV and the payoff is there."""
    deadline = time.monotonic() + FILL_LIMIT_S
    await view.ready()
    while True:
        found = view.snapshot()
        legs = found.legs
        if found.payoff is not None and all(m.leg.stock or m.iv_source == "own" for m in legs):
            return found
        if time.monotonic() > deadline:
            raise SystemExit(f"{what} was not valued within {FILL_LIMIT_S:.0f} s")
        await asyncio.sleep(0.2)


async def _condor(backend: Backend) -> Ticket:
    key, (p1, p2, c1, c2) = await _near(backend, "SPY", 20, "SPY", -6, -4, 4, 6)
    legs = (
        Leg(1, key, p1, "put"),
        Leg(-1, key, p2, "put"),
        Leg(-1, key, c1, "call"),
        Leg(1, key, c2, "call"),
    )
    return await backend.tickets.create("SPY", Body(legs))


async def _calendar(backend: Backend) -> Ticket:
    near, (strike,) = await _near(backend, "SPX", 14, "SPXW", 0)
    far, _ = await _near(backend, "SPX", 40, "SPXW", 0)
    legs = (Leg(-1, near, strike, "call"), Leg(1, far, strike, "call"))
    return await backend.tickets.create("SPX", Body(legs))


async def _largest(backend: Backend, most: int) -> Ticket:
    """As many legs as a ticket may have, over two expirations of SPY."""
    half = most // 2
    steps = [o for o in range(-half, half + 1) if o][:half]
    near, strikes = await _near(backend, "SPY", 20, "SPY", *steps)
    far, _ = await _near(backend, "SPY", 45, "SPY", 0)
    legs = [
        Leg(1 if i % 2 else -1, key, strike, "put" if step < 0 else "call")
        for key in (near, far)
        for i, (step, strike) in enumerate(zip(steps, strikes, strict=True))
    ]
    return await backend.tickets.create("SPY", Body(tuple(legs[:most])))


async def _apart(backend: Backend, most: int) -> Ticket:
    """As many legs as a ticket may have, each on a strike of its own, in one expiration of
    SPY: the ticket whose grid gains the most prices by its strikes."""
    half = most // 2
    steps = [o for o in range(-half, half + 1) if o][:most]
    key, strikes = await _near(backend, "SPY", 20, "SPY", *steps)
    assert len(set(strikes)) == len(steps), "the synthetic chain has too few strikes"
    legs = [
        Leg(1 if i % 2 else -1, key, strike, "put" if step < 0 else "call")
        for i, (step, strike) in enumerate(zip(steps, strikes, strict=True))
    ]
    return await backend.tickets.create("SPY", Body(tuple(legs)))


async def _service(backend: Backend, ticket: Ticket, request: GridRequest, runs: int, show: Show):
    """The service's own call, repeated: what PRF-01 asks."""
    tickets = backend.tickets
    tickets.grid_timings.clear()
    for _ in range(runs):
        await tickets.grid(ticket.id, request)
        await asyncio.sleep(0)
    cells = tickets.grid_timings[0][0]
    wall = [w * 1000 for _, w, _ in tickets.grid_timings]
    cpu = [c * 1000 for _, _, c in tickets.grid_timings]
    legs = len(ticket.body.legs)
    what = f"{legs} legs, {request.prices} prices, {request.dates} dates ({cells:,} values)"
    if request.strikes:
        added = cells // (legs * request.dates) - request.prices
        what = (
            f"{legs} legs, {request.prices} prices and {added} strikes among them, "
            f"{request.dates} dates ({cells:,} values)"
        )
    show(f"the grid by the service, {what}, wall", wall, "ms")
    show("  its CPU", cpu, "ms")


async def _core(
    backend: Backend, view: TicketView, request: GridRequest, runs: int, show: Show
) -> None:
    """The pricing core's call alone, on the arrays the service would make."""
    shown = view._shown
    context = backend.tickets._context(shown)
    marks = ticket_module._marks(shown.ticket, context)
    legs, carry, kept = ticket_module._arrays(marks, context, model=True)
    first = ticket_module._first(marks, kept, context)
    assert first is not None
    times = np.linspace(0.0, first.tau, request.dates)
    prices = np.linspace(request.low, request.high, request.prices)
    wall, cpu = [], []
    for _ in range(runs):
        started, used = time.perf_counter(), time.thread_time()
        pnl_grid(legs, carry, times, prices, 0.0, 0.0)
        wall.append((time.perf_counter() - started) * 1000)
        cpu.append((time.thread_time() - used) * 1000)
        await asyncio.sleep(0)  # as the service's calls come: one at a time, the loop between
    show("  of it the pricing core's call alone, wall", wall, "ms")
    show("    its CPU", cpu, "ms")


async def _route(backend: Backend, ticket: Ticket, request: GridRequest, runs: int, show: Show):
    """The route through the guard, the answer made into JSON: a browser's request but for the
    network."""
    server = backend.config.server
    origin = f"http://{server.listen_address}:{server.port}"
    await set_password(backend.store, PASSWORD)
    transport = httpx.ASGITransport(create_app(backend))
    body = {
        "low": request.low,
        "high": request.high,
        "prices": request.prices,
        "dates": request.dates,
    }
    wall, size = [], 0
    async with httpx.AsyncClient(
        transport=transport, base_url=origin, headers={"origin": origin}
    ) as http:
        answer = await http.post("/api/login", json={"password": PASSWORD})
        assert answer.status_code == 200, answer.text
        for _ in range(runs):
            started = time.perf_counter()
            answer = await http.post(f"/api/tickets/{ticket.id}/grid", json=body)
            wall.append((time.perf_counter() - started) * 1000)
            assert answer.status_code == 200, answer.text
            size = len(answer.content)
    show("the same grid by its route, answer as JSON, wall", wall, "ms")
    print(f"  the answer is {size:,} bytes of JSON")


async def _numbers(backend: Backend, view: Any, what: str, runs: int, show: Show) -> None:
    """What the market-implied numbers add to one evaluation on the event loop (WP-1.4, part 2;
    PRF-05): the same ticket on the same context, evaluated without them and with them."""
    tickets = backend.tickets
    shown = view._shown  # the tool looks inside, as its neighbours do
    for _ in range(600):  # the surface's first fit: until then the numbers say why they are not
        found = shown.evaluation
        if found is not None and any(
            p.model == "market_implied" and p.value is not None for p in found.probabilities
        ):
            break
        await asyncio.sleep(0.1)
    context = tickets._context(shown)
    tail = backend.config.implied.tail
    with_them = evaluate(shown.ticket, context, tickets._margin, implied=tail)
    mine = [p for p in with_them.probabilities if p.model == "market_implied"]
    valued = sum(p.value is not None for p in mine)
    plain, more, cpu = [], [], []
    for _ in range(runs):
        started = time.perf_counter()
        evaluate(shown.ticket, context, tickets._margin)
        middle, used = time.perf_counter(), time.thread_time()
        evaluate(shown.ticket, context, tickets._margin, implied=tail)
        plain.append((middle - started) * 1000)
        more.append((time.perf_counter() - middle) * 1000)
        cpu.append((time.thread_time() - used) * 1000)
        await asyncio.sleep(0)
    print(f"{what}: {len(mine)} market-implied numbers, {valued} with a value")
    show("  an evaluation without them, wall", plain, "ms")
    show("  the same with them, wall", more, "ms")
    show("    its CPU", cpu, "ms")
    show("  what they add", [b - a for a, b in zip(plain, more, strict=True)], "ms")


async def _below(backend: Backend, ticket: Ticket, request: GridRequest, runs: int, show: Show):
    """The probability below a price over the prices and dates of the grid (PRB-15), by the
    service, on the event loop."""
    tickets = backend.tickets
    tickets.below_timings.clear()
    asked = BelowRequest(request.low, request.high, request.prices, request.dates)
    found = await tickets.below(ticket.id, asked)
    for _ in range(runs - 1):
        found = await tickets.below(ticket.id, asked)
        await asyncio.sleep(0)
    valued = sum(c.values is not None for c in found.columns)
    wall = [w * 1000 for _, w, _ in tickets.below_timings]
    print(
        f"below a price: {len(found.prices)} prices by {len(found.columns)} dates, {valued} valued"
    )
    show("  by the service, wall", wall, "ms")
    show("    its CPU", [c * 1000 for _, _, c in tickets.below_timings], "ms")
    platform = BelowRequest(
        request.low, request.high, request.prices, 1, None, "tastytrade_replica"
    )
    tickets.below_timings.clear()
    for _ in range(max(runs // 5, 5)):
        await tickets.below(ticket.id, platform)
    wall = [w * 1000 for _, w, _ in tickets.below_timings]
    show("  the platform model at the expiration, wall", wall, "ms")


async def _evaluations(backend: Backend, what: str, seconds: float, show: Show) -> None:
    tickets = backend.tickets
    tickets.evaluate_timings.clear()
    async with Lag() as lag:
        await asyncio.sleep(seconds)
    show(f"an evaluation of {what}, wall", [w * 1000 for w, _ in tickets.evaluate_timings], "ms")
    show("  its CPU", [c * 1000 for _, c in tickets.evaluate_timings], "ms")
    show("  the lag of a 10 ms timer beside it", lag.ms, "ms")


async def grid(own: Config | None, runs: int, seconds: float, show: Show) -> int:
    with tempfile.TemporaryDirectory(prefix="s3t-timings-") as directory:
        config = fake_config(Path(directory), own)
        if own is not None:
            config = config.model_copy(update={"ticket": own.ticket})
        async with open_backend(config) as backend:
            tickets = backend.tickets
            await asyncio.sleep(2)  # the stream is up and the first prices are there
            condor = await _condor(backend)
            view = await tickets.open(condor.id)
            found = await _valued(view, "the iron condor")
            spot = found.spot
            request = GridRequest(round(spot * 0.8, 2), round(spot * 1.2, 2), PRICES, DATES)
            print(f"an iron condor of SPY on the synthetic market, moving; {runs} runs each")
            async with Lag() as lag:
                await _service(backend, condor, request, runs, show)
                await _core(backend, view, request, runs, show)
                await _route(backend, condor, request, runs, show)
            show("the lag of a 10 ms timer while the grids ran", lag.ms, "ms")
            # The same grid with its strikes among the prices (WP-1.7R, part 2).
            await _service(backend, condor, replace(request, strikes=True), runs, show)
            async with Lag() as lag:
                await _numbers(backend, view, "an iron condor", runs, show)
                await _below(backend, condor, request, runs, show)
            show("the lag of a 10 ms timer while these ran", lag.ms, "ms")

            # The largest grid a request may ask for.
            limits = config.ticket
            largest = await _largest(backend, limits.most_legs)
            wide = await tickets.open(largest.id)
            await _valued(wide, "the largest ticket")
            legs = len(largest.body.legs)
            dates = min(limits.grid_dates, limits.grid_values // (legs * PRICES))
            most = GridRequest(request.low, request.high, PRICES, dates)
            await _service(backend, largest, most, max(runs // 5, 5), show)
            await _numbers(backend, wide, f"the largest ticket ({legs} legs)", runs, show)

            wide.close()

            # The grid that gains the most by its strikes: as the page asks it, 61 dates.
            apart = await _apart(backend, limits.most_legs)
            spread = await tickets.open(apart.id)
            await _valued(spread, "the ticket with a strike a leg")
            legs = len(apart.body.legs)
            prices = min(limits.grid_prices, limits.grid_values // (legs * 61))
            asked = GridRequest(request.low, request.high, prices, 61)
            await _service(backend, apart, asked, max(runs // 5, 5), show)
            await _service(backend, apart, replace(asked, strikes=True), max(runs // 5, 5), show)
            spread.close()

            # The evaluation, made again as the market moves: one ticket shown at a time.
            await _evaluations(backend, "an iron condor", seconds / 2, show)
            view.close()
            calendar = await _calendar(backend)
            later = await tickets.open(calendar.id)
            await _valued(later, "the calendar")
            await _numbers(backend, later, "a calendar of SPX", runs, show)
            await _evaluations(backend, "a calendar of SPX", seconds / 2, show)
            later.close()
            status = tickets.status()
            print(f"evaluations that failed: {status.errors}")
    return 0


class _OverTheCap(Exception):
    pass


def _capped(cap: float, call: Callable[[], object]) -> float | None:
    """The wall time of one call in seconds; None when it was stopped at the cap. The stop is the
    main thread's alarm, which a loop of Python takes between two steps (Unix)."""

    def stop(*_: object) -> None:
        raise _OverTheCap

    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, cap)
    started = time.perf_counter()
    try:
        call()
        return time.perf_counter() - started
    except _OverTheCap:
        return None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0.0)
        signal.signal(signal.SIGALRM, before)


async def sized(own: Config | None, runs: int, cap: float, show: Show) -> int:
    """One evaluation by the size of the ticket (the module's header)."""
    with tempfile.TemporaryDirectory(prefix="s3t-timings-") as directory:
        config = fake_config(Path(directory), own)
        if own is not None:
            config = config.model_copy(update={"ticket": own.ticket})
        async with open_backend(config) as backend:
            tickets = backend.tickets
            await asyncio.sleep(2)  # the stream is up and the first prices are there
            condor = await _condor(backend)
            view = await tickets.open(condor.id)
            await _valued(view, "the iron condor")
            shown = view._shown  # the tool looks inside, as its neighbours do
            for _ in range(600):  # the surface's first fit, for the market-implied numbers
                found = shown.evaluation
                if found is not None and any(
                    p.model == "market_implied" and p.value is not None for p in found.probabilities
                ):
                    break
                await asyncio.sleep(0.1)
            context = tickets._context(shown)
            tail = backend.config.implied.tail
            print(
                "an evaluation of an iron condor of SPY by its size, with the market-implied "
                f"numbers, on one context of the synthetic market; a cap of {cap:.0f} s a call"
            )
            for units, held in SIZES:
                legs = tuple(
                    replace(leg, quantity=leg.quantity * units) for leg in condor.body.legs
                )
                quotes = context.quotes
                what = f"{units:,} unit" + ("s" if units > 1 else "")
                if held:
                    short = legs[1]  # the short put: the held leg is of its contract
                    legs += (
                        Leg(
                            -held, short.expiration, short.strike, short.right, held=True, cost=1.0
                        ),
                    )
                    quotes += (quotes[1],)
                    what += f" and a held short put of {held:,}"
                ticket = replace(condor, body=Body(legs))
                market = replace(context, quotes=quotes)

                def call(ticket: Ticket = ticket, market: Any = market) -> object:
                    return evaluate(ticket, market, tickets._margin, implied=tail)

                first = _capped(cap, call)
                if first is None:
                    print(f"{what}: over the cap, stopped after {cap:.0f} s")
                    continue
                if first >= 1.0:
                    print(f"{what}: {first:.1f} s, one call")
                    continue
                wall = [first * 1000]
                for _ in range(runs - 1):
                    again = _capped(cap, call)
                    assert again is not None
                    wall.append(again * 1000)
                    await asyncio.sleep(0)
                show(f"{what}, wall", wall, "ms")
            view.close()
    return 0
