"""Live read-only check of the broker client against Tastytrade (BRK-07; WP-0.3, WP-0.5).

    uv run python tools/broker_check.py [--config PATH]

It reads the configuration and the environment file named there, and calls each
allow-listed read about once, at one request per second. The reads are: the token renewal,
the quote token, SPY and SPX, the SPY and SPX chains, one option of SPY and one of each SPX root
but SPXW (whose terms are known), the /ES futures chain, one future, one future option, and
the metrics of SPY and SPX. Added at WP-0.9: the metrics of 50 symbols in one request (the
client's batch), an AM-settled /ES option read alone, and the futures option chains of /NQ, /CL
and /GC. That is 18 requests.

Added at WP-1.8, part 1 (2026-12-19), 14 more, so 32 in all:

- 9 searches of symbols, for the texts of ``SEARCHES``: a symbol, a part of one, a symbol in small
  letters, a name of two words, an index, a future with its slash, a share class written with a
  point and with the slash, and a text that matches nothing;
- the person's lists, whole, in one request;
- the published lists, asked for their names and sizes only (``counts-only``);
- if the search found the share class: its instrument, its option chain and its metrics under the
  name that the search gave (3 requests).

The owner ran it so on 2026-12-19: 32 answers of 200 (note B, addendum "WP-1.8, part 1, the
owner's run").

It prints:

- the granted scopes, with the account masked;
- per read, the key paths found only in the live document or only in the fake's (keys, not
  values);
- what the instrument model reads out of the live document, and the facts its rules rest on:
  the roots, the expiration and settlement types, the exercise style, the instants of expiry
  and the dollars per point of a futures option;
- the symbol formats, live beside fake;
- the SPY metrics whose units matter (fraction or percent);
- the names of the response headers, and the values of those about a rate, a limit or a retry
  (WP-0.9: whether the broker states its REST limits);
- per futures product: the expirations read and left out, the dollars per point of its options
  and the strike factors in the document;
- per search: how many matches, their keys beside the fake's, their kinds, and the symbols by
  what the broker says of options and of funds (public instruments; no price);
- of the person's lists: **counts and key names only.** How many lists, how many entries by kind,
  whether the answer is in the order of its index. No name of a list, no symbol of an entry and
  no value of an identifier is printed, logged or kept;
- of the published lists: the keys and the type of what each holds, which shows how a size is
  stated;
- the broker's IV rank: its fields for SPY, and over the 50 symbols how many are above 100.

No price is printed and nothing is written to disk. Logging goes through the redaction filter.
The tool places no order and changes nothing: the client can only send what the allow-list
holds (GEN-01). It reads the documents as the broker sent them, with the client's own
``_read``, because it compares their keys; the parsing is then the client's.
"""

import argparse
import asyncio
import json
import logging
import sys
from collections import Counter
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from s3t.broker.fake.market import SyntheticMarket
from s3t.broker.instruments import Expiration, OptionChain, OptionContract
from s3t.broker.interface import BrokerError
from s3t.broker.tastytrade import instruments as parse
from s3t.broker.tastytrade.metrics import parse_metrics
from s3t.broker.tastytrade.rest import TastytradeRest
from s3t.broker.tastytrade.symbols import (
    parse_matches,
    parse_public_watchlists,
    parse_watchlists,
)
from s3t.config import load_config
from s3t.secrets import install_redaction, load_broker_secrets, redact

UNIT_FIELDS = (
    "implied-volatility-index",
    "implied-volatility-index-rank",
    "tos-implied-volatility-index-rank",
    "tw-implied-volatility-index-rank",
    "implied-volatility-index-rank-source",
    "tos-implied-volatility-index-rank-updated-at",
    "implied-volatility-updated-at",
    "implied-volatility-percentile",
    "implied-volatility-index-5-day-change",
    "implied-volatility-30-day",
    "historical-volatility-30-day",
    "iv-hv-30-day-difference",
    "dividend-rate-per-share",
    "dividend-yield",
    "beta",
)


def key_paths(doc: Any, prefix: str = "") -> set[str]:
    """Every key path of a JSON value; list elements are merged under ``[]``."""
    paths: set[str] = set()
    if isinstance(doc, dict):
        for key, value in doc.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            paths.add(path)
            paths |= key_paths(value, path)
    elif isinstance(doc, list):
        for value in doc:
            paths |= key_paths(value, f"{prefix}[]")
    return paths


def compare(name: str, live: Any, fake: Any) -> None:
    live_paths, fake_paths = key_paths(live), key_paths(fake)
    only_live, only_fake = sorted(live_paths - fake_paths), sorted(fake_paths - live_paths)
    print(f"\n[{name}] keys: {len(live_paths)} live, {len(fake_paths)} fake")
    for path in only_live:
        print(f"  only live: {path}")
    for path in only_fake:
        print(f"  only fake: {path}")


def _fake_option(market: SyntheticMarket) -> str:
    """Any listed SPY option of the synthetic market: its symbol."""
    doc = market.option_chain("SPY")
    assert doc is not None
    return doc["items"][0]["expirations"][0]["strikes"][0]["call"]


def _first_future(market: SyntheticMarket) -> Any:
    doc = market.futures_option_chain("ES")
    assert doc is not None
    return market.future(doc["futures"][0]["symbol"])


def _fake_future_option(market: SyntheticMarket) -> Any:
    doc = market.futures_option_chain("ES")
    assert doc is not None
    strike = doc["option-chains"][0]["expirations"][0]["strikes"][0]
    return market.future_option(strike["call"])


async def call(label: str, fn: Callable[[], Awaitable[Any]]) -> Any:
    try:
        return await fn()
    except BrokerError as e:
        print(f"\n[{label}] {type(e).__name__}: {redact(str(e))}")
        return None


NY = ZoneInfo("America/New_York")

FIFTY = (
    "SPY QQQ IWM DIA AAPL MSFT NVDA AMZN GOOGL META TSLA AMD NFLX AVGO JPM BAC WFC GS XOM CVX "
    "WMT COST HD KO PEP MCD DIS NKE INTC CSCO ORCL CRM ADBE QCOM TXN IBM BA CAT GE F "
    "GM T VZ PFE MRK JNJ UNH LLY GLD TLT"
).split()
OTHER_FUTURES = ("NQ", "CL", "GC")
SEARCHES = ("SPY", "SP", "aapl", "apple inc", "SPX", "/ES", "BRK.B", "BRK/B", "ZZZZQQ")
"""What the search is asked (WP-1.8, part 1). The last matches nothing."""
SHARE_CLASS = "BRK"
"""The share class that the two texts above look for: its symbol begins so."""
HEADER_WORDS = ("rate", "limit", "retry", "throttl", "quota")


class Headers:
    """The response headers the client saw: every name, and the values of the few that could
    state a limit. Attached to the client's own HTTP client as a response hook."""

    def __init__(self) -> None:
        self.names: set[str] = set()
        self.limits: dict[str, set[str]] = {}
        self.statuses: Counter[int] = Counter()

    async def __call__(self, response: Any) -> None:
        self.statuses[response.status_code] += 1
        for name, value in response.headers.items():
            name = name.lower()
            self.names.add(name)
            if any(word in name for word in HEADER_WORDS):
                self.limits.setdefault(name, set()).add(redact(value)[:80])

    def report(self) -> None:
        print(f"\nresponse statuses: {dict(sorted(self.statuses.items()))}")
        print(f"response header names: {', '.join(sorted(self.names))}")
        if not self.limits:
            print("headers about a rate, a limit or a retry: none")
        for name, values in sorted(self.limits.items()):
            print(f"header {name}: {', '.join(sorted(values))}")


def items_of(data: Any) -> list[Any]:
    """The items of an answer, whatever holds them; empty where there are none to see."""
    if isinstance(data, dict):
        data = data.get("items", [data])
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def top_keys(docs: list[Any]) -> dict[str, str]:
    """The keys of some objects and the type of what each holds. **Not their values, and not the
    keys of anything inside:** a list of the person could hold its symbols as keys."""
    kinds: dict[str, set[str]] = {}
    for doc in docs:
        for key, value in doc.items():
            kinds.setdefault(str(key), set()).add(type(value).__name__)
    return {key: "/".join(sorted(types)) for key, types in sorted(kinds.items())}


def entry_keys(docs: list[Any]) -> str:
    """What the entries of some lists are: the keys of an entry where they are an array, and
    only the word "object" where they are one."""
    shapes: Counter[str] = Counter()
    for doc in docs:
        entries = doc.get("watchlist-entries")
        if isinstance(entries, list):
            keys = sorted({str(k) for e in entries if isinstance(e, dict) for k in e})
            shapes[f"an array of {keys}"] += 1
        else:
            shapes[f"{type(entries).__name__}, not looked into"] += 1
    return ", ".join(f"{shape} in {n}" for shape, n in sorted(shapes.items()))


def in_order(docs: list[Any]) -> bool | None:
    """Whether the answer is in the order of its own index; None where an index is missing."""
    places = [doc.get("order-index") for doc in docs]
    if not all(isinstance(place, int) for place in places):
        return None
    return places == sorted(places)


def ny(instant: datetime | None) -> str:
    return "none" if instant is None else f"{instant.astimezone(NY):%Y-%m-%d %H:%M} New York"


def describe_chain(chain: OptionChain) -> None:
    """What the model read: roots, types, counts. No prices, no strikes."""
    for one in chain.left_out:
        print(f"  model: left out {one.root} {one.expiration_date}: {one.reason}")
    for root in chain.roots():
        listed = chain.of_root(root)
        first = listed[0]
        kinds = Counter(f"{e.kind}/{e.settlement}" for e in listed)
        contracts = sum(sum(c is not None for c in (*e.calls, *e.puts)) for e in listed)
        print(
            f"  model: root {root}, {len(listed)} expirations, {contracts} contracts, "
            f"{dict(kinds)}, multiplier {first.multiplier:g}, standard {first.standard}, "
            f"cash settled {first.cash_settled}, exercise {first.exercise}, ticks "
            f"{first.ticks.steps if first.ticks else None}"
        )


def describe_contract(option: OptionContract) -> None:
    print(
        f"  model: {option.root} {option.expiration_date} {option.settlement}, "
        f"{option.exercise}, multiplier {option.multiplier:g}; expires-at "
        f"{ny(option.expires_at)}, stops-trading-at {ny(option.stops_trading_at)}"
    )


def middle(e: Expiration) -> OptionContract | None:
    return e.contract(len(e.strikes) // 2, "call") if e.strikes else None


async def run(client: TastytradeRest, market: SyntheticMarket) -> int:
    failures = 0

    async def raw(name: str, label: str, symbol: str) -> Any:
        nonlocal failures
        doc = await call(label, lambda: client._read(name, symbol=symbol))
        failures += doc is None
        return doc

    async def parsed(label: str, fn: Callable[[], Any]) -> Any:
        nonlocal failures

        async def go() -> Any:
            return fn()

        record = await call(f"{label}, parsing", go)
        failures += record is None
        return record

    token = await call("quote token", client.quote_token)
    print(f"granted scopes: {' '.join(client.granted_scopes or ('(not a JWT)',))}")
    if token is not None:
        print(f"quote token: level {token.level}, address host {token.url.split('/')[2]}")

    for symbol in ("SPY", "SPX"):
        live = await raw("equity", f"equity {symbol}", symbol=symbol)
        if live is not None:
            compare(f"equity {symbol}", live, market.equity(symbol))
            security = await parsed(f"equity {symbol}", lambda doc=live: parse.parse_security(doc))
            if security is not None:
                print(f"  model: {security.kind}, active in the document: {live.get('active')}")

    for symbol in ("SPY", "SPX"):
        live = await raw("option_chain", f"option chain {symbol}", symbol=symbol)
        if live is None:
            continue
        compare(f"option chain {symbol}", live, market.option_chain(symbol))
        chain = await parsed(
            f"option chain {symbol}", lambda doc=live, s=symbol: parse.parse_option_chain(doc, s)
        )
        if chain is None:
            continue
        describe_chain(chain)
        for root in chain.roots():
            if root == "SPXW":
                continue
            listed = chain.of_root(root)
            chosen = middle(listed[min(len(listed) - 1, 5)])
            if chosen is None:
                continue
            doc = await raw("equity_option", f"option of {root}", symbol=chosen.symbol)
            if doc is None:
                continue
            if root == "SPY":
                compare("equity option", doc, market.equity_option(_fake_option(market)))
                print(f"  symbols live: {doc.get('symbol')!r} {doc.get('streamer-symbol')!r}")
            option = await parsed(f"option of {root}", lambda d=doc: parse.parse_equity_option(d))
            if option is not None:
                describe_contract(option)

    es_chain: OptionChain | None = None
    fchain = await raw("futures_option_chain", "futures chain /ES", symbol="ES")
    if fchain is not None:
        compare("futures chain /ES", fchain, market.futures_option_chain("ES"))
        chain = await parsed(
            "futures chain /ES", lambda: parse.parse_futures_option_chain(fchain, "/ES")
        )
        es_chain = chain
        listed = sum(len(i.get("expirations", [])) for i in fchain.get("option-chains", []))
        factors = Counter(
            str(e.get("strike-factor"))
            for i in fchain.get("option-chains", [])
            for e in i.get("expirations", [])
        )
        print(f"  strike factors in the document: {dict(factors)}")
        styles = [i.get("exercise-style") for i in fchain.get("option-chains", [])]
        print(f"  exercise style per option-chains item: {styles}")
        if chain is not None:
            print(f"  model: {len(chain.expirations)} of {listed} expirations, futures in order")
            describe_chain(chain)
            future_doc = await raw(
                "future", "future", symbol=chain.futures[0].symbol.removeprefix("/")
            )
            if future_doc is not None:
                compare("future", future_doc, _first_future(market))
                future = await parsed("future", lambda: parse.parse_future(future_doc))
                if future is not None:
                    print(
                        f"  model: {future.root}, dollars per point {future.multiplier:g} (future)"
                        f" against {chain.expirations[0].multiplier:g} (its options)"
                    )
                    print(f"  symbols live: {future.symbol!r} {future.stream_symbol!r}")
            chosen = middle(chain.expirations[min(len(chain.expirations) - 1, 10)])
            if chosen is not None:
                doc = await raw("future_option", "future option", symbol=chosen.symbol)
                if doc is not None:
                    compare("future option", doc, _fake_future_option(market))
                    print(f"  option symbols live: {chosen.symbol!r} {chosen.stream_symbol!r}")
                    product = doc.get("future-option-product") or {}
                    print(
                        f"  in the document: settlement-type {doc.get('settlement-type')!r}, "
                        f"is-am-settled {product.get('is-am-settled')!r}, exercise-style "
                        f"{doc.get('exercise-style')!r}"
                    )
                    option = await parsed("future option", lambda: parse.parse_future_option(doc))
                    if option is not None:
                        describe_contract(option)
                        same = option == chosen
                        print(f"  the contract read alone equals the one of the chain: {same}")

    metrics = await call("market metrics", lambda: client._metrics_documents(["SPY", "SPX"]))
    failures += metrics is None
    # By symbol: the broker's order is its own. On 2026-11-27 SPX came before SPY, and the check
    # of 2026-11-22 had taken the first document for SPY's (note B, addendum "WP-1.1").
    by_symbol = {str(item.get("symbol")): item for item in metrics or []}
    print(f"  order of the documents: {list(by_symbol)}")
    for symbol in ("SPY", "SPX"):
        found = by_symbol.get(symbol)
        if found is None:
            failures += 1
            print(f"  no document for {symbol}")
            continue
        compare(f"market metrics {symbol}", found, market.market_metrics(symbol))
        record = await parsed(f"market metrics {symbol}", lambda d=found: parse_metrics(d))
        if record is not None:
            stated = record.dividend
            print(f"  {symbol} dividend, typed: {'none' if stated is None else stated.ex_date}")
            rank, ranked, figures = (
                record.broker_iv_rank,
                record.broker_iv_rank_updated_at,
                record.iv_updated_at,
            )
            after = (
                None if ranked is None or figures is None else (ranked - figures).total_seconds()
            )
            print(
                f"  {symbol} IV rank, typed: {'none' if rank is None else f'{rank:.1f}'} at "
                f"{ny(ranked)}, {after} s after the IV figures"
            )
    spy = by_symbol.get("SPY")
    if spy is not None:
        print("  SPY values whose units matter:")
        for field in UNIT_FIELDS:
            print(f"    {field}: {spy.get(field)!r}")
        ivs = spy.get("option-expiration-implied-volatilities") or [{}]
        print(f"    option-expiration-implied-volatilities[0]: {ivs[0]!r}")
    many = await call("market metrics of 50", lambda: client._metrics_documents(list(FIFTY)))
    failures += many is None
    if many is not None:
        got = {str(item.get("symbol")) for item in many}
        print(f"\n[market metrics of 50] {len(many)} documents in one request")
        print(f"  symbols without a document: {sorted(set(FIFTY) - got) or 'none'}")
        records = [parse_metrics(item) for item in many]
        ranks = [r.broker_iv_rank for r in records if r.broker_iv_rank is not None]
        main, tos = "implied-volatility-index-rank", "tos-implied-volatility-index-rank"
        sources = Counter(str(item.get(f"{main}-source")) for item in many)
        print(
            f"  IV rank: read for {len(ranks)}, above 100 for {sum(r > 100 for r in ranks)}, "
            f"below 0 for {sum(r < 0 for r in ranks)}; with a time for "
            f"{sum(r.broker_iv_rank_updated_at is not None for r in records)}"
        )
        print(
            f"  the main rank equals the one named tos in "
            f"{sum(item.get(main) == item.get(tos) for item in many)}; sources {dict(sources)}"
        )

    if es_chain is not None:
        am = [e for e in es_chain.expirations if e.settlement == "am"]
        chosen = middle(am[min(len(am) - 1, 1)]) if am else None
        print(f"\n[AM-settled /ES option] {len(am)} AM expirations in the chain")
        if chosen is not None:
            doc = await raw("future_option", "AM-settled /ES option", symbol=chosen.symbol)
            if doc is not None:
                product = doc.get("future-option-product") or {}
                print(
                    f"  in the document: settlement-type {doc.get('settlement-type')!r}, "
                    f"is-am-settled {product.get('is-am-settled')!r}, exercise-style "
                    f"{doc.get('exercise-style')!r}"
                )
                option = await parsed(
                    "AM-settled /ES option", lambda: parse.parse_future_option(doc)
                )
                if option is not None:
                    describe_contract(option)
                    print(
                        f"  the contract read alone equals the one of the chain: {option == chosen}"
                    )

    for root in OTHER_FUTURES:
        doc = await raw("futures_option_chain", f"futures chain /{root}", symbol=root)
        if doc is None:
            continue
        factors = Counter(
            str(e.get("strike-factor"))
            for i in doc.get("option-chains", [])
            for e in i.get("expirations", [])
        )
        print(f"\n[futures chain /{root}] strike factors in the document: {dict(factors)}")
        other = await parsed(
            f"futures chain /{root}",
            lambda d=doc, r=root: parse.parse_futures_option_chain(d, f"/{r}"),
        )
        if other is not None:
            points = Counter(f"{e.multiplier:g}" for e in other.expirations)
            print(
                f"  model: {len(other.expirations)} expirations read, {len(other.left_out)} left "
                f"out; dollars per point of the options: {dict(points)}"
            )
            describe_chain(other)

    # ------------------------------------------------------------ WP-1.8, part 1
    share: str | None = None
    for text in SEARCHES:
        data = await call(
            f"search {text!r}", lambda t=text: client._read_data("symbol_search", symbol=t)
        )
        failures += data is None
        if data is None:
            continue
        live = items_of(data)
        holder = "data.items" if isinstance(data, dict) and "items" in data else "data"
        print(f"\n[search {text!r}] {len(live)} matches, in {holder}")
        compare(f"search {text!r}", live, market.search(text))
        found = await parsed(f"search {text!r}", lambda d=data: parse_matches(d))
        if not found:
            continue
        words = Counter(str(item.get("instrument-type")) for item in live)
        print(f"  the broker's words for a kind: {dict(words)}")
        print(f"  model: kinds {dict(Counter(m.kind for m in found))}")
        first = found[0].symbol
        print(f"  first {first!r}; the text itself is first: {first.upper() == text.upper()}")
        print(f"  in order: {[m.symbol for m in found]}")
        for label, which in (("fund", True), ("no fund", False), ("not said", None)):
            print(f"  {label}: {[m.symbol for m in found if m.fund is which]}")
        print(f"  no options, says the broker: {[m.symbol for m in found if m.options is False]}")
        named = [m.symbol for m in found if m.symbol.upper().startswith(SHARE_CLASS)]
        if text.upper().startswith(SHARE_CLASS) and named:
            share = share or named[0]

    data = await call("watchlists", lambda: client._read_data("watchlists"))
    failures += data is None
    if data is not None:
        # Counts and key names only: nothing of what the lists hold is printed.
        live = items_of(data)
        print(f"\n[watchlists] {len(live)} lists in one answer")
        print(f"  keys of a list, with the type of what each holds: {top_keys(live)}")
        print(f"  the entries: {entry_keys(live) or 'no list'}")
        fake_keys = set(top_keys(market.watchlists()))
        print(f"  only live: {sorted(set(top_keys(live)) - fake_keys)}")
        print(f"  only fake: {sorted(fake_keys - set(top_keys(live)))}")
        print(f"  in the order of its index: {in_order(live)}")
        lists = await parsed("watchlists", lambda: parse_watchlists(data))
        if lists is not None:
            kinds = Counter(e.kind for one in lists for e in one.entries)
            sizes = [len(one.entries) for one in lists]
            print(f"  model: {len(lists)} lists, {sum(sizes)} entries, by kind {dict(kinds)}")
            print(f"  lists of more than 100 entries: {sum(size > 100 for size in sizes)}")

    data = await call(
        "public watchlists",
        lambda: client._read_data("public_watchlists", query={"counts-only": "true"}),
    )
    failures += data is None
    if data is not None:
        live = items_of(data)
        size = len(json.dumps(data)) / 1024
        print(f"\n[public watchlists, counts only] {len(live)} lists, about {size:.0f} KB as JSON")
        print(f"  keys of a list, with the type of what each holds: {top_keys(live)}")
        print(f"  the entries: {entry_keys(live) or 'no list'}")
        fake_keys = set(top_keys(market.public_watchlists(counts_only=True)))
        print(f"  only live: {sorted(set(top_keys(live)) - fake_keys)}")
        print(f"  only fake: {sorted(fake_keys - set(top_keys(live)))}")
        public = await parsed("public watchlists", lambda: parse_public_watchlists(data))
        if public is not None:
            sized = [one.count for one in public if one.count is not None]
            groups = len({one.group for one in public})
            print(
                f"  model: {len(public)} lists in {groups} groups; a size read for {len(sized)}"
                f" of them, {sum(sized)} entries in all"
            )

    print(f"\n[share class] the search gave {share!r}")
    if share is not None:
        stock = await raw("equity", "equity of the share class", symbol=share)
        if stock is not None:
            security = await parsed(
                "equity of the share class", lambda: parse.parse_security(stock)
            )
            if security is not None:
                print(
                    f"  model: {security.kind}; symbols live: {security.symbol!r} "
                    f"{security.stream_symbol!r}"
                )
        listed_doc = await raw("option_chain", "option chain of the share class", symbol=share)
        if listed_doc is not None:
            chain = await parsed(
                "option chain of the share class",
                lambda: parse.parse_option_chain(listed_doc, share),
            )
            if chain is not None:
                describe_chain(chain)
        docs = await call(
            "market metrics of the share class", lambda: client._metrics_documents([share])
        )
        failures += docs is None
        if docs is not None:
            print(f"  metrics: {len(docs)} documents, for {[d.get('symbol') for d in docs]}")

    status = client.rest_status()
    print(
        f"\nstatus: token {status.auth}, renews from {status.renews_from:%H:%M:%S} UTC"
        if status.renews_from
        else f"\nstatus: token {status.auth}"
    )
    print(
        f"  limit {status.rate:g}/s burst {status.burst}; {status.requests_last_minute} requests"
        f" in the last minute; 429 answers {status.rate_limited}; reads that failed {failures}"
    )
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--config", help="the configuration file (default: the usual search)")
    args = parser.parse_args(argv)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    install_redaction(handler)
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    logging.getLogger("httpx").setLevel(logging.WARNING)

    config = load_config(args.config)
    secrets = load_broker_secrets(config.paths.env_file)
    market = SyntheticMarket(datetime.now(UTC))

    async def go() -> int:
        client = TastytradeRest(secrets, rate=1.0, burst=1)
        headers = Headers()
        hooks = client._http.event_hooks
        hooks["response"] = [*hooks.get("response", []), headers]
        client._http.event_hooks = hooks
        try:
            failures = await run(client, market)
            headers.report()
            return failures
        finally:
            await client.aclose()

    return 1 if asyncio.run(go()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
