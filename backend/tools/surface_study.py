"""The fit of the surface on recordings of real quotes: counts and statistics (WP-1.4, part 2).

    uv run python tools/surface_study.py replay NAME... --config PATH [--recordings DIR]
        [--keep DIR] [--tag TAG] [--symbols SPY,AMD] [--speed 10] [--refresh 5]
        [--max-dte 1100] [--minutes M]
    uv run python tools/surface_study.py tables FILE... [--set KEY=VALUE]...
        [--against KEY=VALUE]... [--every N] [--filling] [--workers 4]

What it is for: a slice of the surface is ``ok`` when its smile is free of arbitrage, whatever
its distance to the quotes, and the market-implied probabilities are read from that smile. Before
they are built, the fit is looked at on whole chains of real quotes: the recordings that
``tools/surface_record.py`` makes, with wings on every expiration.

``replay`` runs the backend on a recording at a multiple of its pace and watches the symbols, so
that the surface service chooses its set, takes the quotes and fits as it does live. It asks as
the recording tool does: the smile of every expiration up to ``--max-dte`` days ahead, the row of
every later one (``surface_record.ask_by_dte``; the application itself asks by need, WP-1.4D).
The service fits every expiration by itself since 2026-12-03; a kept fit says so, and is fitted
again the same way. A file kept before that date is of surfaces fitted together. A pool around
the process pool keeps what every fit was handed. It prints what the fits cost (in the worker,
there and back, on the event loop, with the lag of a 10 ms timer: PRF-05) and writes the kept
inputs to ``--keep`` (default ``<data_dir>/surface/study``), one file per recording. The rates are
those of the configuration's data directory; the state file is a temporary one.

``tables`` reads kept files and prints, by underlying and by time to the settlement:

1. the status and the model of the slices, their flags, the quotes offered, fitted and dropped;
2. the RMSE in volatility points, the share of the fitted range's quotes whose smile price lies
   inside the bid and the ask, and the error in half spreads;
3. the share that is loose at several bounds, and the share whose solver stopped at its limit;
4. for every slice with its own SVI the SSVI smile it would take as a fallback (its theta fitted
   at the surface's shape, between its neighbours'): its RMSE on the same quotes, and the
   largest difference in P(below) to the own smile over the fitted range. It needs surfaces
   fitted together, so it is empty for a replay made since 2026-12-03: an expiration fitted by
   itself takes the shape of its helpers, and the surface has none;
5. the parity forwards: their source, the pairs, the residual, the basis to the model forward and
   its scatter over a recording, the forward of the pair nearest the money alone, the slope of the
   per-strike forwards, and what the scatter moves in a probability;
6. the probability outside the strikes the fit saw.

Without ``--set`` the surfaces are the ones the service fitted in the replay. ``--set`` fits the
kept inputs again with other settings of the fit (``s3t.pricing.surface.Settings``);
``--against`` fits them a second time and prints what differs between the two, slice by slice.
``--every N`` takes every Nth kept fit. A fit that was made while its set was still filling saw
a part of the set only and is left out; ``--filling`` takes those too.

The kept files are market data: they belong in a git-ignored directory. Nothing printed here is a
price or a quote: the output is counts, shares, times, volatility points, basis points and
probabilities.
"""

import argparse
import asyncio
import contextlib
import math
import multiprocessing
import os
import pickle
import sys
import tempfile
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, fields
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from day_measures import machine, summary
from s3t.analysis import surface_task
from s3t.analysis.surface import SurfaceFit, SurfaceUnavailable, Watch
from s3t.broker.replay import ReplayBroker
from s3t.broker.tastytrade.metrics import RECORDING_DECODERS
from s3t.config import Config, SurfaceConfig, load_config
from s3t.pricing import parity, ssvi, svi
from s3t.pricing.black76 import black_greeks, black_iv, black_price
from s3t.pricing.surface import OK, Settings, Slice, SliceInput, Surface, Warm, below
from s3t.system.backend import Time, open_backend
from s3t.system.pool import NumericsPool, Pool
from surface_record import MOST_DTE, ask_by_dte
from surface_timings import Lag

FORMAT = 1
BUCKETS = ((1.5, "0-1 d"), (7.5, "2-7 d"), (30.5, "8-30 d"), (90.5, "31-90 d"), (365.5, "91-365 d"))
LAST_BUCKET = ">365 d"
BOUNDS = (0.25, 0.5, 1.0, 1.5, 2.0)
"""Bounds on the RMSE, in volatility points, at which the share of loose slices is counted."""
LOOSE = 2.5
"""The bound of the application, in percent of the at-the-money IV (`[surface] max_rmse_share`)."""
RELATIVE = (1.0, LOOSE, 5.0)
"""The same as a share of the slice's at-the-money IV, in percent."""
GRID = 41
"""Points over the fitted range at which two smiles are compared."""
BP = 1e4


class Call(NamedTuple):
    """One fit as the service handed it to the pool."""

    at: datetime
    inputs: list[SliceInput]
    warm: Warm | None
    settings: Settings | None
    fitted: surface_task.Fitted
    filling: dict[str, bool]
    """By underlying: whether its set was still filling when the fit was handed over."""
    families: Mapping[str, Sequence[str]] | None = None
    """The helpers of the slices that may take a shape; not None: every expiration was fitted
    by itself (``s3t.pricing.surface.fit_slices``)."""


class Keeping:
    """A pool that passes every task on and keeps the surface fits."""

    def __init__(self, inner: Pool, now: Callable[[], datetime]) -> None:
        self._inner, self._now = inner, now
        self.calls: list[Call] = []
        self.filling: Callable[[], dict[str, bool]] = dict

    async def run(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
        at, filling = self._now(), self.filling()
        result = await self._inner.run(fn, *args, **kwargs)
        if fn is surface_task.fit:
            given: list[Any] = [*args, None]  # the families are the fourth, when given
            families = kwargs.get("families", given[3])
            call = Call(at, list(given[0]), given[1], given[2], result, filling, families)
            self.calls.append(call)
        return result


def study_config(config: Config, *, directory: Path, refresh_s: float) -> Config:
    """The configuration of a replay: the owner's, with a fit every ``refresh_s`` seconds, and
    everything it writes under ``directory``. The data directory stays, for its rates."""
    surface = SurfaceConfig(**{**config.surface.model_dump(), "refresh_s": refresh_s})
    paths = config.paths.model_copy(
        update={"state_file": directory / "state.sqlite", "backup_dir": directory / "backups"}
    )
    return config.model_copy(
        update={
            "paths": paths,
            "store": config.store.model_copy(update={"daily_copy": False}),
            "rates": config.rates.model_copy(update={"download": False}),
            "surface": surface,
        }
    )


@dataclass
class Replayed:
    name: str
    calls: list[Call]
    fits: list[SurfaceFit]
    """What the watches saw; a fit that a later one overtook is not among them."""
    lag_ms: list[float]
    lost: int
    """Batches the market state's reader lost: the replay ran too fast for it."""
    seconds: float
    """Of the recording that were replayed."""
    underlying_of: dict[str, str]
    """The underlying of a slice's key."""
    rates: str
    """Where the rates came from."""


async def _follow(watch: Watch, into: list[SurfaceFit]) -> None:
    number: int | None = 0
    with contextlib.suppress(SurfaceUnavailable):
        while True:
            fit = await watch.next(number)
            number = fit.number
            into.append(fit)


async def replay(
    config: Config,
    directory: Path,
    symbols: Sequence[str],
    *,
    speed: float,
    max_dte: int = MOST_DTE,
    minutes: float | None = None,
    clocks: Time | None = None,
    pool: Pool | None = None,
) -> Replayed:
    """Replay the recording in ``directory`` through the backend with the symbols watched: the
    smiles of the expirations up to ``max_dte`` days ahead, the rows of the later ones.
    ``clocks`` and ``pool`` stand in for the wall clock and the process pool in a test."""
    clocks = clocks or Time()
    broker = ReplayBroker(
        directory, speed=speed, sleep=clocks.sleep, paused=True, old=RECORDING_DECODERS
    )
    own = NumericsPool(config.numerics.workers) if pool is None else None
    keeping = Keeping(pool or own, broker.data_time)  # type: ignore[arg-type]  # one is there
    fits: list[SurfaceFit] = []
    try:
        async with open_backend(config, clocks=clocks, broker=broker, fits=keeping) as backend:
            service = backend.surface
            keeping.filling = lambda: {w.underlying: w.filling for w in service.status().watched}
            watches = [service.watch(symbol) for symbol in symbols]
            for watch, symbol in zip(watches, symbols, strict=True):
                await ask_by_dte(backend, watch, symbol, max_dte)
            followers = [asyncio.create_task(_follow(w, fits)) for w in watches]
            broker.resume()
            limit = None if minutes is None else minutes * 60
            async with Lag() as lag:
                while backend.feed.status().stream.phase != "disconnected":
                    passed = (broker.data_time() - broker.started_at).total_seconds()
                    if limit is not None and passed >= limit:
                        break
                    await clocks.sleep(0.2)
            seconds = (broker.data_time() - broker.started_at).total_seconds()
            lost = backend.market.status().lost
            rates = backend.rates.status(broker.data_time())
            source = "the rate files" if rates.source == "curve" else "the flat rate"
            for task in followers:
                task.cancel()
            await asyncio.gather(*followers, return_exceptions=True)
            for watch in watches:
                watch.release()
    finally:
        if own is not None:
            await own.aclose()
    names = {key: fit.underlying for fit in fits for key in fit.expirations}
    return Replayed(directory.name, keeping.calls, fits, lag.ms, lost, seconds, names, source)


def keep(found: Replayed, path: Path, *, note: dict[str, Any]) -> None:
    """Write the kept fits of a replay. The file is market data."""
    kept = []
    for call in found.calls:
        if not call.inputs:
            continue
        underlying = found.underlying_of.get(call.inputs[0].key)
        if underlying is None:
            continue
        kept.append(
            {
                "underlying": underlying,
                "filling": call.filling.get(underlying, True),
                "at": call.at,
                "inputs": call.inputs,
                "warm": call.warm,
                "settings": call.settings,
                "families": call.families,
                "surface": call.fitted.surface,
                "wall_s": call.fitted.wall_s,
                "cpu_s": call.fitted.cpu_s,
            }
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        pickle.dump({"format": FORMAT, "recording": found.name, "fits": kept, **note}, f)


# ------------------------------------------------------------------------------ the tables


def bucket(tau: float) -> str:
    days = tau * 365
    return next((name for bound, name in BUCKETS if days <= bound), LAST_BUCKET)


BUCKET_ORDER = [name for _, name in BUCKETS] + [LAST_BUCKET]


@dataclass
class Row:
    """One slice of one fit: what the tables count. No price is among the fields."""

    recording: str
    underlying: str
    key: str
    at: datetime
    bucket: str
    status: str
    model: str | None
    at_limit: bool
    butterfly_ok: bool | None
    calendar_ok: bool | None
    quotes: int
    fitted: int
    outliers: int
    rows: int
    """Strikes of the slice in the set."""
    valued: int
    """Of them, with a usable mid on the out-of-the-money side."""
    rmse_pts: float
    own_rmse_pts: float
    """The same from the quotes again, by this tool: all quotes inside the fitted range."""
    inside: float
    """Share of those quotes whose smile price lies inside the bid and the ask."""
    half_spreads: float
    """Median distance of the smile price to the mid, in half spreads."""
    z_low: float
    """The fitted range in at-the-money deviations, below and above the forward."""
    z_high: float
    out_low: float
    """Probability below the lowest and above the highest fitted strike."""
    out_high: float
    atm_iv: float
    fallback_rmse_pts: float
    fallback_inside: float
    fallback_dp: float
    """The largest difference in P(below) between the own smile and the fallback, in the
    fitted range."""
    forward_source: str
    offered: int
    pairs: int
    parity_bp: float
    """The residual of the parity fit, in basis points of the forward."""
    basis_bp: float
    """ln(fitted forward / model forward), basis points."""
    nearest_bp: float
    """The forward of the pair nearest the money alone, against the fitted one."""
    slope: float
    """Of the per-strike forwards against the strike in the band: basis points of the forward
    per 1 % of strike."""
    div_flag: bool | None
    exdiv_near: bool
    dp_per_bp: float
    """What one basis point of the forward moves in P(below the forward)."""
    div_per_bp: float
    """And in the at-the-money IV, in volatility points."""
    butterfly_why: str = ""
    """Of a failed butterfly check: ``g``, ``wing`` (the slope above Lee's bound) or ``w``."""
    calendar_inside: bool | None = None
    """Whether the total variance falls below the smile before it inside the range both fits
    saw; the slice's own flag looks six deviations out, into both extrapolations."""
    calendar_short: float = math.nan
    """By how much at most, as a share of the earlier total variance."""
    beyond_low: "Beyond | None" = None
    beyond_high: "Beyond | None" = None


class Beyond(NamedTuple):
    """The quotes beyond one end of the fitted range against the extrapolated smile."""

    quotes: int
    inside: float
    """Share whose smile price lies inside the bid and the ask."""
    ratio: float
    """Median of the smile price over the mid."""
    error_pts: float
    """Mean of the quoted IV less the smile's, volatility points."""


class Points(NamedTuple):
    """The out-of-the-money quotes of a slice with an IV, as the fit takes them."""

    k: np.ndarray
    iv: np.ndarray
    wt: np.ndarray
    absd: np.ndarray
    strike: np.ndarray
    call: np.ndarray
    bid: np.ndarray
    ask: np.ndarray


def points(inp: SliceInput, forward: float, st: Settings) -> Points:
    """The candidates of a slice from its quotes, written again from the pricing core's public
    functions: the weights are the fit's, the rest is this tool's own reading of the quotes."""
    strike = np.asarray(inp.strike, dtype=np.float64)
    call = strike >= forward
    call_mid, put_mid = parity.mid(inp.call_bid, inp.call_ask), parity.mid(inp.put_bid, inp.put_ask)
    price = np.where(call, call_mid, put_mid)
    bid = np.where(call, inp.call_bid, inp.put_bid)
    ask = np.where(call, inp.call_ask, inp.put_ask)
    ok = np.isfinite(price) & (strike > 0)
    strike, call, price, bid, ask = strike[ok], call[ok], price[ok], bid[ok], ask[ok]
    if strike.size == 0:
        empty = np.zeros(0)
        return Points(empty, empty, empty, empty, empty, empty.astype(bool), empty, empty)
    f, tau, df = (np.full(strike.shape, v) for v in (forward, inp.tau, inp.df))
    iv = black_iv(price, f, strike, tau, df, call).iv
    with np.errstate(invalid="ignore", divide="ignore"):
        greeks = black_greeks(f, strike, tau, df, iv, call)
        good = np.isfinite(iv) & (greeks["vega"] > 0)
        s_iv = (ask - bid) / (2 * greeks["vega"])
        wt = 1 / ((st.noise_volpts / 100) ** 2 + s_iv**2)
    return Points(
        np.log(strike[good] / forward),
        iv[good],
        wt[good],
        np.abs(greeks["delta"][good]),
        strike[good],
        call[good],
        bid[good],
        ask[good],
    )


def _inside(p: Points, m: np.ndarray, inp: SliceInput, forward: float, smile_iv: np.ndarray):
    """The share of the quotes ``m`` whose smile price lies inside the bid and the ask, and the
    median distance to the mid in half spreads."""
    n = int(m.sum())
    if n == 0:
        return math.nan, math.nan
    f, tau, df = (np.full(n, v) for v in (forward, inp.tau, inp.df))
    price = black_price(f, p.strike[m], tau, df, smile_iv, p.call[m])
    bid, ask = p.bid[m], p.ask[m]
    inside = float(np.mean((price >= bid) & (price <= ask)))
    with np.errstate(invalid="ignore", divide="ignore"):
        halves = np.abs(price - (bid + ask) / 2) / ((ask - bid) / 2)
    halves = halves[np.isfinite(halves)]
    return inside, float(np.median(halves)) if halves.size else math.nan


def _beyond(p: Points, m: np.ndarray, s: Slice, inp: SliceInput) -> Beyond | None:
    n = int(m.sum())
    if n == 0:
        return None
    smile_iv = np.sqrt(np.maximum(s.w(p.k[m])[0], 0.0) / s.tau)
    f, tau, df = (np.full(n, v) for v in (s.forward, inp.tau, inp.df))
    price = black_price(f, p.strike[m], tau, df, smile_iv, p.call[m])
    bid, ask = p.bid[m], p.ask[m]
    return Beyond(
        n,
        float(np.mean((price >= bid) & (price <= ask))),
        float(np.median(price / ((bid + ask) / 2))),
        float(np.mean(p.iv[m] - smile_iv)) * 100,
    )


def _calendar_inside(before: Slice, s: Slice) -> tuple[bool | None, float]:
    lo, hi = max(before.k_min, s.k_min), min(before.k_max, s.k_max)
    if not (math.isfinite(lo) and math.isfinite(hi) and hi > lo):
        return None, math.nan
    kk = np.linspace(lo, hi, GRID)
    earlier, later = before.w(kk)[0], s.w(kk)[0]
    short = float(np.max((earlier - later) / np.maximum(earlier, 1e-12)))
    return bool(short > 1e-3), max(short, 0.0)


def _forward_checks(inp: SliceInput, forward: float, band: float) -> tuple[float, float]:
    """This tool's own two readings of parity: the forward of the pair nearest the money alone,
    against ``forward`` in basis points, and the slope of the per-strike forwards against the
    strike inside the band, in basis points of the forward per 1 % of strike."""
    strike = np.asarray(inp.strike, dtype=np.float64)
    y = parity.mid(inp.call_bid, inp.call_ask) - parity.mid(inp.put_bid, inp.put_ask)
    ok = np.isfinite(y) & (strike > 0)
    strike, y = strike[ok], y[ok]
    if strike.size == 0 or not (math.isfinite(forward) and forward > 0):
        return math.nan, math.nan
    each = strike + y / inp.df
    i = int(np.argmin(np.abs(y)))
    nearest = float(np.log(each[i] / forward) * BP) if each[i] > 0 else math.nan
    near = np.abs(strike / forward - 1) < band
    slope = math.nan
    if int(near.sum()) >= 4:
        fitted = np.polyfit(strike[near] / forward, each[near] / forward, 1)
        slope = float(fitted[0]) * BP / 100
    return nearest, slope


def _fallback(s: Slice, surface: Surface, p: Points, fit_ok: np.ndarray, st: Settings):
    """The SSVI smile an ``ok`` slice would take: theta from its own quotes at the surface's
    shape, between the thetas of the other slices with an own fit. The shape is the one fitted
    with this slice among the others, so the comparison flatters the fallback a little."""
    if surface.shape is None or not fit_ok.any():
        return None
    shape = np.array(surface.shape, dtype=np.float64)
    theta = ssvi.fit_theta(p.k[fit_ok], p.iv[fit_ok], p.wt[fit_ok], s.tau, shape)
    others = [(o.tau, o.theta) for o in surface.slices if o.status == OK and o is not s and o.theta]
    lo = max((th for tau, th in others if tau < s.tau), default=0.0)
    hi = min((th for tau, th in others if tau > s.tau), default=math.inf)
    theta = float(np.clip(theta, lo, hi)) if lo <= hi else float(theta)
    return lambda k: ssvi.w_derivs(theta, shape, np.asarray(k, dtype=np.float64))


def rows_of(recording: str, underlying: str, at: datetime, inputs: Sequence[SliceInput],
            surface: Surface, st: Settings) -> list[Row]:  # fmt: skip
    by_key = {inp.key: inp for inp in inputs}
    found: list[Row] = []
    nan = math.nan
    before: Slice | None = None
    for s in surface.slices:
        inp = by_key[s.key]
        strike = np.asarray(inp.strike, dtype=np.float64)
        has_forward = math.isfinite(s.forward) and s.forward > 0
        call_side = strike >= s.forward if has_forward else np.zeros(strike.shape, dtype=bool)
        mids = np.where(
            call_side,
            parity.mid(inp.call_bid, inp.call_ask),
            parity.mid(inp.put_bid, inp.put_ask),
        )
        valued = int(np.isfinite(mids).sum()) if has_forward else 0
        row = Row(
            recording=recording, underlying=underlying, key=s.key, at=at, bucket=bucket(s.tau),
            status=s.status, model=s.model, at_limit=s.at_limit,
            butterfly_ok=None if s.butterfly is None else s.butterfly.ok,
            calendar_ok=s.calendar_ok, quotes=s.quotes, fitted=s.fitted, outliers=s.outliers,
            rows=int(strike.size), valued=valued,
            rmse_pts=s.rmse * 100, own_rmse_pts=nan, inside=nan, half_spreads=nan,
            z_low=nan, z_high=nan, out_low=nan, out_high=nan, atm_iv=s.atm_iv,
            fallback_rmse_pts=nan, fallback_inside=nan, fallback_dp=nan,
            forward_source=s.forward_source,
            offered=0 if s.parity is None else s.parity.offered,
            pairs=0 if s.parity is None else s.parity.pairs,
            parity_bp=nan, basis_bp=nan, nearest_bp=nan, slope=nan,
            div_flag=None if s.parity is None else s.parity.div_flag,
            exdiv_near=inp.exdiv_near, dp_per_bp=nan, div_per_bp=nan,
        )  # fmt: skip
        found.append(row)
        if not has_forward:
            continue
        if s.parity is not None and math.isfinite(s.parity.rmse):
            row.parity_bp = s.parity.rmse / s.forward * BP
        if s.forward_source == parity.PARITY and s.forward_model > 0:
            row.basis_bp = math.log(s.forward / s.forward_model) * BP
        row.nearest_bp, row.slope = _forward_checks(inp, s.forward, st.band)
        if s.model is None or not math.isfinite(s.k_min):
            continue
        if s.butterfly is not None and not s.butterfly.ok:
            g_fails, steep = s.butterfly.min_g < svi.G_TOL, s.butterfly.wing > svi.LEE
            row.butterfly_why = "g" if g_fails else "wing" if steep else "w"
        if before is not None:
            row.calendar_inside, row.calendar_short = _calendar_inside(before, s)
        before = s
        p = points(inp, s.forward, st)
        in_range = (p.k >= s.k_min - 1e-12) & (p.k <= s.k_max + 1e-12)
        row.beyond_low = _beyond(p, p.k < s.k_min - 1e-12, s, inp)
        row.beyond_high = _beyond(p, p.k > s.k_max + 1e-12, s, inp)
        fit_ok = p.absd >= st.min_abs_delta
        m = in_range & fit_ok
        w = s.w(p.k[m])[0]
        smile_iv = np.sqrt(np.maximum(w, 0.0) / s.tau)
        if m.any():
            row.own_rmse_pts = float(np.sqrt(np.mean((p.iv[m] - smile_iv) ** 2))) * 100
        row.inside, row.half_spreads = _inside(p, m, inp, s.forward, smile_iv)
        w0, wp0, _ = (float(v) for v in s.w(0.0))
        sd = math.sqrt(max(w0, 1e-12))
        row.z_low, row.z_high = s.k_min / sd, s.k_max / sd
        edge = np.array([s.k_min, s.k_max])
        we, wpe, _ = s.w(edge)
        q = below(edge, we, wpe)
        row.out_low, row.out_high = float(q[0]), float(1 - q[1])
        # One basis point of the forward: the density at the forward, per unit of log-moneyness.
        d2 = -sd / 2
        density = math.exp(-d2 * d2 / 2) / math.sqrt(2 * math.pi * w0)
        row.dp_per_bp = density / BP
        row.div_per_bp = abs(wp0) / (2 * s.tau * max(s.atm_iv, 1e-9)) / BP * 100
        if s.status == OK:
            smile = _fallback(s, surface, p, fit_ok, st)
            if smile is not None:
                fw = smile(p.k[m])[0]
                fiv = np.sqrt(np.maximum(fw, 0.0) / s.tau)
                if m.any():
                    row.fallback_rmse_pts = float(np.sqrt(np.mean((p.iv[m] - fiv) ** 2))) * 100
                row.fallback_inside = _inside(p, m, inp, s.forward, fiv)[0]
                kk = np.linspace(s.k_min, s.k_max, GRID)
                own_w, own_wp, _ = s.w(kk)
                fb_w, fb_wp, _ = smile(kk)
                row.fallback_dp = float(
                    np.max(np.abs(below(kk, own_w, own_wp) - below(kk, fb_w, fb_wp)))
                )
    return found


def differences(a: Surface, b: Surface) -> list[tuple[str, float, str, str, float, float, float]]:
    """Per slice of two fits of the same inputs: the bucket's time, the two statuses, the
    difference of the RMSE, and where both have a smile the largest difference in IV (volatility
    points) and in P(below) over the range both fitted."""
    found = []
    for s, t in zip(a.slices, b.slices, strict=True):
        d_iv = d_p = math.nan
        if s.model is not None and t.model is not None:
            lo, hi = max(s.k_min, t.k_min), min(s.k_max, t.k_max)
            if math.isfinite(lo) and math.isfinite(hi) and hi > lo:
                kk = np.linspace(lo, hi, GRID)
                sw, swp, _ = s.w(kk)
                tw, twp, _ = t.w(kk)
                first = np.sqrt(np.maximum(sw, 0) / s.tau)
                second = np.sqrt(np.maximum(tw, 0) / t.tau)
                d_iv = float(np.max(np.abs(first - second))) * 100
                d_p = float(np.max(np.abs(below(kk, sw, swp) - below(kk, tw, twp))))
        found.append((s.key, s.tau, s.status, t.status, (t.rmse - s.rmse) * 100, d_iv, d_p))
    return found


def settings_of(pairs: Sequence[str]) -> Settings:
    kinds = {f.name: f.type for f in fields(Settings)}
    values: dict[str, Any] = {}
    for pair in pairs:
        key, _, text = pair.partition("=")
        if key not in kinds:
            raise SystemExit(f"--set {key}: the fit's settings are {', '.join(kinds)}")
        values[key] = int(text) if kinds[key] in (int, "int") else float(text)
    return Settings(**values)


type _Job = tuple[list[SliceInput], Warm | None, Settings, Mapping[str, Sequence[str]] | None]


def _refit(job: _Job) -> surface_task.Fitted:
    return surface_task.fit(*job)


def refit(kept: Sequence[dict[str, Any]], st: Settings, workers: int) -> list[surface_task.Fitted]:
    """The kept inputs fitted again with ``st``, each from the warm start it had and in the way
    it was fitted: every expiration by itself where the service did so, and the surface
    together for a file kept before 2026-12-03."""
    jobs: list[_Job] = [(k["inputs"], k["warm"], st, k.get("families")) for k in kept]
    if workers <= 1:
        return [_refit(j) for j in jobs]
    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=workers, mp_context=context) as pool:
        return list(pool.map(_refit, jobs, chunksize=1))


# ------------------------------------------------------------------------------ printing


def _q(values: Iterable[float], q: float) -> float:
    a = np.array([v for v in values if math.isfinite(v)], dtype=np.float64)
    return float(np.quantile(a, q)) if a.size else math.nan


def dist(values: Iterable[float], digits: int = 2) -> str:
    """Median, 90th and 99th percentile and maximum of the finite values."""
    v = [x for x in values if math.isfinite(x)]
    if not v:
        return "-"
    return " ".join(f"{_q(v, q):.{digits}f}" for q in (0.5, 0.9, 0.99, 1.0))


def share(flags: Iterable[bool]) -> str:
    f = list(flags)
    return "-" if not f else f"{100 * sum(f) / len(f):.1f}%"


def relative(r: Row) -> float:
    """The RMSE of a slice as a share of its at-the-money IV, in percent."""
    return r.rmse_pts / r.atm_iv if r.atm_iv > 0 else math.nan


def _groups(rows: Sequence[Row]) -> list[tuple[str, str, list[Row]]]:
    by: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for r in rows:
        by[(r.underlying, r.bucket)].append(r)
        by[(r.underlying, "all")].append(r)
    order = [*BUCKET_ORDER, "all"]
    return [
        (u, b, by[(u, b)])
        for u in sorted({r.underlying for r in rows})
        for b in order
        if (u, b) in by
    ]


def _table(title: str, head: Sequence[str], lines: Iterable[Sequence[object]], say) -> None:
    lines = [[str(c) for c in line] for line in lines]
    widths = [max([len(h), *(len(line[i]) for line in lines)]) for i, h in enumerate(head)]
    say(f"\n{title}")
    say("  ".join(h.ljust(w) for h, w in zip(head, widths, strict=True)))
    for line in lines:
        say("  ".join(c.ljust(w) for c, w in zip(line, widths, strict=True)))


def print_tables(rows: Sequence[Row], say: Callable[[str], None] = print) -> None:
    groups = _groups(rows)
    slices = {(r.recording, r.underlying, r.key) for r in rows}
    say(
        f"\n{len(rows)} slice fits of {len(slices)} slices by recording, "
        f"{len({(r.recording, r.underlying, r.at) for r in rows})} surfaces"
    )

    def count(g: Sequence[Row], status: str) -> int:
        return sum(r.status == status for r in g)

    _table(
        "1. Status and model (counts of slice fits; medians of quotes)",
        ("underlying", "to expiry", "n", "ok", "sparse", "fail", "none", "svi", "ssvi",
         "no smile", "butterfly fails", "by g", "by the wing", "calendar flag",
         "calendar, inside the range", "rows", "valued", "quotes", "fitted", "dropped"),
        (
            (u, b, len(g), count(g, "ok"), count(g, "sparse"), count(g, "fail"),
             count(g, "none"), sum(r.model == "svi" for r in g),
             sum(r.model == "ssvi" for r in g), sum(r.model is None for r in g),
             sum(r.butterfly_ok is False for r in g), sum(r.butterfly_why == "g" for r in g),
             sum(r.butterfly_why == "wing" for r in g), sum(r.calendar_ok is False for r in g),
             sum(r.calendar_inside is True for r in g),
             f"{_q((r.rows for r in g), 0.5):.0f}", f"{_q((r.valued for r in g), 0.5):.0f}",
             f"{_q((r.quotes for r in g), 0.5):.0f}", f"{_q((r.fitted for r in g), 0.5):.0f}",
             f"{np.mean([r.outliers for r in g]):.2f}")
            for u, b, g in groups
        ),
        say,
    )  # fmt: skip

    def smiles(g: Sequence[Row], model: str | None = None) -> list[Row]:
        return [r for r in g if r.model is not None and (model is None or r.model == model)]

    _table(
        "2. Distance to the quotes, slices with a smile (median, p90, p99, max)",
        ("underlying", "to expiry", "model", "n", "RMSE, vol pts", "the tool's own RMSE",
         "RMSE, % of the ATM IV", "inside bid-ask, share of quotes", "to the mid, half spreads"),
        (
            (u, b, model, len(m), dist(r.rmse_pts for r in m), dist(r.own_rmse_pts for r in m),
             dist(relative(r) for r in m), dist(r.inside for r in m),
             dist(r.half_spreads for r in m))
            for u, b, g in groups
            for model in ("svi", "ssvi")
            if (m := smiles(g, model))
        ),
        say,
    )  # fmt: skip
    _table(
        "3. Loose at a bound (RMSE above it: vol pts, then % of the ATM IV), and the solver at "
        "its limit",
        ("underlying", "to expiry", "model", "n", *(f"> {b:g}" for b in BOUNDS),
         *(f"> {b:g}%" for b in RELATIVE), "at the limit"),
        (
            (u, b, model, len(m), *(share(r.rmse_pts > bound for r in m) for bound in BOUNDS),
             *(share(relative(r) > bound for r in m) for bound in RELATIVE),
             share(r.at_limit for r in m))
            for u, b, g in groups
            for model in ("svi", "ssvi")
            if (m := smiles(g, model))
        ),
        say,
    )  # fmt: skip

    def own(g: Sequence[Row]) -> list[Row]:
        return [r for r in g if r.status == "ok" and math.isfinite(r.fallback_rmse_pts)]

    def closer(m: Sequence[Row]) -> str:
        return share(r.fallback_rmse_pts < r.own_rmse_pts for r in m)

    lines = []
    for u, b, g in groups:
        m = own(g)
        if not m:
            continue
        loose = [r for r in m if relative(r) > LOOSE]
        lines.append(
            (u, b, len(m), dist(r.own_rmse_pts for r in m), dist(r.fallback_rmse_pts for r in m),
             dist(r.inside for r in m), dist(r.fallback_inside for r in m), closer(m),
             dist((r.fallback_dp * 100 for r in m), 2), len(loose),
             closer(loose) if loose else "-",
             dist(r.fallback_rmse_pts - r.own_rmse_pts for r in loose) if loose else "-")
        )  # fmt: skip
    _table(
        "4. The fallback (SSVI) against the own fit, slices with an own SVI",
        ("underlying", "to expiry", "n", "own RMSE", "fallback RMSE", "own inside",
         "fallback inside", "fallback closer", "largest dP(below), points", "loose (above 2.5%)",
         "of them fallback closer", "fallback less own RMSE, loose"),
        lines,
        say,
    )  # fmt: skip

    scatter: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    for r in sorted(rows, key=lambda r: r.at):
        if math.isfinite(r.basis_bp):
            scatter[(r.recording, r.underlying, r.key)].append(r.basis_bp)
    noise: dict[tuple[str, str], list[tuple[float, float, float, float]]] = defaultdict(list)
    per_key = {(r.recording, r.underlying, r.key): r for r in rows if math.isfinite(r.dp_per_bp)}
    for key, values in scatter.items():
        if len(values) < 5:
            continue
        a = np.array(values)
        step = float(np.std(np.diff(a)) / math.sqrt(2))
        r = per_key.get(key)
        if r is None:
            continue
        item = (float(np.std(a)), step, step * r.dp_per_bp * 100, step * r.div_per_bp)
        noise[(r.underlying, r.bucket)].append(item)
        noise[(r.underlying, "all")].append(item)
    _table(
        "5a. The parity forwards (median, p90, p99, max)",
        ("underlying", "to expiry", "n", "parity", "model", "none", "pairs used", "of offered",
         "residual, bp", "basis to the model, bp", "nearest pair alone, bp",
         "slope, bp per 1% strike", "dividend flag", "ex-date near"),
        (
            (u, b, len(g), sum(r.forward_source == "parity" for r in g),
             sum(r.forward_source == "model" for r in g),
             sum(r.forward_source == "none" for r in g),
             f"{_q((r.pairs for r in g), 0.5):.0f}", f"{_q((r.offered for r in g), 0.5):.0f}",
             dist((r.parity_bp for r in g), 1), dist((r.basis_bp for r in g), 1),
             dist((abs(r.nearest_bp) for r in g), 1), dist((r.slope for r in g), 1),
             f"{sum(r.div_flag is True for r in g)} of {sum(r.div_flag is not None for r in g)}",
             sum(r.exdiv_near for r in g))
            for u, b, g in groups
        ),
        say,
    )  # fmt: skip
    _table(
        "5b. The scatter of the basis over a recording, per slice (median, p90, p99, max)",
        ("underlying", "to expiry", "slices", "deviation, bp", "from fit to fit, bp",
         "moves P(below forward), points", "moves the ATM IV, vol pts"),
        (
            (u, b, len(noise[(u, b)]), dist((n[0] for n in noise[(u, b)]), 2),
             dist((n[1] for n in noise[(u, b)]), 2), dist((n[2] for n in noise[(u, b)]), 3),
             dist((n[3] for n in noise[(u, b)]), 3))
            for u, b, _ in groups
            if noise.get((u, b))
        ),
        say,
    )  # fmt: skip
    _table(
        "6. The fitted range and the probability outside it (median, p90, p99, max)",
        ("underlying", "to expiry", "n", "lowest strike, deviations", "highest, deviations",
         "P below the range, %", "P above the range, %", "ATM IV, %"),
        (
            (u, b, len(m), dist(r.z_low for r in m), dist(r.z_high for r in m),
             dist(r.out_low * 100 for r in m), dist(r.out_high * 100 for r in m),
             dist((r.atm_iv * 100 for r in m), 1))
            for u, b, g in groups
            if (m := smiles(g))
        ),
        say,
    )  # fmt: skip
    _beyond_table(groups, say)


def _beyond_table(groups: Sequence[tuple[str, str, list[Row]]], say) -> None:
    lines = []
    for u, b, g in groups:
        for side, name in (("beyond_low", "below"), ("beyond_high", "above")):
            found = [x for r in g if (x := getattr(r, side)) is not None]
            if not found:
                continue
            lines.append(
                (u, b, name, len(found), sum(x.quotes for x in found),
                 dist(x.inside for x in found), dist(x.ratio for x in found),
                 dist(x.error_pts for x in found))
            )  # fmt: skip
    _table(
        "6b. The quotes beyond the fitted range against the extrapolated smile (median, p90, "
        "p99, max over the slices)",
        ("underlying", "to expiry", "side", "slices", "quotes", "inside bid-ask, share",
         "smile price over the mid", "quoted IV less the smile's, vol pts"),
        lines,
        say,
    )  # fmt: skip
    short = [
        (u, b, sum(r.calendar_inside is True for r in g),
         dist((r.calendar_short * 100 for r in g if r.calendar_inside), 2))
        for u, b, g in groups
        if any(r.calendar_inside for r in g)
    ]  # fmt: skip
    _table(
        "6c. Total variance below the slice before it, inside the range both fits saw",
        ("underlying", "to expiry", "slice fits", "short by, % of the earlier variance"),
        short,
        say,
    )


def print_differences(kept: Sequence[dict[str, Any]], first: Sequence[surface_task.Fitted],
                      second: Sequence[surface_task.Fitted],
                      say: Callable[[str], None] = print) -> None:  # fmt: skip
    by: dict[tuple[str, str], list[tuple[str, str, float, float, float]]] = defaultdict(list)
    for k, a, b in zip(kept, first, second, strict=True):
        for _, tau, sa, sb, d_rmse, d_iv, d_p in differences(a.surface, b.surface):
            for name in (bucket(tau), "all"):
                by[(k["underlying"], name)].append((sa, sb, d_rmse, d_iv, d_p))
    order = [*BUCKET_ORDER, "all"]
    lines = []
    for u in sorted({key[0] for key in by}):
        for b in order:
            g = by.get((u, b))
            if not g:
                continue
            changed = sum(x[0] != x[1] for x in g)
            lines.append(
                (u, b, len(g), changed, dist(x[2] for x in g), dist(x[3] for x in g),
                 dist((x[4] * 100 for x in g), 3))
            )  # fmt: skip
    _table(
        "The second fit against the first, slice by slice (median, p90, p99, max)",
        ("underlying", "to expiry", "n", "status changed", "RMSE second less first, vol pts",
         "largest dIV, vol pts", "largest dP(below), points"),
        lines,
        say,
    )  # fmt: skip
    for name, fits in (("first", first), ("second", second)):
        by_u: dict[str, list[float]] = defaultdict(list)
        for k, f in zip(kept, fits, strict=True):
            by_u[k["underlying"]].append(f.wall_s * 1000)
        for u, ms in sorted(by_u.items()):
            show(f"{name} fit of {u}: a surface, in a worker", ms, "ms")


def show(name: str, values: Sequence[float], unit: str) -> None:
    s = summary(values)
    if not s["n"]:
        print(f"{name:52} none")
        return
    print(
        f"{name:52} median {s['median']:9.2f}  p95 {s['p95']:9.2f}  max {s['max']:9.2f} {unit}"
        f"  (n {s['n']})"
    )


def load() -> str:
    return ", ".join(f"{x:.2f}" for x in os.getloadavg())


# ------------------------------------------------------------------------------ the commands


def print_replay(found: Replayed, speed: float) -> None:
    print(
        f"\nrecording {found.name}: {found.seconds / 60:.1f} minutes replayed at {speed:g} times "
        f"its pace, {len(found.calls)} fits handed to the pool, rates from {found.rates}; "
        f"batches the market state lost: {found.lost}"
    )
    by: dict[str, list[Call]] = defaultdict(list)
    for call in found.calls:
        if call.inputs:
            by[found.underlying_of.get(call.inputs[0].key, "?")].append(call)
    seen: dict[str, list[SurfaceFit]] = defaultdict(list)
    for fit in found.fits:
        seen[fit.underlying].append(fit)
    for u, calls in sorted(by.items()):
        slices = len(calls[-1].inputs)
        warm = [c for c in calls if c.warm is not None]
        cold = [c for c in calls if c.warm is None]
        name = f"{u} ({slices} slices): a fit in the worker, warm"
        show(name, [c.fitted.wall_s * 1000 for c in warm], "ms")
        show("  the worker's CPU", [c.fitted.cpu_s * 1000 for c in warm], "ms")
        show("  per slice", [c.fitted.wall_s * 1000 / len(c.inputs) for c in warm], "ms")
        show("  the first fits, without a start", [c.fitted.wall_s * 1000 for c in cold], "ms")
        fits = seen.get(u, [])
        show("  there and back, on the loop", [f.took_s * 1000 for f in fits], "ms")
        show("  loop: quotes to inputs", [f.gather_s * 1000 for f in fits], "ms")
        show("  loop: the set chosen again", [f.select_s * 1000 for f in fits], "ms")
        if fits:
            last = fits[-1]
            print(f"  the last fit took {last.values} option quotes, {last.not_live} not live")
    show("lag of the 10 ms timer on the event loop", found.lag_ms, "ms")


async def replay_command(args: argparse.Namespace) -> int:
    own = load_config(args.config)
    recordings = args.recordings or own.paths.data_dir / "surface" / "recordings"
    keep_dir = args.keep or own.paths.data_dir / "surface" / "study"
    symbols = tuple(s for s in args.symbols.split(",") if s)
    print(f"machine: {machine()}")
    for name in args.names:
        print(f"load before: {load()}")
        with tempfile.TemporaryDirectory(prefix="s3t-study-") as directory:
            config = study_config(own, directory=Path(directory), refresh_s=args.refresh)
            found = await replay(
                config,
                recordings / name,
                symbols,
                speed=args.speed,
                max_dte=args.max_dte,
                minutes=args.minutes,
            )
        print(f"load after: {load()}")
        print_replay(found, args.speed)
        tag = f"-{args.tag}" if args.tag else ""
        path = keep_dir / f"{name}{tag}.pkl"
        note = {"speed": args.speed, "max_dte": args.max_dte, "refresh_s": args.refresh}
        keep(found, path, note=note)
        print(f"kept: {path.name} in the study directory (market data, not for the repository)")
    return 0


def read_kept(
    paths: Sequence[Path], every: int, filling: bool = False
) -> tuple[list[dict[str, Any]], list[str]]:
    """The kept fits of some files with the name of each one's recording. A fit made while its
    set was still filling is left out unless ``filling`` is given: it saw a part of the set."""
    kept: list[dict[str, Any]] = []
    names: list[str] = []
    for path in paths:
        with path.open("rb") as f:
            found = pickle.load(f)  # noqa: S301  # the tool's own file, from the owner's directory
        if found.get("format") != FORMAT:
            raise SystemExit(f"{path.name}: not a file of this tool's format {FORMAT}")
        fits = [k for k in found["fits"] if filling or not k["filling"]]
        print(f"{path.name}: {len(fits)} of {len(found['fits'])} fits, the rest while filling")
        fits = fits[:: max(1, every)]
        kept.extend(fits)
        names.extend([found["recording"]] * len(fits))
    return kept, names


def tables_command(args: argparse.Namespace) -> int:
    print(f"machine: {machine()}")
    kept, names = read_kept([Path(p) for p in args.files], args.every, args.filling)
    print(f"load before: {load()}")
    st = settings_of(args.set or [])
    if args.set:
        print(f"fitted again with {args.set}")
        fitted = refit(kept, st, args.workers)
    else:
        fitted = [surface_task.Fitted(k["surface"], k["wall_s"], k["cpu_s"]) for k in kept]
    rows: list[Row] = []
    for k, name, f in zip(kept, names, fitted, strict=True):
        rows.extend(rows_of(name, k["underlying"], k["at"], k["inputs"], f.surface, st))
    print_tables(rows)
    if args.against:
        other = settings_of([*(args.set or []), *args.against])
        print(f"\nfitted a second time with {args.against}")
        started = time.perf_counter()
        second = refit(kept, other, args.workers)
        print(f"({time.perf_counter() - started:.0f} s for {len(kept)} surfaces)")
        if not args.set:  # the first fit's times are the replay's, under its load: fit again
            fitted = refit(kept, st, args.workers)
        print_differences(kept, fitted, second)
    print(f"load after: {load()}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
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
    r.add_argument("--refresh", type=float, default=5.0)
    r.add_argument("--max-dte", type=int, default=MOST_DTE)
    r.add_argument("--minutes", type=float)
    t = commands.add_parser("tables")
    t.add_argument("files", nargs="+")
    t.add_argument("--set", action="append")
    t.add_argument("--against", action="append")
    t.add_argument("--every", type=int, default=1)
    t.add_argument("--filling", action="store_true")
    t.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)
    if args.command == "replay":
        return asyncio.run(replay_command(args))
    return tables_command(args)


if __name__ == "__main__":
    sys.exit(main())
