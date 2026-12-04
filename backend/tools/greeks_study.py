"""The application's own IV and Greeks against the broker's, on a recording (PRC-13).

    uv run python tools/greeks_study.py replay NAME... --config PATH [--recordings DIR]
        [--keep DIR] [--tag TAG] [--symbols SPY,AMD] [--speed 10] [--every 5] [--history 300]
        [--refresh 5] [--max-dte 1100] [--minutes M]
    uv run python tools/greeks_study.py tables FILE... [--filling] [--gap 5]

What it is for: the chain shows own IV and Greeks, and the broker's are a cross-check and a
fallback (PRC-13). Whether a row has to ask the broker's Greeks at all depends on how well the
two agree (requirements, section 3, "The subscription demand by need", item 10). This tool
measures it on a recording that holds Greeks events: one made by ``tools/surface_record.py
--greeks`` or by ``tools/capture.py``.

``replay`` runs the backend on a recording at a multiple of its pace, with a chain view of each
symbol, so that the forwards are the ones the application shows (the surface's fit, else the
model). The surface is asked for every expiration: the smile of those up to ``--max-dte`` days
ahead, whose forward is the parity forward of 12 strikes, and the row of the later ones, with a
forward of 5 (``surface_record.ask_by_dte``; the application itself asks by need, WP-1.4D).
It asks the quotes and the Greeks of every contract that the recording holds Greeks of.
Every ``--every`` seconds of the recording it looks:

- It keeps the quotes and the forwards of that moment, for ``--history`` seconds.
- It takes the Greeks events that came since the look before. A Greeks event carries the time
  of the broker's computation, which may lie a minute or more before its receipt. So each event
  is compared with the application's values at the kept look nearest to the event's own time:
  the IV and the Greeks from the quote and the forward of then, by the pricing call of the
  chain service (``s3t.pricing.chain.contract_values``; a test holds the two together).
- It also inverts the broker's own price of the event (its ``price``) by the application's
  model at that look, and keeps the own IV of the moment of the receipt: what a row would show
  beside the broker's value.

The events are written to ``--keep`` (default ``<data_dir>/greeks/study``), one file per
recording.

``tables`` reads kept files and prints, by underlying, by time to the settlement and by the
side and the size of the own delta:

1. the counts: events, those the own inversion failed on, those without an IV of the broker;
2. the units: the median ratio of own to broker's values around the money, and the unit it
   reads as. The differences below are taken with the broker's values in own units;
3. the IV: own less broker's in volatility points, the share inside the half spread of the
   quote, the same difference at the broker's own price, and at the receipt;
4. the delta in delta points (hundredths), and gamma, theta and vega as relative differences;
5. the broker's price against the mid, and the ages of the events.

An event that came while the surface's set was still filling has a forward from a part of the
set; it is left out unless ``--filling`` is given. An event whose own time lies further than
``--gap`` seconds from the nearest kept look is left out: it is older than the history, or the
looks are too far apart.

The kept files are market data: they belong in a git-ignored directory. Nothing printed here is a
price or a quote: the output is counts, shares, ratios, volatility points, delta points and
seconds.
"""

import argparse
import asyncio
import math
import pickle
import sys
import tempfile
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from day_measures import machine
from s3t.analysis.units import position_units
from s3t.broker.interface import EventType, Sub
from s3t.broker.replay import ReplayBroker
from s3t.broker.tastytrade.metrics import RECORDING_DECODERS
from s3t.config import Config, load_config
from s3t.pricing.black76 import FAIL_NAMES, FAIL_OK, black_iv
from s3t.pricing.chain import contract_values
from s3t.pricing.moves import mids
from s3t.subs.feed import Priority
from s3t.system.backend import Backend, Time, open_backend
from s3t.system.pool import NumericsPool, Pool
from surface_record import MOST_DTE, ask_by_dte
from surface_study import BUCKET_ORDER, bucket, dist, load, share, study_config
from surface_study import _table as table  # pyright: ignore[reportPrivateUsage]

FORMAT = 1
CONSUMER = "greeks-study"
SETTLE_S = 600.0
"""Seconds to wait until the manager has sent the tool's demand, before the replay goes on."""
_QUOTE, _GREEKS = EventType.QUOTE, EventType.GREEKS

FIELDS = (
    "at",  # seconds since the epoch, of the look at which the event was taken
    "tau",  # this and the next ones down to own_fail: at the look nearest the event's own time
    "strike",
    "forward",
    "is_call",
    "bid",
    "ask",
    "own_iv",
    "own_delta",
    "own_gamma",
    "own_theta",
    "own_vega",
    "own_fail",  # the reason code of the own inversion (s3t.pricing.black76)
    "iv_at_b",  # the own model's IV at the broker's price
    "now_iv",  # the own IV at the look of the receipt
    "from_parity",  # the forward is the surface's parity forward, not the model's
    "filling",  # the surface's set was still filling
    "b_price",
    "b_iv",
    "b_delta",
    "b_gamma",
    "b_theta",
    "b_vega",
    "event_age",  # seconds from the event's own time to the look; NaN without one
    "wait",  # seconds from the receipt of the event to the look
    "quote_age",  # seconds from the quote's own time, else its receipt, to the look
    "gap",  # seconds between the event's own time and the look it is compared at
)
"""The columns of the kept events, each a float array. A file is market data."""

UNITS = (
    (1.0, "the same unit"),
    (0.01, "a hundredth of the broker's"),
    (100.0, "a hundred times the broker's"),
    (1 / 365.0, "the broker's per year, own per calendar day"),
    (365.0, "the broker's per calendar day, own per year"),
    (1 / 252.0, "the broker's per year, own per trading day"),
    (252.0, "the broker's per trading day, own per year"),
    (0.01 / 365.0, "a hundredth of the broker's per year, own per calendar day"),
)
"""Ratios of an own value to the broker's that are read as a unit."""
UNIT_WITHIN = 0.2
"""A median ratio is read as a unit when it lies within this share of it."""
AROUND = (0.25, 0.75)
"""The own delta, in size, between which the units are read: around the money."""
CLASSES = ((0.05, "<0.05"), (0.25, "0.05-0.25"), (0.75, "0.25-0.75"), (0.95, "0.75-0.95"))
LAST_CLASS = ">0.95"
CLASS_ORDER = [
    f"{side} {name}" for side in ("call", "put") for name in (*[n for _, n in CLASSES], LAST_CLASS)
]
GREEKS = ("delta", "gamma", "theta", "vega")
IV_NEAR = 0.5
"""Volatility points inside which an IV counts as near."""
DELTA_NEAR = 1.0
"""Delta points (hundredths) inside which a delta counts as near."""
TINY = 1e-9


def delta_class(is_call: bool, delta: float) -> str:
    """The side of a contract and the size of its own delta."""
    size = abs(delta)
    name = next((n for bound, n in CLASSES if size < bound), LAST_CLASS)
    return f"{'call' if is_call else 'put'} {name}"


# ------------------------------------------------------------------------------ the replay


@dataclass
class Replayed:
    name: str
    underlyings: list[str]
    underlying: np.ndarray
    """The index into ``underlyings`` of every event."""
    columns: dict[str, np.ndarray]
    contracts: int
    """Contracts the recording holds Greeks of, among the symbols' open standard expirations."""
    looks: int
    lost: int
    """Batches the market state's reader lost: the replay ran too fast for it."""
    seconds: float
    """Of the recording that were replayed."""


def recorded_greeks(broker: ReplayBroker) -> set[str]:
    """The stream symbols that the recording subscribed the Greeks of."""
    found: set[str] = set()
    for line in broker.stream_lines():
        if line.get("k") == "+":
            found.update(s[0] for s in line.get("subs", ()) if s[1] == _GREEKS.value)
    return found


def own_values(
    bid, ask, forward, strike, tau, df, spot, is_call, proportional, ticks, dpv_dr, unscheduled
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """The IV, the reason code and the Greeks in the chain's units, as the chain service
    computes them for its rows (``ChainService._compute``, MKT-04). ``ticks`` is the tick table
    of each contract's expiration, or None."""
    price = mids(bid, ask)
    tick = np.array(
        [t.tick(p) if t is not None and p == p else 0.0 for t, p in zip(ticks, price, strict=True)]
    )
    values = contract_values(
        price,
        forward,
        strike,
        tau,
        df,
        spot,
        is_call,
        proportional,
        tick=tick,
        dpv_dr=dpv_dr,
        unscheduled=unscheduled,
    )
    units = position_units({k: values.greeks[k] for k in GREEKS}, 1.0, 1.0)
    return values.iv, values.fail, units


@dataclass(frozen=True, eq=False)
class Contract:
    stream: str
    strike: float
    is_call: bool
    exp: Any
    """The expiration of the chain's book: its forward, time and discount factor of now."""


@dataclass(frozen=True, eq=False)
class _Look:
    """The quotes and the carry of every contract of an underlying at one look."""

    at: float
    bid: np.ndarray
    ask: np.ndarray
    forward: np.ndarray
    tau: np.ndarray
    df: np.ndarray
    spot: np.ndarray
    dpv_dr: np.ndarray


@dataclass
class _Held:
    """The contracts of one underlying and its kept looks."""

    version: int = -1
    contracts: list[Contract] = field(default_factory=list[Contract])
    kept: deque[_Look] = field(default_factory=deque[_Look])


class Looks:
    """The looks of a replay: the Greeks events that are new, beside the application's values."""

    def __init__(
        self, backend: Backend, symbols: Sequence[str], recorded: set[str], history_s: float
    ) -> None:
        self._backend, self._symbols, self._recorded = backend, list(symbols), recorded
        self._history_s = history_s
        self._held = {symbol: _Held() for symbol in symbols}
        self._seen: dict[str, datetime] = {}
        """The receipt time of the last Greeks event of a contract that was compared."""
        self._parts: dict[str, list[np.ndarray]] = {name: [] for name in FIELDS}
        self._underlying: list[np.ndarray] = []
        self.looks = 0

    def subs(self) -> list[Sub]:
        """The quotes and the Greeks of the recorded contracts of the symbols, where their
        chains are read."""
        streams = [c.stream for symbol in self._symbols for c in self.contracts(symbol)]
        return [Sub(s, _QUOTE) for s in streams] + [Sub(s, _GREEKS) for s in streams]

    def count(self) -> int:
        return sum(len(h.contracts) for h in self._held.values())

    def contracts(self, symbol: str) -> list[Contract]:
        chain = self._backend.chain
        book = chain._books.get(symbol)  # pyright: ignore[reportPrivateUsage]
        held = self._held[symbol]
        if book is None or not book.ready.is_set():
            return held.contracts
        if book.version != held.version:  # the documents were read: the expirations are new
            held.version, held.contracts = book.version, []
            held.kept.clear()
            for x in book.exps:
                e = x.expiration
                if not e.standard or x.settles is None:
                    continue
                for k, strike in enumerate(e.strikes):
                    for is_call, stream in ((True, e.call_streams[k]), (False, e.put_streams[k])):
                        if stream is not None and stream in self._recorded:
                            held.contracts.append(Contract(stream, strike, is_call, x))
        return held.contracts

    def _keep(self, held: _Held, at: datetime) -> None:
        """Keep the quotes and the carry of now, and drop what is older than the history."""
        streams = [c.stream for c in held.contracts]
        exps = [c.exp for c in held.contracts]
        column = self._backend.market.column

        def of(name: str) -> np.ndarray:
            return np.array([getattr(x, name) for x in exps], dtype=np.float64)

        look = _Look(
            at.timestamp(),
            np.array(column(_QUOTE, "bid", streams), dtype=np.float64),
            np.array(column(_QUOTE, "ask", streams), dtype=np.float64),
            of("forward"),
            of("tau"),
            of("df"),
            of("spot"),
            of("dpv_dr"),
        )
        held.kept.append(look)
        while held.kept[0].at < look.at - self._history_s:
            held.kept.popleft()

    def values(self, symbol: str, which: Sequence[int], looks: Sequence[int] | np.ndarray):
        """The own values of some contracts of an underlying, each at one of its kept looks:
        the IV, the reason code, the Greeks, and the look's inputs of each."""
        held = self._held[symbol]
        chosen = [held.contracts[i] for i in which]
        index = np.asarray(which, dtype=np.int64)
        at = np.asarray(looks, dtype=np.int64)
        got: dict[str, np.ndarray] = {}
        for name in ("bid", "ask", "forward", "tau", "df", "spot", "dpv_dr"):
            stacked = np.stack([getattr(k, name)[index] for k in held.kept])
            got[name] = stacked[at, np.arange(len(index))]
        exps = [c.exp for c in chosen]
        strike = np.array([c.strike for c in chosen], dtype=np.float64)
        is_call = np.array([c.is_call for c in chosen], dtype=bool)
        iv, fail, greeks = own_values(
            got["bid"],
            got["ask"],
            got["forward"],
            strike,
            got["tau"],
            got["df"],
            got["spot"],
            is_call,
            np.array([x.proportional for x in exps], dtype=bool),
            [x.expiration.ticks for x in exps],
            got["dpv_dr"],
            np.array([not x.dividends for x in exps], dtype=bool),
        )
        return iv, fail, greeks, {**got, "strike": strike, "is_call": is_call}

    def look(self, at: datetime) -> int:
        """Keep the quotes of now, and compare the Greeks events that came since the look
        before. How many they were."""
        self.looks += 1
        market = self._backend.market
        filling = {w.underlying: w.filling for w in self._backend.surface.status().watched}
        taken = 0
        for number, symbol in enumerate(self._symbols):
            contracts = self.contracts(symbol)
            if not contracts:
                continue
            held = self._held[symbol]
            self._keep(held, at)
            received = market.received(_GREEKS, [c.stream for c in contracts])
            which = [
                i
                for i, (c, r) in enumerate(zip(contracts, received, strict=True))
                if r is not None and self._seen.get(c.stream) != r and not c.exp.over
            ]
            if not which:
                continue
            new = [contracts[i] for i in which]
            streams = [c.stream for c in new]
            came = [received[i] for i in which]
            for stream, r in zip(streams, came, strict=True):
                assert r is not None
                self._seen[stream] = r
            # The look nearest the event's own time; the look of now where it states none.
            own_time = market.instants(_GREEKS, "time", streams)
            event_at = np.array([at.timestamp() if t is None else t.timestamp() for t in own_time])
            kept_at = np.array([k.at for k in held.kept])
            nearest = np.abs(kept_at[None, :] - event_at[:, None]).argmin(axis=1)
            iv, fail, greeks, then = self.values(symbol, which, nearest)
            now_iv = self.values(symbol, which, [len(held.kept) - 1] * len(which))[0]
            column = market.column
            b_price = np.array(column(_GREEKS, "price", streams), dtype=np.float64)
            ticks = [c.exp.expiration.ticks for c in new]
            tick = np.array(
                [
                    t.tick(p) if t is not None and p == p else 0.0
                    for t, p in zip(ticks, b_price, strict=True)
                ]
            )
            at_b = black_iv(
                b_price,
                then["forward"],
                then["strike"],
                then["tau"],
                then["df"],
                then["is_call"],
                tick,
            )
            quote_at = [
                max((t for t in pair if t is not None), default=r)
                for *pair, r in zip(
                    market.instants(_QUOTE, "bid_time", streams),
                    market.instants(_QUOTE, "ask_time", streams),
                    market.received(_QUOTE, streams),
                    strict=True,
                )
            ]
            part: dict[str, Any] = {
                "at": np.full(len(new), at.timestamp()),
                "tau": then["tau"],
                "strike": then["strike"],
                "forward": then["forward"],
                "is_call": then["is_call"],
                "bid": then["bid"],
                "ask": then["ask"],
                "own_iv": iv,
                "own_delta": greeks["delta"],
                "own_gamma": greeks["gamma"],
                "own_theta": greeks["theta"],
                "own_vega": greeks["vega"],
                "own_fail": fail,
                "iv_at_b": at_b.iv,
                "now_iv": now_iv,
                "from_parity": [c.exp.forward_source == "parity" for c in new],
                "filling": np.full(len(new), filling.get(symbol, True)),
                "b_price": b_price,
                "b_iv": column(_GREEKS, "iv", streams),
                "b_delta": column(_GREEKS, "delta", streams),
                "b_gamma": column(_GREEKS, "gamma", streams),
                "b_theta": column(_GREEKS, "theta", streams),
                "b_vega": column(_GREEKS, "vega", streams),
                "event_age": [_seconds(at, t) for t in own_time],
                "wait": [_seconds(at, t) for t in came],
                "quote_age": [_seconds(at, t) for t in quote_at],
                "gap": np.abs(kept_at[nearest] - event_at),
            }
            for name in FIELDS:
                self._parts[name].append(np.asarray(part[name], dtype=np.float64))
            self._underlying.append(np.full(len(new), number, dtype=np.int64))
            taken += len(new)
        return taken

    def columns(self) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        empty = np.zeros(0)
        underlying = np.concatenate(self._underlying) if self._underlying else empty.astype(int)
        return underlying, {
            name: np.concatenate(parts) if parts else empty for name, parts in self._parts.items()
        }


def _seconds(at: datetime, then: datetime | None) -> float:
    return math.nan if then is None else (at - then).total_seconds()


async def replay(
    config: Config,
    directory: Path,
    symbols: Sequence[str],
    *,
    speed: float,
    every: float,
    history_s: float = 300.0,
    max_dte: int = MOST_DTE,
    minutes: float | None = None,
    clocks: Time | None = None,
    pool: Pool | None = None,
) -> Replayed:
    """Replay the recording in ``directory`` through the backend with a chain view of each
    symbol, and compare its Greeks events. The surface is asked as the recording tool asks it:
    the smiles of the expirations up to ``max_dte`` days ahead, the rows of the later ones.
    ``clocks`` and ``pool`` stand in for the wall clock and the process pool in a test."""
    clocks = clocks or Time()
    broker = ReplayBroker(
        directory, speed=speed, sleep=clocks.sleep, paused=True, old=RECORDING_DECODERS
    )
    recorded = recorded_greeks(broker)
    own = NumericsPool(config.numerics.workers) if pool is None else None
    try:
        async with open_backend(config, clocks=clocks, broker=broker, fits=pool or own) as backend:
            # A view without a window: the book of the underlying, which takes its forwards
            # from the surface. A view asks the surface for nothing by itself (WP-1.4D), so the
            # tool's own watch asks for every expiration.
            views = [backend.chain.open(symbol, []) for symbol in symbols]
            for view in views:
                await view.ready()
            watches = [backend.surface.watch(symbol) for symbol in symbols]
            for watch, symbol in zip(watches, symbols, strict=True):
                await ask_by_dte(backend, watch, symbol, max_dte)
            looks = Looks(backend, symbols, recorded, history_s)
            demand = backend.feed.consumer(CONSUMER, Priority.VIEWS)
            demand.set(looks.subs())
            await asyncio.wait_for(backend.feed.settled(), SETTLE_S)
            contracts = looks.count()
            broker.resume()
            limit = None if minutes is None else minutes * 60
            due = every
            while backend.feed.status().stream.phase != "disconnected":
                passed = (broker.data_time() - broker.started_at).total_seconds()
                if limit is not None and passed >= limit:
                    break
                if passed >= due:
                    looks.look(broker.data_time())
                    due = (passed // every + 1) * every
                await clocks.sleep(0.05)
            looks.look(broker.data_time())
            seconds = (broker.data_time() - broker.started_at).total_seconds()
            lost = backend.market.status().lost
            demand.close()
            for watch in watches:
                watch.release()
            for view in views:
                view.close()
    finally:
        if own is not None:
            await own.aclose()
    underlying, columns = looks.columns()
    return Replayed(
        directory.name, list(symbols), underlying, columns, contracts, looks.looks, lost, seconds
    )


def keep(found: Replayed, path: Path, *, note: dict[str, Any]) -> None:
    """Write the events of a replay. The file is market data."""
    path.parent.mkdir(parents=True, exist_ok=True)
    kept = {
        "format": FORMAT,
        "recording": found.name,
        "underlyings": found.underlyings,
        "underlying": found.underlying,
        "columns": found.columns,
        **note,
    }
    with path.open("wb") as f:
        pickle.dump(kept, f)


# ------------------------------------------------------------------------------ the tables


@dataclass
class Events:
    """The kept events of some files, as parallel arrays."""

    underlying: np.ndarray
    """The name of the underlying of every event."""
    columns: dict[str, np.ndarray]

    def __len__(self) -> int:
        return int(self.underlying.size)

    def only(self, mask: np.ndarray) -> "Events":
        return Events(self.underlying[mask], {k: v[mask] for k, v in self.columns.items()})


def read_kept(paths: Sequence[Path]) -> Events:
    names: list[np.ndarray] = []
    parts: dict[str, list[np.ndarray]] = {name: [] for name in FIELDS}
    for path in paths:
        with path.open("rb") as f:
            found = pickle.load(f)  # noqa: S301  # the tool's own file, from the owner's directory
        if found.get("format") != FORMAT:
            raise SystemExit(f"{path.name}: not a file of this tool's format {FORMAT}")
        names.append(np.array(found["underlyings"], dtype=object)[found["underlying"]])
        for name in FIELDS:
            parts[name].append(found["columns"][name])
        print(f"{path.name}: {found['underlying'].size} events of {found['recording']}")
    underlying = np.concatenate(names) if names else np.zeros(0, dtype=object)
    return Events(underlying, {name: np.concatenate(p) for name, p in parts.items()})


def unit_of(own: np.ndarray, broker: np.ndarray) -> tuple[float, float, str]:
    """The median ratio of own values to the broker's, the unit it reads as and its name. The
    unit is 1 with the name "no unit recognised" when the ratio is near none of ``UNITS``."""
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = own / broker
    ratio = ratio[np.isfinite(ratio) & (np.abs(broker) > TINY) & (np.abs(own) > TINY)]
    if not ratio.size:
        return math.nan, 1.0, "no values"
    median = float(np.median(ratio))
    if median <= 0:
        return median, 1.0, "no unit recognised: the signs differ"
    unit, name = min(UNITS, key=lambda u: abs(math.log(median / u[0])))
    if abs(median / unit - 1) > UNIT_WITHIN:
        return median, 1.0, "no unit recognised"
    return median, unit, name


@dataclass
class Compared:
    """The differences of the events that have both values, with the broker's in own units."""

    events: Events
    units: dict[str, tuple[float, float, str]]
    """By value (iv and the Greeks): the median ratio, the unit and its name."""
    both: np.ndarray
    """The events that have an own IV and an IV of the broker."""
    d_iv: np.ndarray
    """Own IV less the broker's, in volatility points."""
    half: np.ndarray
    """The half spread of the quote in volatility points."""
    d_iv_at_b: np.ndarray
    """The own model's IV at the broker's price less the broker's IV, in volatility points."""
    d_iv_now: np.ndarray
    """The own IV at the receipt of the event less the broker's IV, in volatility points."""
    d_delta: np.ndarray
    """In delta points (hundredths)."""
    relative: dict[str, np.ndarray]
    """Gamma, theta and vega: own over the broker's less one, in percent."""
    price_off: np.ndarray
    """The broker's price less the mid, in half spreads of the quote."""
    bucket: np.ndarray
    cls: np.ndarray


def compare(events: Events) -> Compared:
    c = events.columns
    own_ok = (c["own_fail"] == FAIL_OK) & np.isfinite(c["own_iv"])
    both = own_ok & np.isfinite(c["b_iv"]) & (c["b_iv"] > 0)
    size = np.abs(c["own_delta"])
    around = both & (size >= AROUND[0]) & (size <= AROUND[1])
    units = {"iv": unit_of(c["own_iv"][around], c["b_iv"][around])}
    for name in GREEKS:
        units[name] = unit_of(c[f"own_{name}"][around], c[f"b_{name}"][around])
    with np.errstate(divide="ignore", invalid="ignore"):
        scale = units["iv"][1]
        d_iv = (c["own_iv"] - c["b_iv"] * scale) * 100
        spread = (c["ask"] - c["bid"]) / 2
        half = np.where(c["own_vega"] > TINY, spread / c["own_vega"], np.nan)
        d_iv_at_b = (c["iv_at_b"] - c["b_iv"] * scale) * 100
        d_iv_now = (c["now_iv"] - c["b_iv"] * scale) * 100
        d_delta = (c["own_delta"] - c["b_delta"] * units["delta"][1]) * 100
        relative = {}
        for name in ("gamma", "theta", "vega"):
            theirs = c[f"b_{name}"] * units[name][1]
            relative[name] = np.where(
                np.abs(theirs) > TINY, (c[f"own_{name}"] / theirs - 1) * 100, np.nan
            )
        mid = (c["bid"] + c["ask"]) / 2
        price_off = np.where(spread > 0, (c["b_price"] - mid) / spread, np.nan)
    buckets = np.array([bucket(t) for t in c["tau"]], dtype=object)
    classes = np.array(
        [
            delta_class(bool(call), d) if math.isfinite(d) else "none"
            for call, d in zip(c["is_call"], c["own_delta"], strict=True)
        ],
        dtype=object,
    )
    return Compared(
        events,
        units,
        both,
        d_iv,
        half,
        d_iv_at_b,
        d_iv_now,
        d_delta,
        relative,
        price_off,
        buckets,
        classes,
    )


def _groups(c: Compared, by: np.ndarray, order: Sequence[str]) -> list[tuple[str, str, np.ndarray]]:
    """The events by underlying and by a class of ``by``, with "all" at the end of each."""
    found: list[tuple[str, str, np.ndarray]] = []
    for u in sorted(set(c.events.underlying.tolist())):
        of_u = c.events.underlying == u
        for name in order:
            mask = of_u & (by == name)
            if mask.any():
                found.append((u, name, mask))
        found.append((u, "all", of_u))
    return found


def _median(values: np.ndarray) -> str:
    v = values[np.isfinite(values)]
    return "-" if not v.size else f"{float(np.median(v)):+.2f}"


def _sizes(values: np.ndarray, digits: int = 2) -> str:
    return dist(np.abs(values).tolist(), digits)


def _within(values: np.ndarray, bound: np.ndarray | float) -> str:
    ok = np.isfinite(values) & np.isfinite(bound)
    b = bound[ok] if isinstance(bound, np.ndarray) else bound
    return share((np.abs(values[ok]) <= b).tolist())


def print_tables(events: Events, say: Callable[[str], None] = print) -> None:
    c = compare(events)
    col = events.columns
    looks = len(set(col["at"].tolist()))
    say(f"\n{len(events)} Greeks events at {looks} looks, {int(c.both.sum())} with both IVs")
    groupings = (
        ("time to the settlement", c.bucket, BUCKET_ORDER),
        ("own delta", c.cls, CLASS_ORDER),
    )

    failed = col["own_fail"] != FAIL_OK
    reasons = [
        f"{FAIL_NAMES[int(code)]} {int((col['own_fail'] == code).sum())}"
        for code in sorted(set(col["own_fail"][failed].tolist()))
    ]
    table(
        "1. Counts, by time to the settlement. Own failed: the application's inversion gave no "
        f"IV ({', '.join(reasons) or 'none'}); a contract without its own delta has no class",
        (
            "underlying",
            "time",
            "events",
            "own failed",
            "no IV of the broker",
            "both",
            "parity forward",
        ),
        (
            (
                u,
                name,
                int(m.sum()),
                share(failed[m].tolist()),
                share((~(np.isfinite(col["b_iv"][m]) & (col["b_iv"][m] > 0))).tolist()),
                int((m & c.both).sum()),
                share(col["from_parity"][m].astype(bool).tolist()),
            )
            for u, name, m in _groups(c, c.bucket, BUCKET_ORDER)
        ),
        say,
    )

    table(
        f"2. Units: the median of own over the broker's, own delta {AROUND[0]:g} to "
        f"{AROUND[1]:g} in size, all underlyings",
        ("value", "median ratio", "read as"),
        (
            (name, "-" if not math.isfinite(ratio) else f"{ratio:.4g}", f"{said} (x {unit:.4g})")
            for name, (ratio, unit, said) in c.units.items()
        ),
        say,
    )

    for title, by, order in groupings:
        table(
            f"3. IV, own less the broker's, in volatility points, by {title}. Own: from the "
            "quote at the event's own time. Sizes: median, 90th, 99th percentile, maximum. At "
            "the broker's price: the own model inverts the price of the event. At the receipt: "
            "the own IV of the moment the event came, as a row would show the two",
            (
                "underlying",
                title,
                "n",
                "median",
                "size",
                "in half spread",
                f"within {IV_NEAR:g}",
                "at the broker's price: median",
                "size",
                "at the receipt: size",
            ),
            (
                (
                    u,
                    name,
                    int(k.sum()),
                    _median(c.d_iv[k]),
                    _sizes(c.d_iv[k]),
                    _within(c.d_iv[k], c.half[k]),
                    _within(c.d_iv[k], IV_NEAR),
                    _median(c.d_iv_at_b[k]),
                    _sizes(c.d_iv_at_b[k]),
                    _sizes(c.d_iv_now[k]),
                )
                for u, name, m in _groups(c, by, order)
                if (k := m & c.both).any()
            ),
            say,
        )
        table(
            f"4. The Greeks, own against the broker's in own units, by {title}. Delta in delta "
            "points (hundredths); gamma, theta and vega as the size of own over the broker's "
            "less one, in percent: median, 90th, 99th percentile, maximum",
            (
                "underlying",
                title,
                "n",
                "delta: median",
                "size",
                f"within {DELTA_NEAR:g}",
                "gamma %",
                "theta %",
                "vega %",
            ),
            (
                (
                    u,
                    name,
                    int(k.sum()),
                    _median(c.d_delta[k]),
                    _sizes(c.d_delta[k]),
                    _within(c.d_delta[k], DELTA_NEAR),
                    _sizes(c.relative["gamma"][k], 1),
                    _sizes(c.relative["theta"][k], 1),
                    _sizes(c.relative["vega"][k], 1),
                )
                for u, name, m in _groups(c, by, order)
                if (k := m & c.both).any()
            ),
            say,
        )

    table(
        "5. The broker's price of an event against the mid of the quote at the event's own "
        "time, in half spreads; and seconds, each as median, 90th, 99th percentile, maximum: "
        "from the event's own time to the look that took it, from its receipt to that look, "
        "the age of the quote at that look, and from the event's own time to the look it is "
        "compared at",
        (
            "underlying",
            "n",
            "price off: median",
            "size",
            "event's own time",
            "since it came",
            "the quote",
            "to the compared look",
        ),
        (
            (
                u,
                int(m.sum()),
                _median(c.price_off[m]),
                _sizes(c.price_off[m]),
                dist(col["event_age"][m].tolist(), 1),
                dist(col["wait"][m].tolist(), 1),
                dist(col["quote_age"][m].tolist(), 1),
                dist(col["gap"][m].tolist(), 1),
            )
            for u, name, m in _groups(c, c.bucket, ())
            if name == "all"
        ),
        say,
    )


# ------------------------------------------------------------------------------ the commands


def print_replay(found: Replayed, speed: float) -> None:
    print(
        f"\n{found.name}: {found.seconds / 60:.1f} minutes replayed at {speed:g} times the pace; "
        f"{found.contracts} contracts with recorded Greeks, {found.underlying.size} events at "
        f"{found.looks} looks; {found.lost} batches lost by the market state's reader"
    )
    if found.lost:
        print("  the replay ran too fast for the reader: the events are a part; lower --speed")
    if not found.contracts:
        print("  the recording holds no Greeks of these symbols: record with --greeks")


async def replay_command(args: argparse.Namespace) -> int:
    own = load_config(args.config)
    recordings = args.recordings or own.paths.data_dir / "surface" / "recordings"
    keep_dir = args.keep or own.paths.data_dir / "greeks" / "study"
    symbols = tuple(s for s in args.symbols.split(",") if s)
    print(f"machine: {machine()}")
    for name in args.names:
        print(f"load before: {load()}")
        with tempfile.TemporaryDirectory(prefix="s3t-greeks-") as directory:
            config = study_config(own, directory=Path(directory), refresh_s=args.refresh)
            found = await replay(
                config,
                recordings / name,
                symbols,
                speed=args.speed,
                every=args.every,
                history_s=args.history,
                max_dte=args.max_dte,
                minutes=args.minutes,
            )
        print(f"load after: {load()}")
        print_replay(found, args.speed)
        tag = f"-{args.tag}" if args.tag else ""
        path = keep_dir / f"{name}{tag}.pkl"
        keep(found, path, note={"speed": args.speed, "every": args.every})
        print(f"kept: {path.name} in the study directory (market data, not for the repository)")
        if found.underlying.size:
            names = np.array(found.underlyings, dtype=object)[found.underlying]
            print_tables(select(Events(names, found.columns), filling=False, gap=args.every))
    return 0


def select(events: Events, *, filling: bool, gap: float) -> Events:
    """The events the tables count: not those of a filling set unless asked for, and not those
    whose own time lies further than ``gap`` seconds from the look they are compared at."""
    unfilled = np.ones(len(events), dtype=bool) if filling else events.columns["filling"] == 0
    near = events.columns["gap"] <= gap
    print(
        f"{len(events)} events: {int((~unfilled).sum())} left out for a filling set, "
        f"{int((unfilled & ~near).sum())} for a look further than {gap:g} s from their own time"
    )
    return events.only(unfilled & near)


def tables_command(args: argparse.Namespace) -> int:
    events = read_kept([Path(p) for p in args.files])
    print_tables(select(events, filling=args.filling, gap=args.gap))
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    r = commands.add_parser("replay")
    r.add_argument("names", nargs="+")
    r.add_argument("--config", type=Path, required=True)
    r.add_argument("--recordings", type=Path)
    r.add_argument("--keep", type=Path)
    r.add_argument("--tag", default="")
    r.add_argument("--symbols", default="SPY,AMD")
    r.add_argument("--speed", type=float, default=10.0)
    r.add_argument("--every", type=float, default=5.0)
    r.add_argument("--history", type=float, default=300.0)
    r.add_argument("--refresh", type=float, default=5.0)
    r.add_argument("--max-dte", type=int, default=MOST_DTE)
    r.add_argument("--minutes", type=float)
    t = commands.add_parser("tables")
    t.add_argument("files", nargs="+")
    t.add_argument("--filling", action="store_true")
    t.add_argument("--gap", type=float, default=5.0)
    args = parser.parse_args(None if argv is None else list(argv))
    if args.command == "replay":
        return asyncio.run(replay_command(args))
    return tables_command(args)


if __name__ == "__main__":
    sys.exit(main())
