"""Live read-only check: when the feed's open interest turns to the new day (SUB-06; WP-1.5).

    uv run python tools/interest_check.py --until "2026-12-08 09:40" [--config PATH]
                                          [--symbols SPY,SPX] [--renew 30] [--fake]
    uv run python tools/interest_check.py --summary FILE

A stated check, for the owner to allow: one stream session that is held until a New York
time, 22 subscriptions with the defaults, and one chain read per underlying. It asks the
Summary of a few options near the money of each underlying (5 strikes, calls and puts, of the
first expiration at least 10 days ahead) and the Trade of each underlying as a control that
the session lives. The feed pushes a summary when one of its fields changes; so that a turn
which it does not push is still seen, the summaries are let go and asked again every
``--renew`` minutes: a subscription gives its current value at once (note B).

It goes through the feed (``s3t.subs``), which sends the subscriptions again after a lost
session. It places no order and changes nothing (GEN-01).

**Output** in ``<data_dir>/measurements/`` (git-ignored, GEN-07): ``interest-<date>-<HHMM>.jsonl``.
One line per summary event with its receipt time, the contract, the day the summary is of and
the open interest; a line per renewal, per phase of the stream and per hour (the control's
count of trades). It is market data and stays there.

``--summary FILE`` reads such a file and prints, by New York time and root, when the day and
when the open interest of how many contracts changed, and how each change was seen: pushed by
the feed, or found at a renewal; how many events came between a contract's turn of the day and
its turn of the open interest, and how many of them carried the figure of before; the sessions
of the stream. Times and counts only. ``--fake`` tries the tool on the synthetic market, with
``--minutes`` in place of ``--until``.
"""

import argparse
import asyncio
import json
import logging
import os
import re
import shutil
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TextIO
from zoneinfo import ZoneInfo

from s3t.broker.fake.broker import FakeBroker
from s3t.broker.instruments import OptionChain
from s3t.broker.interface import (
    Broker,
    BrokerError,
    EventBatch,
    EventType,
    StreamState,
    Sub,
    Summary,
    Trade,
)
from s3t.broker.tastytrade.broker import from_config
from s3t.config import load_config
from s3t.instants import day_of
from s3t.secrets import install_redaction
from s3t.subs.feed import Priority
from s3t.subs.local import LocalFeed

NY = ZoneInfo("America/New_York")
STRIKES = 5
DAYS_AHEAD = 10
MOST = 60
"""Subscriptions at most on the live broker: the check is small by its statement."""
AWAKE = "S3T_INTEREST_AWAKE"


def ny(at: datetime) -> str:
    return at.astimezone(NY).strftime("%Y-%m-%d %H:%M:%S")


def contracts(chain: OptionChain, price: float, today: datetime) -> tuple[str, list[str]]:
    """The stream symbols of the calls and puts nearest the money of the first expiration at
    least ``DAYS_AHEAD`` days ahead, the PM-settled one of a day first, and its name."""
    first = today.astimezone(NY).date() + timedelta(days=DAYS_AHEAD)
    ahead = [e for e in chain.expirations if e.expiration_date >= first and e.standard]
    if not ahead:
        return "", []
    day = min(e.expiration_date for e in ahead)
    of_day = sorted((e for e in ahead if e.expiration_date == day), key=lambda e: e.settlement)
    chosen = of_day[-1]  # "pm" sorts after "am"
    return f"{chosen.root} {day.isoformat()}", chosen.streams(chosen.nearest(price, STRIKES))


class Log:
    """The lines of the check, written and flushed one by one."""

    def __init__(self, file: TextIO) -> None:
        self._file = file

    def write(self, kind: str, at: datetime, **more: Any) -> None:
        line = {"kind": kind, "at": at.isoformat(), "ny": ny(at), **more}
        self._file.write(json.dumps(line) + "\n")
        self._file.flush()


async def run(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    symbols = [s for s in args.symbols.split(",") if s]
    fake = FakeBroker() if args.fake else None
    broker: Broker = fake or from_config(config)
    started = datetime.now(UTC)
    if args.fake:
        until = started + timedelta(minutes=args.minutes)
    else:
        until = datetime.strptime(args.until, "%Y-%m-%d %H:%M").replace(tzinfo=NY)
        if until <= started:
            print("FAILED: --until is not ahead")
            await broker.aclose()
            return 1
    directory = config.paths.data_dir / "measurements"
    directory.mkdir(parents=True, exist_ok=True)
    name = f"interest-{started.astimezone(NY):%Y%m%d-%H%M}{'-fake' if args.fake else ''}.jsonl"
    path = directory / name

    feed = LocalFeed(broker, config.subscriptions)
    demand = feed.consumer("interest-check", Priority.VIEWS, hold=False)
    prices: dict[str, float] = {}
    trades: Counter[str] = Counter()
    events = 0

    with path.open("a", encoding="utf-8") as file:
        log = Log(file)

        async def read() -> None:
            nonlocal events
            async for item in feed.reader("interest-check"):
                if isinstance(item, StreamState):
                    log.write("stream", item.at, phase=item.phase, reason=item.reason)
                if not isinstance(item, EventBatch):
                    continue
                for row in item.rows():
                    if isinstance(row, Trade):
                        trades[row.symbol] += 1
                        if row.price == row.price:
                            prices.setdefault(row.symbol, row.price)
                    elif isinstance(row, Summary):
                        events += 1
                        day = day_of(row.day)
                        interest = row.open_interest
                        log.write(
                            "summary",
                            item.received_at,
                            symbol=row.symbol,
                            day=None if day is None else day.isoformat(),
                            open_interest=interest if interest == interest else None,
                        )

        reader = asyncio.create_task(read())
        ticker = asyncio.create_task(fake.dxlink.run()) if fake is not None else None
        try:
            feed.start()
            chains = {symbol: await broker.option_chain(symbol) for symbol in symbols}
            control = [Sub(symbol, EventType.TRADE) for symbol in symbols]
            demand.set(control)
            for _ in range(300):
                if all(symbol in prices for symbol in symbols):
                    break
                await asyncio.sleep(0.1)
            summaries: list[Sub] = []
            chosen: dict[str, str] = {}
            for symbol in symbols:
                if symbol not in prices:
                    print(f"no trade price for {symbol}: its options are left out")
                    continue
                chosen[symbol], streams = contracts(chains[symbol], prices[symbol], started)
                summaries += [Sub(stream, EventType.SUMMARY) for stream in streams]
            if not summaries:
                print("FAILED: no contract to watch")
                return 1
            if len(control) + len(summaries) > MOST and not args.fake:
                print(f"FAILED: {len(control) + len(summaries)} subscriptions, at most {MOST}")
                return 1
            log.write(
                "start",
                started,
                source="fake" if args.fake else "live",
                until=until.isoformat(),
                renew_minutes=args.renew,
                expirations=chosen,
                contracts=len(summaries),
                control=[sub.symbol for sub in control],
            )
            names = ", ".join(chosen.values())
            print(
                f"watching the summary of {len(summaries)} contracts ({names}) until "
                f"{ny(until)} New York, renewed every {args.renew:g} min; writing {path}"
            )
            demand.set(control + summaries)
            hour = datetime.now(UTC)
            renewed = datetime.now(UTC)
            while (now := datetime.now(UTC)) < until:
                await asyncio.sleep(min(5.0, max(0.1, (until - now).total_seconds())))
                now = datetime.now(UTC)
                if now - renewed >= timedelta(minutes=args.renew):
                    renewed = now
                    try:
                        demand.set(control)
                        await asyncio.wait_for(feed.settled(), 60)
                        log.write("renewal", datetime.now(UTC), events=events)
                        demand.set(control + summaries)
                    except TimeoutError:
                        log.write("renewal-failed", datetime.now(UTC))
                        demand.set(control + summaries)
                if now - hour >= timedelta(hours=1):
                    hour = now
                    log.write("hour", now, trades=dict(trades), events=events)
                    trades.clear()
            log.write("end", datetime.now(UTC), events=events)
        except BrokerError as e:
            print(f"FAILED: {type(e).__name__}: {e}")
            return 1
        finally:
            if ticker is not None:
                ticker.cancel()
            await feed.aclose()
            reader.cancel()
            await broker.aclose()
            print(f"{events} summary events written to {path}")
    return 0


def root_of(symbol: str) -> str:
    """The root of a contract's stream symbol, for counting: ``.SPXW261214C7285`` is SPXW."""
    found = re.match(r"\.?(/?[A-Z]+)", symbol)
    return found.group(1) if found else symbol


def summarise(path: Path) -> int:
    """When the day and the open interest changed, by root and contract count; what the events
    between a contract's turn of the day and its turn of the open interest carried; the sessions
    of the stream. Times and counts only: no figure of the open interest is printed."""
    last: dict[str, tuple[str | None, float | None]] = {}
    seen: dict[str, str] = {}
    renewal_at: str | None = None
    since_renewal: set[str] = set()
    changes: list[tuple[str, str, str, str]] = []  # the time, the root, what changed, how seen
    turned: dict[str, float | None] = {}
    """The contracts whose day has turned and whose open interest has not yet, with the figure
    they had before the day turned."""
    between: Counter[tuple[str, str]] = Counter()  # (root, how): events between the two turns
    kept: Counter[str] = Counter()  # by root: of them, those with the figure of before
    unturned: Counter[str] = Counter()  # by root: a day turned again before the figure did
    sessions: list[tuple[datetime, datetime | None]] = []
    lines = phases = renewals = 0
    first = final = ""
    final_at: datetime | None = None
    with path.open(encoding="utf-8") as file:
        for text in file:
            line = json.loads(text)
            kind = line["kind"]
            first = first or line["ny"]
            final = line["ny"]
            final_at = datetime.fromisoformat(line["at"])
            if kind == "start":
                watched = f"{line['contracts']} contracts, {line['expirations']}"
                print(f"{line['source']}: {watched}, renewed every {line['renew_minutes']:g} min")
            elif kind == "stream":
                phases += 1
                at = datetime.fromisoformat(line["at"])
                if line["phase"] in ("disconnected", "stalled"):
                    print(f"  {line['ny']}  stream {line['phase']}")
                    if sessions and sessions[-1][1] is None:
                        sessions[-1] = (sessions[-1][0], at)
                if line["phase"] == "connected":
                    sessions.append((at, None))
                    if last:
                        # A new session answers every subscription again, as a renewal does.
                        renewal_at = line["ny"]
                        since_renewal = set()
            elif kind == "renewal":
                renewals += 1
                renewal_at = line["ny"]
                since_renewal = set()
            elif kind == "summary":
                lines += 1
                symbol = line["symbol"]
                root = root_of(symbol)
                value = (line["day"], line["open_interest"])
                # The first event of a contract after a renewal is the answer to the new
                # subscription: a change seen there happened at some time since the event before.
                how = "pushed" if symbol in since_renewal or renewal_at is None else "at a renewal"
                since_renewal.add(symbol)
                before = last.get(symbol)
                if before is not None:
                    span = line["ny"] if how == "pushed" else f"{seen[symbol]} .. {line['ny']}"
                    if before[0] != value[0]:
                        changes.append((span, root, f"day {before[0]} -> {value[0]}", how))
                        if symbol in turned:
                            unturned[root] += 1  # its figure never changed after the day before
                        turned[symbol] = before[1]
                    if before[1] != value[1]:
                        changes.append((span, root, "open interest", how))
                        turned.pop(symbol, None)
                if symbol in turned:
                    between[root, "pushed" if how == "pushed" else "answers"] += 1
                    kept[root] += value[1] == turned[symbol]
                last[symbol] = value
                seen[symbol] = line["ny"]
    print(f"{first} to {final} New York: {lines} summary events of {len(last)} contracts,")
    print(f"{renewals} renewals, {phases} phases of the stream")
    if sessions and final_at is not None:
        lengths = [((end or final_at) - start, start) for start, end in sessions]
        shortest, longest = min(lengths), max(lengths)
        print(
            f"{len(sessions)} sessions of the stream: the shortest "
            f"{shortest[0].total_seconds():.0f} s (from {ny(shortest[1])}), the longest "
            f"{longest[0].total_seconds() / 3600:.1f} h (from {ny(longest[1])})"
        )
    if not changes:
        print("no contract changed its day or its open interest")
        return 0
    counted = Counter(
        (span[:16] if how == "pushed" else span, root, what, how)
        for span, root, what, how in changes
    )
    print("changes (the New York time to the minute, or the span between two looks):")
    for (span, root, what, how), count in sorted(counted.items()):
        print(f"  {span}  {root} {what}: {count} contracts, {how}")
    roots = sorted({root for root, _ in between})
    if roots:
        print("events between a contract's turn of the day and its turn of the open interest:")
    for root in roots:
        events = between[root, "pushed"] + between[root, "answers"]
        print(
            f"  {root}: {events} events ({between[root, 'pushed']} pushed, "
            f"{between[root, 'answers']} answers of a new subscription), "
            f"{kept[root]} with the open interest of before"
        )
    for root, count in sorted(unturned.items()):
        print(f"  {root}: {count} times a day turned again before the open interest had changed")
    return 0


def stay_awake() -> None:
    """Run again under the system's tool that keeps the machine awake, as the day run does."""
    if os.environ.get(AWAKE):
        return
    os.environ[AWAKE] = "1"
    again = [sys.executable, *sys.argv]
    if shutil.which("caffeinate"):
        os.execvp("caffeinate", ["caffeinate", "-is", *again])
    if shutil.which("systemd-inhibit"):
        inhibit = ["systemd-inhibit", "--what=sleep:idle", "--why=s3t interest check"]
        os.execvp("systemd-inhibit", [*inhibit, *again])


def main() -> int:
    parser = argparse.ArgumentParser(
        description="When the feed's open interest turns to the new day."
    )
    parser.add_argument("--config", help="configuration file (default: S3T_CONFIG or config/)")
    parser.add_argument("--until", help='a New York time, "YYYY-MM-DD HH:MM"')
    parser.add_argument("--symbols", default="SPY,SPX", help="underlyings, comma-separated")
    parser.add_argument("--renew", type=float, default=30.0, help="minutes between two renewals")
    parser.add_argument("--fake", action="store_true", help="try it on the synthetic market")
    parser.add_argument("--minutes", type=float, default=1.0, help="with --fake: how long")
    parser.add_argument("--summary", type=Path, metavar="FILE", help="summarise a run instead")
    args = parser.parse_args()
    if args.summary:
        return summarise(args.summary)
    if not args.fake and not args.until:
        parser.error("--until is needed on the live broker")
    if not args.fake:
        stay_awake()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    install_redaction(handler)
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
