"""The ``quotes`` topic (API-03, API-05; MKT-03, MKT-07, SUB-03), and a client that comes back: the
whole way from the broker's wire to the message."""

import asyncio
import math
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from s3t.api.topics import LONGEST_SYMBOL, MOST_SYMBOLS, RETRY_S
from s3t.api.watchlist_rows import metric_rows
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.interface import (
    AuthError,
    BrokerProtocolError,
    EarningsFacts,
    EventType,
    MarketMetrics,
    Sub,
)
from s3t.instants import to_micros
from s3t.subs.feed import Priority
from s3t.wire.v1.channel_pb2 import (
    NOTE_KIND_CUT,
    NOTE_KIND_UNKNOWN,
    NOTE_KIND_UNREACHABLE,
    REFUSAL_KIND_FAILED,
    REFUSAL_KIND_HIDDEN,
    REFUSAL_KIND_INVALID,
    REFUSAL_KIND_UNAVAILABLE,
    ClientMessage,
    Page,
)
from s3t.wire.v1.market_pb2 import QuoteRows

from .conftest import ApiRig, Socket, make_config, running

pytestmark = pytest.mark.anyio

QUOTE = EventType.QUOTE
COLUMNS = [f.name for f in QuoteRows.DESCRIPTOR.fields if f.name != "symbol"]


def rows(socket: Socket, number: int) -> list[QuoteRows]:
    return [m.quotes.rows for m in socket.of(number) if m.quotes.HasField("rows")]


def latest(socket: Socket, number: int) -> dict[str, dict[str, float]]:
    """What a page holds after every message so far."""
    held: dict[str, dict[str, float]] = {}
    for message in socket.of(number):
        if message.snapshot:
            held = {}
        table = message.quotes.rows
        assert {len(getattr(table, name)) for name in COLUMNS} == {len(table.symbol)}
        for i, symbol in enumerate(table.symbol):
            held[symbol] = {name: getattr(table, name)[i] for name in COLUMNS}
    return held


def notes(socket: Socket, number: int) -> list[list[tuple[str, int]]]:
    """The notes of every message that has some."""
    found = [m.quotes.notes for m in socket.of(number) if m.quotes.HasField("notes")]
    return [[(n.symbol, n.kind) for n in each.note] for each in found]


async def test_a_snapshot_then_the_rows_that_change(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(quotes={"symbol": ["SPX", "SPY", "AAPL"]})
    await rig.clock.settle()
    first = socket.of(number)[0]
    assert first.snapshot and first.quotes.HasField("notes") and not first.quotes.notes.note
    assert list(first.quotes.rows.symbol) == ["SPX", "SPY", "AAPL"]  # in the client's order
    assert all(math.isnan(x) for name in COLUMNS for x in getattr(first.quotes.rows, name))
    await rig.pass_time(3)
    held = latest(socket, number)
    market = rig.backend.market
    for symbol in ("SPX", "SPY", "AAPL"):
        assert held[symbol]["bid"] == market.column(QUOTE, "bid", [symbol])[0] > 0
        assert held[symbol]["last"] == market.column(EventType.TRADE, "price", [symbol])[0] > 0
        received = market.received(QUOTE, [symbol])[0]
        assert received is not None and held[symbol]["quote_received_us"] == to_micros(received)
    assert math.isnan(held["SPX"]["bid_size"]) and held["SPY"]["bid_size"] > 0
    assert not any(m.snapshot for m in socket.of(number)[1:])


async def test_a_change_holds_only_the_rows_that_changed(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(quotes={"symbol": ["SPY", "AAPL"]})
    await rig.pass_time(3)
    rig.fake.dxlink.silent = True
    await rig.pass_time(1)
    before = len(socket.of(number))
    rig.fake.dxlink.silent = False
    rig.fake.dxlink.no_bid = {"AAPL"}
    session = rig.fake.dxlink.session
    assert session is not None
    session.push("Quote", rig.fake.dxlink.events("Quote", ["AAPL"], rig.clock.wall()))
    rig.fake.dxlink.silent = True
    await rig.pass_time(1)
    (message,) = socket.of(number)[before:]
    assert list(message.quotes.rows.symbol) == ["AAPL"]
    assert math.isnan(message.quotes.rows.bid[0])  # missing, never zero (MKT-07)
    assert message.quotes.rows.ask[0] > 0 and not message.quotes.HasField("notes")
    await rig.pass_time(5)
    assert len(socket.of(number)) == before + 1  # nothing more


async def test_a_symbol_that_the_broker_does_not_know(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(quotes={"symbol": ["NOSUCH", "SPY", "/ESZ6", "a b"]})
    await rig.pass_time(4)
    unknown = [("NOSUCH", NOTE_KIND_UNKNOWN), ("/ESZ6", NOTE_KIND_UNKNOWN)]
    assert notes(socket, number)[0] == []
    assert notes(socket, number)[-1] == [*unknown, ("a b", NOTE_KIND_UNKNOWN)]
    held = latest(socket, number)
    assert held["SPY"]["bid"] > 0 and math.isnan(held["NOSUCH"]["bid"])
    text = socket.of(number)[-1].quotes
    assert "/instruments" not in str(text)


async def test_a_broker_that_cannot_be_asked_is_asked_again(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    rig.fake.rest.disconnect(5)  # as many as the client tries
    number = socket.subscribe(quotes={"symbol": ["SPY"]})
    await rig.pass_time(40)
    assert notes(socket, number)[1] == [("SPY", NOTE_KIND_UNREACHABLE)]
    await rig.pass_time(RETRY_S + 5)
    assert notes(socket, number)[-1] == []
    assert latest(socket, number)["SPY"]["bid"] > 0


@pytest.mark.parametrize("error", [AuthError("refused"), BrokerProtocolError("unreadable")])
async def test_an_answer_that_will_not_change_is_not_asked_for_again(
    rig: ApiRig, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    calls: list[str] = []

    async def equity(symbol: str) -> None:
        calls.append(symbol)
        raise error

    monkeypatch.setattr(rig.backend.broker, "equity", equity)
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(quotes={"symbol": ["SPY", "SPX"]})
    await rig.pass_time(2 * RETRY_S)
    assert calls == ["SPY", "SPX"]
    assert [kind for _, kind in notes(socket, number)[-1]] == [NOTE_KIND_UNREACHABLE] * 2


async def test_one_instrument_is_read_at_a_time(
    rig: ApiRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The request limit is shared with the token that a reconnect needs (BRK-02)."""
    under_way, most = 0, 0
    equity = rig.backend.broker.equity

    async def counted(symbol: str) -> object:
        nonlocal under_way, most
        under_way += 1
        most = max(most, under_way)
        await asyncio.sleep(0)
        under_way -= 1
        return await equity(symbol)

    monkeypatch.setattr(rig.backend.broker, "equity", counted)
    await rig.log_in()
    socket = await rig.socket()
    socket.subscribe(quotes={"symbol": ["SPY", "SPX", "AAPL", "NOSUCH"]})
    await rig.pass_time(5)
    assert most == 1


async def test_the_budget_cuts_from_the_end_and_says_so(
    tmp_path: Path, clock: VirtualClock
) -> None:
    """SUB-03: the consumer is told, and through it the page."""
    config = make_config(tmp_path, 'source = "fake"\n[subscriptions]\nlimit = 7\nreserve = 1\n')
    async with running(config, clock) as rig:
        await rig.up()
        await rig.log_in()
        socket = await rig.socket()
        number = socket.subscribe(quotes={"symbol": ["SPY", "SPX", "AAPL"]})
        await rig.pass_time(4)
        assert notes(socket, number)[-1] == [("AAPL", NOTE_KIND_CUT)]
        held = latest(socket, number)
        assert held["SPY"]["bid"] > 0 and held["SPX"]["last"] > 0
        assert math.isnan(held["AAPL"]["bid"])
        # A higher class takes more, and gives it back.
        position = rig.backend.feed.consumer("position", Priority.POSITIONS)
        position.set([Sub(f".SPY261127C{n}", QUOTE) for n in (600, 601, 602)])
        await rig.pass_time(2)
        cut = [("SPX", NOTE_KIND_CUT), ("AAPL", NOTE_KIND_CUT)]
        assert notes(socket, number)[-1] == cut
        assert math.isnan(latest(socket, number)["SPX"]["last"])  # and not its old value
        position.close()
        await rig.pass_time(2)
        assert notes(socket, number)[-1] == [("AAPL", NOTE_KIND_CUT)]
        assert latest(socket, number)["SPX"]["last"] > 0
        # What is cut from another view is its own matter.
        before = len(notes(socket, number))
        other = socket.subscribe(quotes={"symbol": ["AAPL", "SPX"]})
        await rig.pass_time(2)
        assert notes(socket, other)[-1] == [("AAPL", NOTE_KIND_CUT)]
        rig.backend.feed.consumer("background", Priority.BACKGROUND).set([Sub("SPX", QUOTE)])
        socket.unsubscribe(other)
        await rig.pass_time(2)
        assert len(notes(socket, number)) == before


async def test_a_cut_is_noted_in_the_view_it_cuts(tmp_path: Path, clock: VirtualClock) -> None:
    config = make_config(tmp_path, 'source = "fake"\n[subscriptions]\nlimit = 7\nreserve = 1\n')
    async with running(config, clock) as rig:
        await rig.up()
        await rig.log_in()
        socket = await rig.socket()
        first = socket.subscribe(quotes={"symbol": ["SPY", "SPX"]})  # the whole budget
        await rig.pass_time(4)
        second = socket.subscribe(quotes={"symbol": ["SPY", "AAPL"]})
        await rig.pass_time(4)
        assert notes(socket, second)[-1] == [("AAPL", NOTE_KIND_CUT)]
        assert notes(socket, first) == [[]]


async def test_a_second_view_has_its_values_at_once(rig: ApiRig) -> None:
    await rig.log_in()
    one, two = await rig.socket(), await rig.socket()
    one.subscribe(quotes={"symbol": ["SPY"]})
    await rig.pass_time(3)
    number = two.subscribe(quotes={"symbol": ["SPY"]})
    await rig.clock.settle()
    assert two.of(number)[0].quotes.rows.bid[0] > 0  # in the snapshot itself
    assert rig.backend.feed.status().granted == 3  # and it costs nothing


async def test_a_value_that_is_there_does_not_wait_for_the_next_one(rig: ApiRig) -> None:
    """Something else holds the pair, the instrument was not read yet, and the market is quiet."""
    rig.backend.feed.consumer("position", Priority.POSITIONS).set([Sub("SPY", QUOTE)])
    await rig.pass_time(3)
    rig.fake.dxlink.silent = True
    await rig.pass_time(1)
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(quotes={"symbol": ["SPY"]})
    await rig.pass_time(2)
    assert latest(socket, number)["SPY"]["bid"] > 0


async def test_nothing_is_asked_for_after_the_view_is_closed(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    socket.subscribe(quotes={"symbol": ["SPY"]})
    other = socket.subscribe(quotes={"symbol": ["SPX"]})
    await rig.pass_time(3)
    assert len(rig.fake.dxlink.subscriptions()) == 6
    socket.unsubscribe(1)
    await rig.pass_time(1)
    # Nothing asks for SPY any more. The feed holds its pairs for its hold (SUB-04, since
    # 2026-12-03; they went at once before), and then they go.
    status = rig.backend.feed.status()
    assert {sub.symbol for sub in rig.backend.feed.granted()} == {"SPX"}
    assert (status.granted, status.released.pairs) == (3, 3)
    before = len(socket.of(1))
    await rig.pass_time(3)
    assert len(socket.of(1)) == before and len(socket.of(other)) > 3
    await rig.pass_time(15)
    assert {symbol for _, symbol in rig.fake.dxlink.subscriptions()} == {"SPX"}


async def test_a_changed_list_keeps_what_both_want(rig: ApiRig) -> None:
    """The new one first, then the end of the old one: nothing is taken from the broker and asked
    of it again."""
    await rig.log_in()
    socket = await rig.socket()
    old = socket.subscribe(quotes={"symbol": ["SPY", "SPX"]})
    await rig.pass_time(3)
    sent = len(rig.fake.dxlink.received)
    new = socket.subscribe(quotes={"symbol": ["SPX", "AAPL"]})
    socket.unsubscribe(old)
    await rig.pass_time(3)

    def touched() -> set[str]:
        changes = [m for m in rig.fake.dxlink.received[sent:] if m["type"] == "FEED_SUBSCRIPTION"]
        return {e["symbol"] for m in changes for kind in ("add", "remove") for e in m.get(kind, ())}

    assert touched() == {"AAPL"}  # SPY is held by the feed for its hold (SUB-04), then removed
    assert socket.of(new)[0].quotes.rows.last[0] > 0
    await rig.pass_time(15)
    assert touched() == {"SPY", "AAPL"}


@pytest.mark.parametrize(
    "symbols",
    [["S"] * (MOST_SYMBOLS + 1) + [f"S{n}" for n in range(MOST_SYMBOLS)], [""], ["SPY", ""]]
    + [["x" * (LONGEST_SYMBOL + 1)]],
)
async def test_what_cannot_be_a_list_of_symbols(rig: ApiRig, symbols: list[str]) -> None:
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(quotes={"symbol": symbols})
    await rig.clock.settle()
    (message,) = socket.of(number)
    assert message.refused.kind == REFUSAL_KIND_INVALID
    assert rig.backend.feed.status().consumers == ()


async def test_a_symbol_that_is_named_twice_has_one_row(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(quotes={"symbol": ["SPY", "SPX", "SPY"]})
    empty = socket.subscribe(quotes={})
    await rig.pass_time(2)
    assert list(socket.of(number)[0].quotes.rows.symbol) == ["SPY", "SPX"]
    assert socket.of(empty)[0].snapshot and not socket.of(empty)[0].quotes.rows.symbol


async def test_without_broker_data_the_topic_says_why(rig: ApiRig) -> None:
    """GEN-04 end to end: the grant is refused, so tier T1 is absent."""
    await rig.log_in()
    rig.fake.rest.expire_tokens()
    rig.fake.rest.refuse_renewal()
    with pytest.raises(AuthError):
        await rig.backend.broker.equity("SPY")
    socket = await rig.socket()
    number = socket.subscribe(quotes={"symbol": ["SPY"]})
    await rig.clock.settle()
    (message,) = socket.of(number)
    assert message.refused.kind == REFUSAL_KIND_UNAVAILABLE
    assert message.refused.reason.startswith("the broker refuses its data: ")
    features = (await rig.http.get("/api/features")).json()
    assert features["tiers"][0] == {
        "tier": "T1",
        "present": False,
        "reason": message.refused.reason,
    }
    assert features["features"][0]["show"] == "unavailable"


async def test_a_slow_page_gets_the_union_and_not_a_queue(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(quotes={"symbol": ["SPY", "AAPL"]})
    await rig.pass_time(3)
    socket.taking.clear()
    await rig.pass_time(20)
    before = len(socket.of(number))
    socket.taking.set()
    await rig.clock.settle()
    assert len(socket.of(number)) - before <= 2  # the one that was under way, and one for the rest
    held = latest(socket, number)
    for symbol in ("SPY", "AAPL"):
        assert held[symbol]["bid"] == rig.backend.market.column(QUOTE, "bid", [symbol])[0]


async def test_a_topic_that_breaks_says_so(rig: ApiRig, monkeypatch: pytest.MonkeyPatch) -> None:
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(quotes={"symbol": ["SPY"]})
    await rig.pass_time(2)

    def broken(*_: object) -> None:
        raise RuntimeError("inside")

    monkeypatch.setattr("s3t.api.topics.changed_symbols", broken)
    await rig.pass_time(2)
    assert socket.of(number)[-1].refused.kind == REFUSAL_KIND_FAILED
    assert rig.backend.feed.status().granted == 0  # and it asks for nothing any more


# ---------------------------------------------------------------------- coming back


async def test_a_client_that_comes_back_gets_fresh_snapshots(rig: ApiRig) -> None:
    """API-03, and the definition of done of WP-0.7."""
    await rig.log_in()
    stays = await rig.socket()
    stays.subscribe(quotes={"symbol": ["SPY"]})
    first = await rig.socket()
    status, quotes = first.subscribe(status={}), first.subscribe(quotes={"symbol": ["SPY", "SPX"]})
    await rig.pass_time(3)
    old = latest(first, quotes)
    assert old["SPY"]["bid"] > 0 and old["SPX"]["last"] > 0
    await first.close()
    await rig.pass_time(30)  # the market goes on without it

    again = await rig.socket()
    assert again.subscribe(status={}) == status  # the numbers begin anew
    assert again.subscribe(quotes={"symbol": ["SPY", "SPX"]}) == quotes
    await rig.clock.settle()
    for number in (status, quotes):
        assert again.of(number)[0].snapshot
    rows = again.of(quotes)[0].quotes.rows
    current = rig.backend.market.column(QUOTE, "bid", ["SPY"])[0]
    assert rows.bid[0] == current and rows.quote_received_us[0] > old["SPY"]["quote_received_us"]
    # SPX was held by nobody in between. No old value stands in for it, and it comes back.
    assert math.isnan(rows.last[1])
    assert again.of(status)[0].status.data_time_us == to_micros(rig.clock.wall())
    await rig.pass_time(2)
    assert latest(again, quotes)["SPX"]["last"] > 0


async def test_nothing_of_a_connection_stays(rig: ApiRig) -> None:
    """Demand, takers and readers of a page that is gone; over many of them."""
    await rig.log_in()
    feed, market = rig.backend.feed, rig.backend.market
    connections = rig.app._api._app.state.connections  # type: ignore[attr-defined]
    readers = len(feed._readers)
    for _ in range(20):
        socket = await rig.socket()
        socket.subscribe(status={})
        socket.subscribe(quotes={"symbol": ["SPY", "NOSUCH"]})
        await rig.clock.settle(20)
        assert len(connections) == 1
        await socket.close()
    await rig.pass_time(2)
    assert len(connections) == 0
    assert feed.status().consumers == () and feed.status().granted == 0
    assert market._takers == [] and len(feed._readers) == readers
    assert rig.fake.dxlink.subscriptions() == set()


async def test_the_values_after_a_loss_of_the_broker(rig: ApiRig) -> None:
    """The page holds the rows, and the status says from when on they are live (UI-05)."""
    await rig.log_in()
    socket = await rig.socket()
    status, quotes = socket.subscribe(status={}), socket.subscribe(quotes={"symbol": ["SPY"]})
    await rig.pass_time(3)

    def live() -> bool:
        since = socket.of(status)[-1].status
        received = latest(socket, quotes)["SPY"]["quote_received_us"]
        return since.HasField("live_since_us") and received >= since.live_since_us

    assert live()
    rig.fake.dxlink.drop()
    await rig.clock.settle()
    bid = latest(socket, quotes)["SPY"]["bid"]
    assert not live() and bid > 0  # the last value, and it is known not to be live
    await rig.pass_time(5)
    assert live()


async def test_json_says_what_the_bytes_say(rig: ApiRig) -> None:
    """API-04: the switch is the client's, and the messages are the same."""
    await rig.log_in()
    rig.fake.dxlink.silent = True
    binary, text = await rig.socket(), await rig.socket(subprotocol="s3t.v1.json")
    for socket in (binary, text):
        assert socket.accepted is not None
        assert socket.accepted["subprotocol"] == socket.subprotocol
        socket.subscribe(status={})
        socket.subscribe(quotes={"symbol": ["SPY"]})
    await rig.pass_time(3)
    assert all(isinstance(data, bytes) for data in binary.raw)
    assert all(isinstance(data, str) for data in text.raw)
    for number in (1, 2):
        assert str(binary.of(number)[0]) == str(text.of(number)[0])
    assert len(binary.of(2)) == len(text.of(2))


async def test_a_message_that_cannot_be_read_ends_the_websocket(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    socket.send("text on a connection of bytes")
    await asyncio.wait_for(socket.task, 5)
    assert socket.bodies() == ["bye"] and socket.closed == 1000


# -------------------------------- a watchlist that is shown (WB-09, SUB-05; WP-1.8, part 2)
# On the fake's own lists, which have every case: a future, an option, a share class that is
# found and has no instrument, a crypto pair, an entry without a kind, and a list of 120.


async def asked(rig: ApiRig, work):  # type: ignore[no-untyped-def]
    task = asyncio.ensure_future(work)
    for _ in range(400):
        if task.done():
            return task.result()
        await rig.pass_time(0.5)
    raise AssertionError("it did not come in time")


async def copied(rig: ApiRig, name: str) -> dict:
    answer = await asked(rig, rig.http.post("/api/watchlists/copy", json={"name": name}))
    assert answer.status_code == 201, answer.text
    return answer.json()["watchlist"]


async def own(rig: ApiRig, name: str, *symbols: str) -> dict:
    entries = [{"symbol": s, "kind": "index" if s == "SPX" else "equity"} for s in symbols]
    answer = await rig.http.post("/api/watchlists", json={"name": name, "entries": entries})
    assert answer.status_code == 201, answer.text
    return answer.json()


def metrics_of(socket: Socket, number: int) -> dict[str, tuple[float, float, str]]:
    """The figures of the metrics that a page holds after every message so far."""
    found = [m.quotes.metrics for m in socket.of(number) if m.quotes.HasField("metrics")]
    table = found[-1]
    assert len(table.broker_iv_rank) == len(table.earnings) == len(table.symbol)
    return {
        s: (table.broker_iv_rank[i], table.broker_iv_rank_at_us[i], table.earnings[i])
        for i, s in enumerate(table.symbol)
    }


def read(rig: ApiRig, since: int, what: str) -> list[str]:
    return [r.path for r in rig.fake.rest.requests[since:] if what in r.path]


async def test_a_list_that_is_shown_asks_three_pairs_a_quoted_symbol(rig: ApiRig) -> None:
    """SUB-05 for a watchlist: the quote, the trade and the summary of every entry that is
    quoted while the list is shown, nothing for any other entry, and nothing when it is
    closed."""
    await rig.log_in()
    core = await copied(rig, "Core")
    since = len(rig.fake.rest.requests)
    socket = await rig.socket()
    number = socket.subscribe(quotes={"list": core["id"]})
    await rig.pass_time(5)
    first = socket.of(number)[0]
    assert first.snapshot and first.quotes.HasField("rows") and first.quotes.HasField("metrics")
    shown = first.quotes.list
    assert (shown.id, shown.name, shown.revision) == (core["id"], "Core", 1)
    kinds = [e.kind for e in shown.entry]
    assert kinds == ["equity", "index", "equity", "future", "option"]
    future, option = shown.entry[3].symbol, shown.entry[4].symbol
    # A row for each entry that is quoted, in the list's order, and none for the others.
    assert list(first.quotes.rows.symbol) == ["SPY", "SPX", "AAPL"]
    held = latest(socket, number)
    assert set(held) == {"SPY", "SPX", "AAPL"} and all(row["last"] > 0 for row in held.values())
    assert notes(socket, number) == [[]]
    at_the_broker = rig.fake.dxlink.subscriptions()
    assert len(at_the_broker) == 9
    assert {symbol for _, symbol in at_the_broker} == {"SPY", "SPX", "AAPL"}
    assert {event for event, _ in at_the_broker} == {"Quote", "Trade", "Summary"}
    assert rig.backend.feed.status().granted == 9
    # No instrument is read for what is not quoted: the kind says it, and nobody is asked.
    paths = read(rig, since, "/instruments/")
    assert len(paths) == 3 and not any(future in p or option in p for p in paths)

    socket.unsubscribe(number)
    await rig.pass_time(1)
    status = rig.backend.feed.status()
    assert not rig.backend.feed.granted()
    assert (status.granted, status.released.pairs) == (0, 9)  # held for the feed's time (SUB-04)
    await rig.pass_time(16)
    assert rig.fake.dxlink.subscriptions() == set()


async def test_an_entry_that_is_not_quoted_asks_for_nothing(rig: ApiRig) -> None:
    """A crypto pair and an entry without a kind are rows without values. A share class that
    the broker calls an equity and has no instrument of says so, as any symbol of the topic."""
    await rig.log_in()
    odd = await copied(rig, "Odd lots")
    since = len(rig.fake.rest.requests)
    socket = await rig.socket()
    number = socket.subscribe(quotes={"list": odd["id"]})
    await rig.pass_time(5)
    first = socket.of(number)[0]
    assert [(e.symbol, e.kind) for e in first.quotes.list.entry] == [
        ("T", "equity"),
        ("BRK/B", "equity"),
        ("BTC/USD", "crypto"),
        ("ZVZZT", "unknown"),
    ]
    assert list(first.quotes.rows.symbol) == ["T", "BRK/B"]
    assert notes(socket, number)[-1] == [("BRK/B", NOTE_KIND_UNKNOWN)]
    assert {symbol for _, symbol in rig.fake.dxlink.subscriptions()} == {"T"}
    assert rig.backend.feed.status().granted == 3
    paths = read(rig, since, "/instruments/")
    assert len(paths) == 2 and not any("BTC" in p or "ZVZZT" in p for p in paths)
    assert list(metrics_of(socket, number)) == ["T", "BRK/B"]

    empty = await copied(rig, "Empty")
    other = socket.subscribe(quotes={"list": empty["id"]})
    await rig.pass_time(2)
    (only,) = socket.of(other)
    assert only.snapshot and only.quotes.list.name == "Empty" and not only.quotes.list.entry
    assert not only.quotes.rows.symbol and not only.quotes.metrics.symbol


async def test_two_windows_with_one_symbol_ask_for_it_once(rig: ApiRig) -> None:
    await rig.log_in()
    one, two = await own(rig, "One", "SPY", "T"), await own(rig, "Two", "AAPL", "SPY")
    first, second = await rig.socket(), await rig.socket()
    a, b = first.subscribe(quotes={"list": one["id"]}), second.subscribe(quotes={"list": two["id"]})
    await rig.pass_time(5)
    assert set(latest(first, a)) == {"SPY", "T"} and set(latest(second, b)) == {"AAPL", "SPY"}
    assert latest(first, a)["SPY"]["last"] > 0 and latest(second, b)["SPY"]["last"] > 0
    at_the_broker = rig.fake.dxlink.subscriptions()
    assert len(at_the_broker) == 9 and {s for _, s in at_the_broker} == {"SPY", "T", "AAPL"}
    status = rig.backend.feed.status()
    assert status.granted == 9 and sorted(c.wanted for c in status.consumers) == [6, 6]
    # One window closes its list: the symbol that the other one shows stays.
    first.unsubscribe(a)
    await rig.pass_time(16)
    assert {s for _, s in rig.fake.dxlink.subscriptions()} == {"AAPL", "SPY"}


async def test_the_metrics_of_a_list_cost_two_requests_and_no_pair(rig: ApiRig) -> None:
    """Decision 3 of the scope: the broker's IV rank and the next earnings date of a row come
    from the market metrics, 50 symbols a request. They are asked before the instruments, which
    are one request a symbol: 100 entries, of which the fake has an instrument of four. The
    batches of a list go one at a time since WP-1.8R (2026-12-23, as its instruments do), so the
    second one is the third request; until then the two went at once (changed with the owner's
    word of that day)."""
    await rig.log_in()
    long = await copied(rig, "Long list")
    assert len(long["entries"]) == 100
    since = len(rig.fake.rest.requests)
    socket = await rig.socket()
    number = socket.subscribe(quotes={"list": long["id"]})
    await rig.pass_time(3)
    paths = [r.path for r in rig.fake.rest.requests[since:]]
    assert "market-metrics" in paths[0] and "/instruments/" in paths[1]
    assert "market-metrics" in paths[2]
    assert rig.backend.feed.status().granted <= 12 and len(metrics_of(socket, number)) == 100
    await rig.pass_time(60)
    assert len(read(rig, since, "market-metrics")) == 2
    assert len(read(rig, since, "/instruments/")) == 100
    at_the_broker = rig.fake.dxlink.subscriptions()
    assert len(at_the_broker) == 12
    assert {symbol for _, symbol in at_the_broker} == {"SPY", "SPX", "AAPL", "T"}
    figures = metrics_of(socket, number)
    assert figures["AAPL"][0] > 100  # above 100, and not cut
    assert math.isnan(figures["X001"][0]) and figures["X001"][2] == ""  # nobody knows it
    # Shown for an hour: the figures are read again as they fall due, in requests of many.
    await rig.pass_time(3600)
    again = read(rig, since, "market-metrics")
    assert 2 < len(again) <= 2 + 2 * 12, len(again)
    assert len(read(rig, since, "/instruments/")) == 100
    assert len(rig.fake.dxlink.subscriptions()) == 12


async def test_a_list_shown_again_asks_for_no_unknown_symbol_again(rig: ApiRig) -> None:
    """WP-1.8, part 2b (decided 2026-12-20): the registry keeps "the broker does not know it" for
    the day. Until then a failed read was dropped, and the 96 unknown names of this list were 96
    requests at every showing, 48 s at the client's rate. The second showing has its notes
    within a second: that rests on no request being made, so that nothing waits at the limiter."""
    await rig.log_in()
    long = await copied(rig, "Long list")
    since = len(rig.fake.rest.requests)
    socket = await rig.socket()
    first = socket.subscribe(quotes={"list": long["id"]})
    await rig.pass_time(63)
    instruments = [r for r in rig.fake.rest.requests[since:] if "/instruments/" in r.path]
    assert len(instruments) == 100 and sum(1 for r in instruments if r.status == 404) == 96
    assert len(notes(socket, first)[-1]) == 96
    socket.unsubscribe(first)
    await rig.pass_time(1)

    since = len(rig.fake.rest.requests)
    second = socket.subscribe(quotes={"list": long["id"]})
    await rig.pass_time(1)
    unknown = notes(socket, second)[-1]
    assert len(unknown) == 96 and {kind for _, kind in unknown} == {NOTE_KIND_UNKNOWN}
    await rig.pass_time(62)
    assert read(rig, since, "/instruments/") == []
    assert len(notes(socket, second)[-1]) == 96
    assert latest(socket, second)["SPY"]["bid"] > 0  # the four that are known have their rows


async def test_the_rank_of_a_row_is_the_rank_of_the_chains_head(rig: ApiRig) -> None:
    """One store of the metrics: the broker's IV rank is the same figure in a list and in the
    top line of a chain (decision 11 of the scope), with its own time."""
    await rig.log_in()
    core = await copied(rig, "Core")
    socket = await rig.socket()
    chain = socket.subscribe(chain={"underlying": "AAPL"})
    number = socket.subscribe(quotes={"list": core["id"]})
    await rig.pass_time(5)
    head = next(m.chain.head for m in socket.of(chain) if m.chain.HasField("head"))
    rank, stamp, _ = metrics_of(socket, number)["AAPL"]
    assert head.HasField("broker_iv_rank") and head.HasField("broker_iv_rank_at_us")
    assert (head.broker_iv_rank, head.broker_iv_rank_at_us) == (rank, stamp)
    assert rank > 100 and stamp > 0
    # An index has a rank too, and the earnings of a row are the head's.
    spx = socket.subscribe(chain={"underlying": "SPX"})
    await rig.pass_time(3)
    head = next(m.chain.head for m in socket.of(spx) if m.chain.HasField("head"))
    assert head.broker_iv_rank == metrics_of(socket, number)["SPX"][0]
    assert head.earnings == metrics_of(socket, number)["SPX"][2] == ""


async def test_an_edit_and_a_deletion_reach_every_window_that_shows_the_list(rig: ApiRig) -> None:
    await rig.log_in()
    mine = await own(rig, "Mine", "SPY", "AAPL")
    first, second = await rig.socket(), await rig.socket()
    a, b = (s.subscribe(quotes={"list": mine["id"]}) for s in (first, second))
    await rig.pass_time(5)
    assert rig.backend.feed.status().granted == 6
    entries = [{"symbol": "T", "kind": "equity"}, {"symbol": "SPY", "kind": "equity"}]
    entries.append({"symbol": "/ESH7", "kind": "future"})
    edit = {"revision": 1, "name": "Renamed", "entries": entries}
    path = f"/api/watchlists/{mine['id']}"
    assert (await rig.http.put(path, json=edit)).status_code == 200
    await rig.pass_time(5)
    for socket, number in ((first, a), (second, b)):
        snapshots = [m for m in socket.of(number) if m.snapshot]
        assert len(snapshots) == 2
        shown = snapshots[-1].quotes.list
        assert (shown.name, shown.revision) == ("Renamed", 2)
        assert [e.symbol for e in shown.entry] == ["T", "SPY", "/ESH7"]
        assert list(snapshots[-1].quotes.rows.symbol) == ["T", "SPY"]
        held = latest(socket, number)
        assert set(held) == {"T", "SPY"} and held["T"]["last"] > 0 and held["SPY"]["last"] > 0
        assert list(metrics_of(socket, number)) == ["T", "SPY"]
    # The entry that went gives its pairs up, the one that came has them.
    assert {sub.symbol for sub in rig.backend.feed.granted()} == {"T", "SPY"}
    # An edit of another list is none of this one.
    await own(rig, "Other", "SPX")
    await rig.pass_time(2)
    assert len([m for m in first.of(a) if m.snapshot]) == 2

    assert (await rig.http.delete(path)).status_code == 204
    await rig.pass_time(2)
    for socket, number in ((first, a), (second, b)):
        last = socket.of(number)[-1]
        assert last.WhichOneof("body") == "refused"
        assert last.refused.kind == REFUSAL_KIND_INVALID and "deleted" in last.refused.reason
    assert not rig.backend.feed.granted()


async def test_a_hidden_page_gives_up_the_pairs_of_its_list(rig: ApiRig) -> None:
    await rig.log_in()
    mine = await own(rig, "Mine", "SPY", "SPX")
    socket = await rig.socket()
    number = socket.subscribe(quotes={"list": mine["id"]})
    lists = socket.subscribe(watchlists={})
    await rig.pass_time(5)
    assert rig.backend.feed.status().granted == 6
    socket.send(ClientMessage(page=Page(hidden=True)))
    await rig.pass_time(12)
    last = socket.of(number)[-1]
    assert last.WhichOneof("body") == "refused" and last.refused.kind == REFUSAL_KIND_HIDDEN
    assert not rig.backend.feed.granted()
    await rig.pass_time(16)
    assert rig.fake.dxlink.subscriptions() == set()
    # What tells of the lists goes on, and a hidden window still hears of an edit.
    edit = {"revision": 1, "name": "Mine", "entries": []}
    await rig.http.put(f"/api/watchlists/{mine['id']}", json=edit)
    await rig.pass_time(1)
    assert [(s.revision, s.count) for s in socket.of(lists)[-1].watchlists.list] == [(2, 0)]


async def test_what_is_no_subscription_to_a_list(rig: ApiRig) -> None:
    await rig.log_in()
    mine = await own(rig, "Mine", "SPY")
    socket = await rig.socket()
    for request, why in (
        ({"list": mine["id"], "symbol": ["SPX"]}, "not both"),
        ({"list": "0" * 12}, "no such list"),
        ({"list": "x" * 65}, "not the id of a list"),
    ):
        number = socket.subscribe(quotes=request)
        await rig.pass_time(1)
        (message,) = socket.of(number)
        assert message.refused.kind == REFUSAL_KIND_INVALID and why in message.refused.reason
    assert rig.fake.dxlink.subscriptions() == set()


async def test_metrics_that_cannot_be_read_are_said_to_be_missing(rig: ApiRig) -> None:
    await rig.log_in()
    mine = await own(rig, "Mine", "SPY", "AAPL")
    rig.fake.rest.fail(100)  # every read, as often as the client tries
    socket = await rig.socket()
    number = socket.subscribe(quotes={"list": mine["id"]})
    await rig.pass_time(40)
    said = [m.quotes.metrics for m in socket.of(number) if m.quotes.HasField("metrics")]
    assert "could not be asked" in said[-1].problem and list(said[-1].symbol) == ["SPY", "AAPL"]
    assert all(math.isnan(rank) for rank in said[-1].broker_iv_rank)
    # Tried again at the next look: the figures come, and the word goes.
    rig.fake.rest.mend()
    await rig.pass_time(120)
    last = [m.quotes.metrics for m in socket.of(number) if m.quotes.HasField("metrics")][-1]
    assert last.problem == "" and last.broker_iv_rank[1] > 100


async def test_a_list_looks_for_due_metrics_by_the_setting(
    tmp_path: Path, clock: VirtualClock
) -> None:
    """`[metrics] look_s` (a setting since 2026-12-20, owner): how often a list that is shown
    looks whether metrics of its rows are due again. Here every ten minutes, where the default
    is one: figures that could not be read are asked again at the next look and not before."""
    config = make_config(tmp_path, 'source = "fake"\n[metrics]\nlook_s = 600\n')
    async with running(config, clock) as rig:
        await rig.up()
        await rig.log_in()
        mine = await own(rig, "Mine", "SPY", "AAPL")
        rig.fake.rest.fail(100)
        socket = await rig.socket()
        number = socket.subscribe(quotes={"list": mine["id"]})
        await rig.pass_time(40)
        rig.fake.rest.mend()

        def problem() -> str:
            return [m.quotes.metrics for m in socket.of(number) if m.quotes.HasField("metrics")][
                -1
            ].problem

        assert "could not be asked" in problem()
        since = len(rig.fake.rest.requests)
        await rig.pass_time(480)  # eight looks of the default
        assert "could not be asked" in problem() and not read(rig, since, "market-metrics")
        await rig.pass_time(120)
        assert problem() == "" and len(read(rig, since, "market-metrics")) == 1


# ------------------------------------- WP-1.8R, part 2 (2026-12-23): why a row has no figures
# The review of that day: a row before its first read, a row the broker has no metrics of and a
# row without a stated rank read alike on the wire (NaN and no text).


def test_a_row_says_why_it_has_no_rank() -> None:
    at = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
    report = EarningsFacts(date(2027, 1, 28), "after_close", False)
    figures = {
        "AAPL": MarketMetrics("AAPL", None, report, (), 0.2, at, 45.67, at),
        "T": MarketMetrics("T", None, report),  # its metrics, and no rank in them
        "/ES": None,  # read: the broker has none
    }
    rows = metric_rows(["AAPL", "T", "/ES", "NEW"], figures, at)
    assert list(rows.symbol) == ["AAPL", "T", "/ES", "NEW"]
    assert list(rows.missing) == ["", "unstated", "none", "unread"]
    assert rows.broker_iv_rank[0] == 45.67 and all(math.isnan(r) for r in rows.broker_iv_rank[1:])
    assert list(rows.earnings) == ["2027-01-28", "2027-01-28", "", ""]


async def test_the_rows_of_a_list_say_what_was_read_of_them(rig: ApiRig) -> None:
    """Not read yet, while the broker is away; then read, with a symbol that nobody knows."""
    await rig.log_in()
    one = await own(rig, "One", "SPY", "X001")
    rig.fake.rest.fail(50)
    socket = await rig.socket()
    number = socket.subscribe(quotes={"list": one["id"]})
    await rig.pass_time(1)
    first = socket.of(number)[0].quotes.metrics
    assert list(first.symbol) == ["SPY", "X001"] and list(first.missing) == ["unread", "unread"]
    await rig.pass_time(30)
    away = [m.quotes.metrics for m in socket.of(number) if m.quotes.HasField("metrics")][-1]
    assert list(away.missing) == ["unread", "unread"] and "could not be asked" in away.problem
    rig.fake.rest.mend()
    await rig.pass_time(120)
    read_now = [m.quotes.metrics for m in socket.of(number) if m.quotes.HasField("metrics")][-1]
    assert list(read_now.missing) == ["", "none"] and read_now.problem == ""
    assert not math.isnan(read_now.broker_iv_rank[0]) and math.isnan(read_now.broker_iv_rank[1])
    await socket.close()
