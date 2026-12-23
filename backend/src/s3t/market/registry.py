"""The instruments and option chains read from the broker (MKT-01).

:class:`Instruments` reads each document once per trading day and hands out the record. Two
requests for the same one at the same time make one call. What was read is forgotten when the
New York date of the data changes, because expirations roll off and strikes are added
overnight. A read that could not be made is not kept: the next request asks again.

**"The broker does not know it" is kept as a document is** (2026-12-20, WP-1.8, part 2b): the
interface's :class:`~s3t.broker.interface.NotFound`, for every document, until the day
changes. It is an answer of the broker about the symbol; a broker that was away, a rate limit, a
refused grant or an unreadable answer say nothing about it and are dropped. Before, every reader
of an unknown symbol asked again: a list with 96 unknown names was 96 requests at each showing.
A symbol can be listed during a day, so the one who *chooses* a symbol asks again
(:meth:`Instruments.security` with ``again``); every other reader takes the kept answer. When
the broker begins to know a new symbol was not measured.

**A person's choice of a symbol drops every kept "not found" of it**
(:meth:`Instruments.forget_unknown`; decided 2026-12-23, owner; WP-1.8R). The rule above gave a
security alone a way back. One 404 for the chain of a symbol that was open, or for the one
contract behind an exercise style or a last trading instant, stood until New York midnight (the
review of 2026-12-23). So a choice drops the kept answer of the security, the chain and those
contracts, also for a symbol that was opened here before: one request for each that was kept,
when its next reader asks. A list costs nothing more, and there is no bound of time. Whether the
live broker ever answers 404 for a symbol it knows was not measured.

**A chain document also has an age limit** (2026-11-28, WP-1.3R; the limit is a setting,
``[instruments] chain_max_age_s``). The day alone let one read just after New York midnight
stand for the whole day, also when the broker listed the day's expirations and strikes only
later. A chain older than the limit is read again at the next request. If nothing changed, the
record held stays the same object, so that no view is built anew for it. If the read fails, the
one held is given, the failure is logged, and the read is tried again after five minutes.
:meth:`Instruments.current` tells a service that keeps a chain whether to ask again. When the
broker changes a chain document was not measured: the limit is an estimate.

A chain of an equity or an index states no exercise style. It is a property of the option root,
so :meth:`Instruments.exercise` reads one contract per root (note B, section 3). It is not
derived from the kind of the underlying: options on the index OEX are American.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from s3t.broker.instruments import (
    Exercise,
    Expiration,
    Future,
    OptionChain,
    OptionContract,
    Security,
)
from s3t.broker.interface import Broker, BrokerError, NotFound

_NY = ZoneInfo("America/New_York")
CHAIN_MAX_AGE_S = 3600.0
RENEW_RETRY_S = 300.0
"""A chain that could not be read again is asked for again after this long, at the earliest."""

LOG = logging.getLogger(__name__)

type _Key = tuple[str, str]
_CONTRACT = "contract"
"""The kind of a key for the one contract that is read for a root or an expiration of a chain."""


class Instruments:
    def __init__(self, broker: Broker, *, chain_max_age: float = CHAIN_MAX_AGE_S) -> None:
        self._broker = broker
        self._chain_max_age = timedelta(seconds=chain_max_age)
        self._held: dict[_Key, asyncio.Future[Any]] = {}
        self._due: dict[_Key, datetime] = {}
        """From when on a chain that is held is read again: the time of the data."""
        self._contract_of: dict[_Key, str] = {}
        """The underlying of each contract that was read for a chain: its key names the root
        and the date beside it."""
        self._day: date | None = None

    def __repr__(self) -> str:
        return f"Instruments({len(self._held)} held)"

    async def security(self, symbol: str, *, again: bool = False) -> Security:
        """A stock, an ETF or an index. ``again``: a "not found" that is kept for the day is
        asked of the broker once more. For a person's choice of a symbol, one request a choice;
        a document that is held, and a read that is under way, are taken as they are."""
        key = ("security", symbol)
        if again and _unknown(self._held.get(key)):
            del self._held[key]
        return await self._get(key, lambda: self._broker.equity(symbol))

    def forget_unknown(self, symbol: str) -> None:
        """A person chose this symbol: every kept "not found" of it is dropped, so that the
        next reader of each asks the broker once more. Of its security, its chain and the
        contracts read for its chain. A document that is held and a read that is under way
        stay."""
        for key, pending in list(self._held.items()):
            of = self._contract_of.get(key) if key[0] == _CONTRACT else key[1]
            if of == symbol and _unknown(pending):
                del self._held[key]

    async def future(self, symbol: str) -> Future:
        return await self._get(("future", symbol), lambda: self._broker.future(symbol))

    async def chain(self, underlying: str) -> OptionChain:
        """The option chain of a stock, an ETF or an index."""
        return await self._get(
            ("chain", underlying), lambda: self._broker.option_chain(underlying), aged=True
        )

    async def futures_chain(self, root: str) -> OptionChain:
        """The option chain of a futures product, for example ``/ES``."""
        return await self._get(
            ("futures chain", root), lambda: self._broker.futures_option_chain(root), aged=True
        )

    def current(self, underlying: str, chain: OptionChain) -> bool:
        """Whether :meth:`chain` would give this record now, without a call. False when it is
        over its age, when another one has taken its place, or when the day has changed: the
        one who keeps it asks again then."""
        key = ("chain", underlying)
        held = self._held.get(key)
        if held is None or not _read(held) or held.result() is not chain:
            return False
        today = self._broker.data_time().astimezone(_NY).date()
        return today == self._day and not self._over_age(key)

    async def exercise(self, chain: OptionChain, root: str) -> Exercise | None:
        """The exercise style of an option root; None when the root lists no contract."""
        listed = chain.of_root(root)
        if listed and listed[0].exercise is not None:
            return listed[0].exercise
        contract = _any_contract(chain, root)
        if contract is None:
            return None
        key = (_CONTRACT, f"{chain.underlying} {root}")
        self._contract_of[key] = chain.underlying
        found: OptionContract = await self._get(
            key, lambda: self._broker.equity_option(contract.symbol)
        )
        return found.exercise

    async def stops_trading(self, chain: OptionChain, expiration: Expiration) -> datetime | None:
        """The instant at which the contracts of an expiration stop trading, as the broker
        states it; None where it states none, or lists no contract. The chain of an equity or an
        index does not state it, so one contract of the expiration is read, once a day. The
        field is read and no rule is stated: the exchange moves the time (decided 2026-12-03)."""
        if expiration.stops_trading_at is not None:
            return expiration.stops_trading_at
        contract = _a_contract(expiration)
        if contract is None:
            return None
        name = f"{chain.underlying} {expiration.root} {expiration.expiration_date.isoformat()}"
        key = (_CONTRACT, name)
        self._contract_of[key] = chain.underlying
        found: OptionContract = await self._get(
            key, lambda: self._broker.equity_option(contract.symbol)
        )
        return found.stops_trading_at

    async def _get[T](
        self, key: _Key, load: Callable[[], Awaitable[T]], *, aged: bool = False
    ) -> T:
        today = self._broker.data_time().astimezone(_NY).date()
        if today != self._day:
            self._day = today
            self._held.clear()  # a call under way goes on for those who wait for it
            self._due.clear()
            self._contract_of = {held: of for held, of in self._contract_of.items() if held == key}
        pending = self._held.get(key)
        if pending is not None and aged and _read(pending) and self._over_age(key):
            pending = self._hold(key, self._again(key, load, pending.result()))
        elif pending is None:
            pending = self._hold(key, self._first(key, load) if aged else load())
        # One caller that gives up must not end the call for the others.
        return await asyncio.shield(pending)

    def _hold[T](self, key: _Key, reading: Awaitable[T]) -> asyncio.Future[T]:
        pending = self._held[key] = asyncio.ensure_future(reading)
        # In a callback, because every caller may have given up before the call fails.
        pending.add_done_callback(lambda done: self._ended(key, done))
        return pending

    def _over_age(self, key: _Key) -> bool:
        due = self._due.get(key)
        return due is not None and self._broker.data_time() > due

    async def _first[T](self, key: _Key, load: Callable[[], Awaitable[T]]) -> T:
        document = await load()
        self._due[key] = self._broker.data_time() + self._chain_max_age
        return document

    async def _again[T](self, key: _Key, load: Callable[[], Awaitable[T]], held: T) -> T:
        """Read a chain that is over its age. The one held is given when the read fails, and
        when the new one says the same."""
        try:
            document = await load()
        except BrokerError as e:
            wait = min(self._chain_max_age, timedelta(seconds=RENEW_RETRY_S))
            self._due[key] = self._broker.data_time() + wait
            LOG.warning(
                "instruments: the %s of %s could not be read again (%s); the one held stays",
                *key,
                e,
            )
            return held
        self._due[key] = self._broker.data_time() + self._chain_max_age
        return held if document == held else document

    def _ended(self, key: _Key, done: asyncio.Future[Any]) -> None:
        """A read is over. One that failed is dropped, so that the next request asks again; but
        the broker's "not found", which stays held and is raised for whoever asks that day."""
        if _read(done) or self._held.get(key) is not done:
            return
        if _unknown(done):
            LOG.info("instruments: the broker knows no %s of %s; kept for the day", *key)
        else:
            del self._held[key]


def _read(pending: asyncio.Future[Any]) -> bool:
    """Whether a read is over and gave its document."""
    return pending.done() and not pending.cancelled() and pending.exception() is None


def _unknown(pending: asyncio.Future[Any] | None) -> bool:
    """Whether a read is over and the broker said that it does not know what was asked for."""
    return (
        pending is not None
        and pending.done()
        and not pending.cancelled()
        and isinstance(pending.exception(), NotFound)
    )


def _any_contract(chain: OptionChain, root: str) -> OptionContract | None:
    """A contract of the root, from the last expiration and the middle of its strikes: it has
    not expired, and it is not an odd one at the edge."""
    for expiration in reversed(chain.of_root(root)):
        contract = _a_contract(expiration)
        if contract is not None:
            return contract
    return None


def _a_contract(expiration: Expiration) -> OptionContract | None:
    """A contract of the expiration from the middle of its strikes."""
    if not expiration.strikes:
        return None
    for index in expiration.nearest(expiration.strikes[len(expiration.strikes) // 2], 5):
        for right in ("call", "put"):
            contract = expiration.contract(index, right)
            if contract is not None:
                return contract
    return None
