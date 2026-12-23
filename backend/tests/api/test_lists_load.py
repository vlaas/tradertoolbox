"""What the lists ask of the broker when many are shown at once (the review of 2026-12-23;
WP-1.8R): the metrics of a symbol are read once, whoever shows it, and one batch of a view at a
time. On the fake broker and the virtual clock, so every count is exact. Every symbol is made up."""

import asyncio
from typing import Any

import pytest

from .conftest import ApiRig
from .test_watchlists import made

pytestmark = pytest.mark.anyio


def metrics_requests(rig: ApiRig, since: int = 0) -> list[list[str]]:
    """The symbols of each metrics request since a place in the fake's record."""
    return [
        dict(r.query)["symbols"].split(",")
        for r in rig.fake.rest.requests[since:]
        if r.path == "/market-metrics"
    ]


async def shown(
    rig: ApiRig, lists: int, entries: int, windows: int, seconds: float
) -> tuple[list[list[str]], float]:
    """``lists`` lists of ``entries`` made-up symbols, each shown by ``windows`` windows at the
    same moment. Gives the metrics requests of ``seconds`` of the clock, and how long a chain
    waited that was asked one second after the lists."""
    await rig.log_in()
    ids: list[str] = []
    for n in range(lists):
        names = [{"symbol": f"X{n:02d}{e:03d}", "kind": "equity"} for e in range(entries)]
        ids.append((await made(rig, f"List {n}", names))["id"])
    await rig.pass_time(5.0)  # the limiter's burst is whole again
    before = len(rig.fake.rest.requests)
    for _ in range(windows):
        socket = await rig.socket()
        for list_id in ids:
            socket.subscribe(quotes={"list": list_id})
    await rig.pass_time(1.0)
    asked = rig.clock.monotonic()
    chain: asyncio.Future[Any] = asyncio.ensure_future(rig.backend.instruments.chain("SPY"))
    waited = float("nan")
    while rig.clock.monotonic() - asked < seconds - 1.0:
        await rig.pass_time(0.5)
        if chain.done() and waited != waited:
            chain.result()
            waited = rig.clock.monotonic() - asked
    if not chain.done():
        chain.cancel()
    return metrics_requests(rig, before), waited


async def test_three_windows_that_show_one_list_ask_its_metrics_once(rig: ApiRig) -> None:
    """The finding's own case. The limiter's burst is used up first: the request of the first
    window then waits, and the other two subscribe while it does. Without that wait the fake
    answers inside one step of the clock, and nothing shows."""
    await rig.log_in()
    names = ["SPY", "AAPL", "T"]
    one = await made(rig, "One", [{"symbol": name, "kind": "equity"} for name in names])
    await rig.pass_time(5.0)
    for _ in range(4):
        await rig.fake.search_symbols("T")
    before = len(rig.fake.rest.requests)
    for _ in range(3):
        socket = await rig.socket()
        socket.subscribe(quotes={"list": one["id"]})
    await rig.pass_time(20.0)
    assert metrics_requests(rig, before) == [names]
    assert rig.backend.metrics.status().reads_again == 0  # the health figure counts no double


async def test_three_lists_in_three_windows_ask_each_symbol_once(rig: ApiRig) -> None:
    requests, _ = await shown(rig, 3, 100, 3, 200.0)
    asked = [symbol for request in requests for symbol in request]
    assert len(requests) == 6 and len(asked) == len(set(asked)) == 300


async def test_fifty_lists_in_three_windows_ask_each_symbol_once(rig: ApiRig) -> None:
    """The large case of the review, 5,000 symbols shown three times. Before WP-1.8R, on this
    rig: 296 requests in 400 s with 14,800 symbols among them, and the chain waited 138.0 s.
    Now 100 requests, and the chain waited 74.0 s behind the lists' instruments and metrics
    (both figures of 2026-12-23, exact on the virtual clock; ``docs/measurements.md``). The wait
    is written down and not bounded here: nothing was decided for it."""
    requests, waited = await shown(rig, 50, 100, 3, 400.0)
    asked = [symbol for request in requests for symbol in request]
    assert len(requests) == 100 and len(asked) == len(set(asked)) == 5000
    assert waited == waited  # the chain was answered
