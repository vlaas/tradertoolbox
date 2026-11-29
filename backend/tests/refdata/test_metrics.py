"""One read of the market metrics a day serves the dividends and the chain (REF-02, REF-03). The
rules of the read itself are tested through ``Dividends`` in ``test_dividends.py``."""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import cast

import pytest

from s3t.broker.interface import Broker, EarningsFacts, MarketMetrics
from s3t.refdata.dividends import Dividends
from s3t.refdata.metrics import Metrics

from .test_dividends import SPY, Stub

pytestmark = pytest.mark.anyio


async def test_one_read_serves_the_dividends_and_the_earnings() -> None:
    earnings = EarningsFacts(date(2027, 1, 28), "after_close", False)

    class WithEarnings(Stub):
        async def market_metrics(self, symbols):  # type: ignore[override]
            found = await super().market_metrics(symbols)
            return [MarketMetrics(m.symbol, m.dividend, earnings) for m in found]

    stub = WithEarnings({"SPY": SPY})
    metrics = Metrics(cast(Broker, stub))
    dividends = Dividends(metrics)
    assert (await dividends.of("SPY")).last == SPY
    found = await metrics.of("SPY")
    assert found is not None and found.earnings == earnings
    assert await metrics.of("/ES") is None
    assert stub.calls == [["SPY"], ["/ES"]]
    assert repr(metrics) == "Metrics(2 held)"


# ---------------------------------------------- WP-1.4: the broker renews its IV figures
# The review of 2026-11-28: the metrics were read once a New York day, while the broker's IV of
# an expiration moves through the day. ``latest`` follows the stamp of the IV figures.

MIN = timedelta(minutes=1)


class Stamped(Stub):
    """A broker whose IV figures carry their time. The test renews them."""

    def __init__(self, stamp: datetime | None) -> None:
        super().__init__({"SPY": SPY})
        self.stamp, self.index = stamp, 0.2

    async def market_metrics(self, symbols: Sequence[str]) -> list[MarketMetrics]:
        found = await super().market_metrics(symbols)
        return [
            MarketMetrics(m.symbol, m.dividend, None, (), self.index, self.stamp) for m in found
        ]

    def renew(self) -> None:
        self.stamp, self.index = self.now - 2 * MIN, round(self.index + 0.01, 4)


def stamped(minutes_before: float | None = 5.0) -> tuple[Stamped, Metrics]:
    """A broker at 10:00 New York whose figures are of some minutes before."""
    stub = Stamped(None)
    if minutes_before is not None:
        stub.stamp = stub.now - minutes_before * MIN
    return stub, Metrics(cast(Broker, stub))


async def test_the_latest_record_is_read_again_when_the_broker_renews_it() -> None:
    stub, metrics = stamped(5)  # figures of 09:55: the next are due at 10:27, 30 + 2 minutes on
    first = await metrics.latest("SPY")
    assert first is not None and first.iv_index == 0.2
    assert await metrics.of("SPY") is first and len(stub.calls) == 1  # one read serves both
    stub.now += 26 * MIN  # 10:26
    assert metrics.current("SPY", first) and await metrics.latest("SPY") is first
    assert len(stub.calls) == 1
    stub.now += 90 * timedelta(seconds=1)  # 10:27:30
    stub.renew()
    assert not metrics.current("SPY", first)
    second = await metrics.latest("SPY")
    assert second is not None and second.iv_index == 0.21 and len(stub.calls) == 2
    assert metrics.current("SPY", second) and not metrics.current("SPY", first)
    # The day's record stays the first: the dividends and the surface keep one view of the day.
    assert await metrics.of("SPY") is first and len(stub.calls) == 2
    status = metrics.status()
    assert (status.reads_again, status.renewed, status.failed) == (1, 1, 0)


async def test_figures_that_are_not_renewed_are_asked_for_less_and_less_often() -> None:
    """After the close and at a weekend the broker's stamp stays. The same stamp again doubles
    the wait, from 5 minutes up to the period of 30."""
    stub, metrics = stamped(5)
    first = await metrics.latest("SPY")
    waits = []
    for _ in range(6):
        waited = timedelta(0)
        while metrics.current("SPY", first):
            stub.now += MIN
            waited += MIN
        assert await metrics.latest("SPY") is first  # the same figures: the same record
        waits.append(waited // MIN)
    assert waits == [27, 5, 10, 20, 30, 30]  # first at 10:27, the stamp of 09:55 plus 30 + 2
    assert len(stub.calls) == 7 and metrics.status().renewed == 0


async def test_old_figures_are_not_asked_for_again_at_once() -> None:
    """A first read at night finds figures of the afternoon before: the next read is 5 minutes
    later, not in the same moment."""
    stub, metrics = stamped(18 * 60)
    first = await metrics.latest("SPY")
    assert metrics.current("SPY", first)
    stub.now += 4 * MIN
    assert metrics.current("SPY", first)
    stub.now += 2 * MIN
    assert not metrics.current("SPY", first)


async def test_figures_without_a_time_are_read_every_period() -> None:
    stub, metrics = stamped(None)
    first = await metrics.latest("SPY")
    stub.now += 29 * MIN
    assert metrics.current("SPY", first)
    stub.now += 2 * MIN
    assert not metrics.current("SPY", first)
    stub.index = 0.25
    second = await metrics.latest("SPY")
    assert second is not None and second.iv_index == 0.25 and second is not first


async def test_a_renewal_that_fails_keeps_the_record_held() -> None:
    stub, metrics = stamped(5)
    first = await metrics.latest("SPY")
    stub.now += 28 * MIN
    stub.fail = True
    assert await metrics.latest("SPY") is first and len(stub.calls) == 2
    assert metrics.current("SPY", first) and metrics.status().failed == 1
    stub.fail = False
    stub.now += 6 * MIN  # tried again 5 minutes later
    stub.renew()
    assert not metrics.current("SPY", first)
    second = await metrics.latest("SPY")
    assert second is not None and second.iv_index == 0.21


async def test_a_new_day_starts_the_latest_record_anew() -> None:
    stub, metrics = stamped(5)
    first = await metrics.latest("SPY")
    stub.now += timedelta(days=1)
    assert not metrics.current("SPY", first)
    again = await metrics.latest("SPY")
    assert again is not first and await metrics.of("SPY") is again and len(stub.calls) == 2


async def test_a_symbol_without_metrics_is_asked_again_by_the_period() -> None:
    stub, metrics = stamped(5)
    assert await metrics.latest("/ES") is None and metrics.current("/ES", None)
    stub.now += 31 * MIN
    assert not metrics.current("/ES", None)
    assert not metrics.current("QQQ", None)  # never read
