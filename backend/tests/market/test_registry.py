"""The instruments read from the broker (MKT-01): once a day, one call at a time."""

import asyncio
from dataclasses import replace
from typing import Any

import pytest

from broker.conftest import MakeClient, client, make_client, secrets  # noqa: F401
from s3t.broker.fake.clock import FakeClock
from s3t.broker.fake.rest import FakeTastytrade
from s3t.broker.interface import BrokerUnavailable, NotFound
from s3t.broker.limits import Backoff
from s3t.broker.tastytrade.broker import Tastytrade
from s3t.market.registry import Instruments

pytestmark = pytest.mark.anyio


def reads(fake: FakeTastytrade, part: str) -> int:  # noqa: F811
    return sum(1 for r in fake.requests if part in r.path and r.status == 200)


async def test_each_document_is_read_once(client: Any, fake: FakeTastytrade) -> None:  # noqa: F811
    registry = Instruments(client)
    spy = await registry.security("SPY")
    assert (spy.symbol, spy.kind) == ("SPY", "etf") and await registry.security("SPY") is spy
    chain = await registry.chain("SPX")
    assert await registry.chain("SPX") is chain
    assert (await registry.future("/ESZ6")).root == "/ES"
    assert (await registry.futures_chain("/ES")).futures[0].symbol == "/ESZ6"
    assert reads(fake, "/equities/") == reads(fake, "/option-chains/SPX") == 1
    assert repr(registry) == "Instruments(4 held)"


async def test_requests_at_the_same_time_make_one_call(client: Any, fake: FakeTastytrade) -> None:  # noqa: F811
    registry = Instruments(client)
    chains = await asyncio.gather(*(registry.chain("AAPL") for _ in range(5)))
    assert all(c is chains[0] for c in chains) and reads(fake, "/option-chains/") == 1


async def test_a_caller_that_gives_up_does_not_end_the_call(
    client: Any,  # noqa: F811
    fake: FakeTastytrade,  # noqa: F811
) -> None:
    registry = Instruments(client)
    first = asyncio.create_task(registry.chain("AAPL"))
    second = asyncio.create_task(registry.chain("AAPL"))
    await asyncio.sleep(0)
    first.cancel()
    assert (await second).underlying == "AAPL" and first.cancelled()
    assert reads(fake, "/option-chains/") == 1


async def test_an_error_is_not_kept(make_client: MakeClient, fake: FakeTastytrade) -> None:  # noqa: F811
    registry = Instruments(make_client(backoff=Backoff(attempts=1)))
    with pytest.raises(NotFound):
        await registry.security("NOSUCH")
    fake.fail(1)
    with pytest.raises(BrokerUnavailable):
        await registry.security("SPY")
    assert (await registry.security("SPY")).symbol == "SPY"


async def test_an_error_is_not_kept_when_every_caller_gave_up(client: Any) -> None:  # noqa: F811
    """A view that is closed while its read is under way (WP-0.7). Before, the next one got the
    error of the read nobody waited for, without a request of its own."""
    answer, calls = asyncio.Event(), 0

    async def equity(symbol: str) -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            await answer.wait()  # the fake's own reads never wait, so none can be left early
            raise BrokerUnavailable("the first read")
        return await Tastytrade.equity(client, symbol)

    client.equity = equity
    registry = Instruments(client)
    left = asyncio.create_task(registry.security("SPY"))
    for _ in range(5):
        await asyncio.sleep(0)
    left.cancel()
    await asyncio.gather(left, return_exceptions=True)
    assert left.cancelled() and repr(registry) == "Instruments(1 held)"  # still under way
    answer.set()
    for _ in range(5):
        await asyncio.sleep(0)
    assert repr(registry) == "Instruments(0 held)"
    assert (await registry.security("SPY")).symbol == "SPY" and calls == 2


async def test_what_was_read_is_forgotten_on_the_next_day(
    client: Any,  # noqa: F811
    fake: FakeTastytrade,  # noqa: F811
    clock: FakeClock,  # noqa: F811
) -> None:
    """The day of New York: at 10:00 the next one is 14 hours away, in UTC nine. With an age
    limit of a day, so that the day alone decides."""
    registry = Instruments(client, chain_max_age=86_400.0)
    first = await registry.chain("SPY")
    clock.advance(13 * 3600)
    assert await registry.chain("SPY") is first
    clock.advance(2 * 3600)
    assert await registry.chain("SPY") is not first
    assert reads(fake, "/option-chains/SPY") == 2


# The review of 2026-11-28: a chain document was kept for the New York day from its first read.
# One read just after midnight, before the broker has the day's listings, stood for the day.


async def test_a_chain_document_is_read_again_after_its_age(
    client: Any,  # noqa: F811
    fake: FakeTastytrade,  # noqa: F811
    clock: FakeClock,  # noqa: F811
) -> None:
    registry = Instruments(client, chain_max_age=3600.0)
    first = await registry.chain("SPY")
    await registry.security("SPY")
    clock.advance(3600)
    assert registry.current("SPY", first) and await registry.chain("SPY") is first
    clock.advance(1)
    assert not registry.current("SPY", first)
    again = await registry.chain("SPY")
    assert reads(fake, "/option-chains/SPY") == 2
    # Nothing changed at the broker: the same record, so that no view is built anew for it.
    assert again is first and registry.current("SPY", first)
    # Only a chain has an age.
    await registry.security("SPY")
    assert reads(fake, "/instruments/equities/SPY") == 1
    assert not registry.current("AAPL", first)  # not the chain of that underlying


async def test_a_chain_document_that_changed_replaces_the_one_held(
    client: Any,  # noqa: F811
    clock: FakeClock,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = Instruments(client, chain_max_age=3600.0)
    first = await registry.chain("SPY")
    listed = replace(first, expirations=first.expirations[1:])

    async def changed(underlying: str) -> Any:
        return listed

    monkeypatch.setattr(client, "option_chain", changed)
    clock.advance(3601)
    assert await registry.chain("SPY") is listed
    assert registry.current("SPY", listed) and not registry.current("SPY", first)


async def test_a_chain_that_cannot_be_read_again_stays_and_is_tried_later(
    make_client: MakeClient,  # noqa: F811
    fake: FakeTastytrade,  # noqa: F811
    clock: FakeClock,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    registry = Instruments(make_client(backoff=Backoff(attempts=1)), chain_max_age=3600.0)

    def asked() -> int:
        return sum(1 for r in fake.requests if "/option-chains/SPY" in r.path)

    first = await registry.chain("SPY")
    await registry.security("SPY")  # a read that holds the access token fresh below
    clock.advance(3601)
    await registry.security("AAPL")
    fake.fail(1)
    assert await registry.chain("SPY") is first  # an hour old is better than none
    assert "could not be read again" in caplog.text and asked() == 2
    # Not at every request: the one held counts as current for five minutes.
    assert registry.current("SPY", first) and await registry.chain("SPY") is first
    assert asked() == 2
    clock.advance(301)
    assert not registry.current("SPY", first)
    assert await registry.chain("SPY") is first and asked() == 3
    assert registry.current("SPY", first)


async def test_the_exercise_style_of_a_root_is_read_once(
    client: Any,  # noqa: F811
    fake: FakeTastytrade,  # noqa: F811
) -> None:
    registry = Instruments(client)
    spx, spy = await registry.chain("SPX"), await registry.chain("SPY")
    assert [await registry.exercise(spx, root) for root in ("SPX", "SPXW")] == ["european"] * 2
    assert await registry.exercise(spy, "SPY") == "american"
    assert await registry.exercise(spy, "SPY") == "american"
    assert reads(fake, "/equity-options/") == 3
    assert await registry.exercise(spy, "NOSUCH") is None
    # A futures chain states it, so nothing is read.
    es = await registry.futures_chain("/ES")
    assert await registry.exercise(es, "EW4") == "american"
    assert reads(fake, "/equity-options/") == 3 and reads(fake, "/future-options/") == 0


async def test_the_last_trading_instant_of_an_expiration_is_read_once(
    client: Any,  # noqa: F811
    fake: FakeTastytrade,  # noqa: F811
) -> None:
    """The chain of an equity or an index does not state it: one contract of the expiration is
    read. The field is read and no rule is stated (decided 2026-12-03)."""
    registry = Instruments(client)
    spx = await registry.chain("SPX")
    am = next(e for e in spx.expirations if e.settlement == "am")
    pm = next(e for e in spx.expirations if e.settlement == "pm")
    assert am.stops_trading_at is None and pm.stops_trading_at is None  # the chain is silent
    stops_am, stops_pm = (
        await registry.stops_trading(spx, am),
        await registry.stops_trading(spx, pm),
    )
    assert stops_am is not None and stops_pm is not None
    # The synthetic market's, as the broker's documents had it: an AM-settled option stops the
    # afternoon before its expiration, a PM-settled one on the day.
    assert stops_am.date() < am.expiration_date and stops_pm.date() == pm.expiration_date
    assert await registry.stops_trading(spx, am) == stops_am
    assert reads(fake, "/equity-options/") == 2
    # A futures chain states it, so nothing is read.
    es = await registry.futures_chain("/ES")
    stated = es.expirations[0]
    assert await registry.stops_trading(es, stated) == stated.stops_trading_at is not None
    assert reads(fake, "/equity-options/") == 2 and reads(fake, "/future-options/") == 0
