"""The ``chain`` topic and the bulk route of an expiration (API-05, API-06, SUB-04, SUB-05; WP-1.2):
the way from the chain service to the message and to Arrow. What the service computes is tested in
``tests/analysis/test_chain_service.py``."""

import asyncio
import math
from urllib.parse import quote

import pyarrow as pa
import pytest

from s3t.api.chain_rows import ARROW_TYPE
from s3t.broker.interface import AuthError
from s3t.wire.v1.chain_pb2 import GREEKS_SOURCE_OWN, ChainRows, ChainSide
from s3t.wire.v1.channel_pb2 import (
    NOTE_KIND_UNKNOWN,
    NOTE_KIND_WINDOW,
    REFUSAL_KIND_INVALID,
    REFUSAL_KIND_UNAVAILABLE,
    ChainTopic,
    Change,
    ClientMessage,
)

from .conftest import ApiRig, Socket
from .test_ticket import call

pytestmark = pytest.mark.anyio

KEY = "SPY:2026-12-18"  # a third Friday that the fake lists on ASOF
ROWS = f"/api/chain?underlying=SPY&expiration={KEY}"
"""The bulk route of that expiration (API-06)."""
SIDE = [f.name for f in ChainSide.DESCRIPTOR.fields]


def check_lengths(rows: ChainRows) -> int:
    n = len(rows.strike)
    assert len(rows.expiration) == len(rows.iv) == n
    for side in (rows.call, rows.put):
        assert {len(getattr(side, name)) for name in SIDE} == {n}
    return n


def held(socket: Socket, number: int) -> dict[float, tuple[float, float, int]]:
    """What a page holds after every message so far: per strike the call's bid, its delta and
    the source of its Greeks."""
    found: dict[float, tuple[float, float, int]] = {}
    for message in socket.of(number):
        if message.WhichOneof("body") != "chain":
            continue
        if message.snapshot:
            found = {}
        rows = message.chain.rows
        for i in range(check_lengths(rows)):
            found[rows.strike[i]] = (rows.call.bid[i], rows.call.delta[i], rows.call.source[i])
    return found


async def test_a_snapshot_then_what_changes(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(chain={"underlying": "SPY", "window": [{"expiration": KEY}]})
    await rig.pass_time(2)
    first = socket.of(number)[0]
    assert first.snapshot and first.WhichOneof("body") == "chain"
    chain = first.chain
    assert chain.head.underlying == "SPY" and chain.head.kind == "etf" and chain.head.spot > 0
    assert chain.head.stale_after_s == 120.0
    keys = [e.key for e in chain.expiration]
    assert KEY in keys and [e.index for e in chain.expiration] == list(range(len(keys)))
    december = chain.expiration[keys.index(KEY)]
    assert december.settlement == "pm" and december.standard and december.strikes > 100
    assert check_lengths(chain.rows) == 40 and set(chain.rows.expiration) == {december.index}
    assert chain.notes.note == []
    await rig.pass_time(10)
    # An open expiration has its expected move from its own quotes. One that is not asked for has
    # it from the broker's IV, and says so (WP-1.4D).
    methods = {
        e.index: e.expected_move_method for m in socket.of(number) for e in m.chain.expiration
    }
    assert methods[december.index].startswith("straddle")
    assert {v for i, v in methods.items() if i != december.index} == {"broker iv"}
    page = held(socket, number)
    assert len(page) == 40
    own = [v for v in page.values() if v[2] == GREEKS_SOURCE_OWN]
    assert len(own) >= 30 and all(0 < delta < 1 for _, delta, _ in own)
    later = socket.of(number)[1:]
    assert later and not any(m.snapshot for m in later)
    # The expirations come when they changed (all of them with the first fit), not with every row.
    assert any(m.chain.HasField("rows") and not m.chain.expiration for m in later)
    await socket.close()


async def test_a_window_too_wide_or_too_many_is_refused(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    wide = socket.subscribe(
        chain={
            "underlying": "SPY",
            "window": [{"expiration": KEY, "low": 400.0, "high": 800.0}],
        }
    )
    many = socket.subscribe(chain={"underlying": "SPY", "window": [{"expiration": KEY}] * 9})
    half = socket.subscribe(
        chain={"underlying": "SPY", "window": [{"expiration": KEY, "low": 1.0}]}
    )
    empty = socket.subscribe(chain={"underlying": "", "window": []})
    await rig.pass_time(3)
    for n, text in (
        (wide, "holds 120 at most"),
        (many, "a view holds 8"),
        (half, "both ends"),
        (empty, "not a symbol"),
    ):
        (message,) = socket.of(n)
        assert message.refused.kind == REFUSAL_KIND_INVALID and text in message.refused.reason
    await socket.close()


async def test_notes_for_an_unknown_symbol_and_expiration(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    nope = socket.subscribe(
        chain={"underlying": "NOPE", "window": [{"expiration": "NOPE:2026-12-18"}]}
    )
    old = socket.subscribe(
        chain={"underlying": "SPY", "window": [{"expiration": "SPY:2020-01-17"}]}
    )
    await rig.pass_time(3)
    notes = socket.of(nope)[0].chain.notes.note
    assert [(n.symbol, n.kind) for n in notes] == [("NOPE", NOTE_KIND_UNKNOWN)]
    notes = socket.of(old)[0].chain.notes.note
    assert [(n.symbol, n.kind) for n in notes] == [("SPY:2020-01-17", NOTE_KIND_WINDOW)]
    await socket.close()


async def test_an_unknown_underlying_is_asked_of_the_broker_once(rig: ApiRig) -> None:
    """WP-1.8, part 2b: the registry keeps "not found" for the day, for every reader. A chain
    of an unknown underlying that is opened again says the same and asks nothing."""
    await rig.log_in()
    socket = await rig.socket()
    asked = {"underlying": "NOPE", "window": [{"expiration": "NOPE:2026-12-18"}]}
    made = []
    for _ in range(2):
        since = len(rig.fake.rest.requests)
        number = socket.subscribe(chain=asked)
        await rig.pass_time(3)
        notes = socket.of(number)[0].chain.notes.note
        assert [(n.symbol, n.kind) for n in notes] == [("NOPE", NOTE_KIND_UNKNOWN)]
        socket.unsubscribe(number)
        await rig.pass_time(1)
        made.append([r.path for r in rig.fake.rest.requests[since:] if "NOPE" in r.path])
    assert len(made[0]) == 1 and made[1] == []
    await socket.close()


async def test_a_choice_of_a_symbol_brings_a_chain_that_was_not_found(rig: ApiRig) -> None:
    """The review of 2026-12-23, the finding's own case: SPY is open, and the broker answers 404
    for its chain once. The chain said "unknown" until a restart. Decided that day (owner): a
    person's choice of the symbol drops the kept "not found", also of the symbol that is
    followed already, and the chain that is shown reads again: one request."""
    await rig.log_in()
    assert (await call(rig, rig.http.put("/api/selection", json={"symbol": "SPY"}))).is_success
    socket = await rig.socket()
    rig.fake.rest.fail(1, status=404)
    number = socket.subscribe(chain={"underlying": "SPY", "window": [{"expiration": KEY}]})
    await rig.pass_time(120)
    notes = socket.of(number)[-1].chain.notes.note
    assert [(n.symbol, n.kind) for n in notes] == [("SPY", NOTE_KIND_UNKNOWN)]
    chains = [r for r in rig.fake.rest.requests if r.path == "/option-chains/SPY/nested"]
    assert len(chains) == 1

    # SPY is chosen, which is followed already: the selection does not move, the chain reads.
    chosen = await call(rig, rig.http.put("/api/selection", json={"symbol": "SPY"}))
    assert chosen.json() == {"symbol": "SPY", "ticket": None}
    await rig.pass_time(5)
    assert not strikes(socket, number)  # the first message had the note alone
    assert len(held(socket, number)) > 20  # the rows of the window, with their quotes
    whole = [m.chain for m in socket.of(number) if m.snapshot][-1]
    assert not whole.notes.note and whole.head.kind == "etf"
    chains = [r for r in rig.fake.rest.requests if r.path == "/option-chains/SPY/nested"]
    assert len(chains) == 2
    await socket.close()


async def test_a_closed_subscription_is_held_by_the_feed(rig: ApiRig) -> None:
    """SUB-04: the feed's hold, 15 s by default, and its bound of 1,000 pairs. No consumer asks
    for the pairs in that time (until 2026-12-03 the chain's own `chain-held` did, for 60 s)."""
    await rig.log_in()
    socket = await rig.socket()
    asked = {"underlying": "SPY", "window": [{"expiration": KEY}], "extras": True}
    number = socket.subscribe(chain=asked)
    await rig.pass_time(15)
    window = rig.fake.dxlink.subscriptions()
    # The underlying; the quote and the trade of 80 contracts. No Greeks event: the rows show own
    # values (decision 10). The five strikes of the surface's row are among them. No summary:
    # the open interest was collected by a sweep, which is over and left nothing (SUB-06).
    assert len(window) == 2 + 2 * 80 and not any(e in ("Greeks", "Summary") for e, _ in window)
    assert rig.backend.interest.status().sweeps == 1
    socket.unsubscribe(number)
    await rig.pass_time(1)
    status = rig.backend.feed.status()
    assert status.consumers == () and status.granted == 0
    # All that the connection had been sent by then.
    assert len(window) == status.released.pairs == status.sent <= status.released.bound == 1000
    assert window == rig.fake.dxlink.subscriptions()
    # Opened again within the hold: nothing is asked of the broker for the window, and its quotes
    # are in the first message, with their values. Until WP-1.5, part 2, they came in the second:
    # the window is asked for when the documents are read, the grant follows 50 ms later, and the
    # snapshot was taken in between. It waits for that grant now.
    sent = len(rig.fake.dxlink.received)
    again = socket.subscribe(chain=asked)
    await rig.pass_time(1)
    first = socket.of(again)[0]
    assert first.snapshot and first.chain.head.spot > 0
    sides = (first.chain.rows.call, first.chain.rows.put)
    assert sum(1 for side in sides for bid in side.bid if bid > 0) > 30
    assert sum(1 for side in sides for s in side.source if s == GREEKS_SOURCE_OWN) > 30
    assert sum(1 for side in sides for n in side.open_interest if n >= 0) == 80  # kept for the day
    page = held(socket, again)
    assert sum(1 for bid, _, _ in page.values() if bid > 0) > 30
    assert sum(1 for _, _, source in page.values() if source == GREEKS_SOURCE_OWN) > 30
    changes = [m for m in rig.fake.dxlink.received[sent:] if m["type"] == "FEED_SUBSCRIPTION"]
    touched = {(e["type"], e["symbol"]) for m in changes for e in m.get("add", ())}
    assert not touched & window
    socket.unsubscribe(again)
    await rig.pass_time(25)
    status = rig.backend.feed.status()
    assert (status.released.pairs, status.sent) == (0, 0)
    assert rig.fake.dxlink.subscriptions() == set()
    await socket.close()


def strikes(socket: Socket, number: int) -> list[float]:
    """The strikes of the rows of a subscription's first message."""
    return list(socket.of(number)[0].chain.rows.strike)


def change(socket: Socket, number: int, statement: int = 0, **asked: object) -> None:
    topic = ChainTopic(**asked)  # type: ignore[arg-type]
    socket.send(ClientMessage(change=Change(id=number, chain=topic, statement=statement)))


async def test_a_change_moves_what_a_subscription_asks(rig: ApiRig) -> None:
    """WP-1.4D: the rows in view move with a scroll. The subscription keeps its number and gets
    no new snapshot; the rows that came in are sent whole, with their quotes a second later."""
    await rig.log_in()
    socket = await rig.socket()
    probe = socket.subscribe(chain={"underlying": "SPY", "window": [{"expiration": KEY}]})
    await rig.pass_time(3)
    around = strikes(socket, probe)  # 20 each side of the money
    keys = [e.key for e in socket.of(probe)[0].chain.expiration]
    other = keys[keys.index(KEY) + 1]
    socket.unsubscribe(probe)
    await rig.pass_time(30)  # past the feed's hold: nothing of the probe is left
    assert rig.fake.dxlink.subscriptions() == set()

    # Rows below the money, away from the five strikes that the expiration's own row asks.
    first = [{"expiration": KEY, "low": around[2], "high": around[7]}]
    number = socket.subscribe(chain={"underlying": "SPY", "window": first})
    await rig.pass_time(5)
    assert sorted(held(socket, number)) == around[2:8]
    assert not any(e in ("Summary", "Greeks") for e, _ in rig.fake.dxlink.subscriptions())
    chain = rig.backend.feed.status().consumers[0]
    assert (chain.name, chain.wanted) == ("chain", 2 + 2 * 6)

    moved = [{"expiration": KEY, "low": around[5], "high": around[14]}]
    seen = len(socket.of(number))
    change(socket, number, underlying="SPY", window=moved, listed=[other], extras=True)
    await rig.pass_time(0.5)
    later = socket.of(number)[seen:]
    assert later and not any(m.snapshot for m in later)
    came = {k for m in later for k in m.chain.rows.strike}
    assert around[8:15] == sorted(came - set(around[5:8]))  # each row that came in, whole
    page = held(socket, number)
    assert all(math.isnan(page[k][0]) for k in around[8:15])  # their quotes rest for a second
    assert rig.backend.feed.status().resting > 0

    # The row of the list that came into view has its own figure a flush after the quotes of its
    # five strikes, and not with the next turn of the 5 s timer, which is 5 s away here (found
    # 2026-12-04, WP-1.4D: it showed the broker's figure for up to 6 s; WP-1.5, part 2).
    await rig.pass_time(3)
    methods = {e.key: e.expected_move_method for m in socket.of(number) for e in m.chain.expiration}
    assert methods[other].startswith("straddle")

    await rig.pass_time(5)
    page = held(socket, number)
    assert sum(1 for k in around[8:15] if page[k][0] > 0) >= 6
    assert not any(m.snapshot for m in socket.of(number)[1:])
    status = rig.backend.feed.status()
    chain = next(c for c in status.consumers if c.name == "chain")
    # The underlying, and the quote and the trade of the 10 rows now in view. The open interest
    # is no pair of the view (SUB-06).
    assert chain.wanted == chain.granted == 2 + 4 * 10 and status.resting == 0
    # The row of the list that came into view has its figures from its own five strikes now;
    # the rows that nothing states have the broker's.
    methods = {e.key: e.expected_move_method for m in socket.of(number) for e in m.chain.expiration}
    assert methods[other].startswith("straddle") and methods[KEY] == methods[other]
    assert set(methods.values()) == {"broker iv", methods[KEY]}
    # The three rows that went out of view were let go, and the feed holds them for its time.
    assert status.released.pairs == 2 * 3
    await socket.close()


async def test_every_message_names_its_statement_and_a_change_is_answered(rig: ApiRig) -> None:
    """The rule of a change (channel.proto; WP-1.5R, part 2). The page drops what it no longer
    asks when the backend names the statement, not when it sends one: so it must be told which
    statement a message is made with, and be answered also where nothing came in."""
    await rig.log_in()
    socket = await rig.socket()
    probe = socket.subscribe(chain={"underlying": "SPY", "window": [{"expiration": KEY}]})
    await rig.pass_time(3)
    around = strikes(socket, probe)
    assert {m.statement for m in socket.of(probe)} == {0}  # a client that numbers nothing
    socket.unsubscribe(probe)

    def window(low: int, high: int) -> list[dict[str, object]]:
        return [{"expiration": KEY, "low": around[low], "high": around[high]}]

    number = socket.subscribe(chain={"underlying": "SPY", "window": window(2, 7)}, statement=3)
    await rig.pass_time(3)
    assert socket.of(number)[0].snapshot
    assert {m.statement for m in socket.of(number)} == {3}

    # A change is named by the first message after it, which has the rows that came in.
    seen = len(socket.of(number))
    change(socket, number, 4, underlying="SPY", window=window(5, 14))
    await rig.pass_time(0.5)
    first, *later = socket.of(number)[seen:]
    assert first.statement == 4 and not first.snapshot
    assert set(around[8:15]) <= set(first.chain.rows.strike)
    assert all(m.statement == 4 for m in later)

    # One that asks what is asked already is answered too, with nothing in it.
    seen = len(socket.of(number))
    change(socket, number, 5, underlying="SPY", window=window(5, 14))
    await rig.clock.settle()
    answer = socket.of(number)[seen]
    assert answer.statement == 5 and len(answer.chain.rows.strike) == 0

    # Two changes at once: the first is overtaken. No message names it, and the message that
    # names the second has every row that it asks and the statement told last did not, also
    # the three that the first asked too (the page would have dropped none of them for it).
    seen = len(socket.of(number))
    change(socket, number, 6, underlying="SPY", window=window(12, 21))
    change(socket, number, 7, underlying="SPY", window=window(10, 19))
    await rig.pass_time(0.5)
    first, *later = socket.of(number)[seen:]
    assert first.statement == 7 and all(m.statement == 7 for m in later)
    assert set(around[15:20]) <= set(first.chain.rows.strike)
    await socket.close()


async def test_a_change_that_cannot_be_served_ends_the_subscription(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    window = [{"expiration": KEY}]
    numbers = [socket.subscribe(chain={"underlying": "SPY", "window": window}) for _ in range(4)]
    await rig.pass_time(3)
    lost, wide, many, keyless = numbers
    change(socket, lost, underlying="SPX", window=window)
    change(socket, wide, underlying="SPY", window=[{"expiration": KEY, "low": 1.0, "high": 9e3}])
    change(socket, many, underlying="SPY", listed=[f"SPY:{n}" for n in range(41)])
    change(socket, keyless, underlying="SPY", listed=[""])
    await rig.pass_time(1)
    for number, text in (
        (lost, "keeps the underlying"),
        (wide, "holds 120 at most"),
        (many, "a view holds 40"),
        (keyless, "not the key"),
    ):
        refused = socket.of(number)[-1].refused
        assert refused.kind == REFUSAL_KIND_INVALID and text in refused.reason, refused
    assert rig.backend.feed.status().consumers == ()  # every view is closed
    change(socket, lost, underlying="SPY", window=window)  # it has ended: ignored
    again = socket.subscribe(chain={"underlying": "SPY", "window": window})
    await rig.pass_time(1)
    assert socket.of(again)[0].snapshot
    await socket.close()


async def test_a_change_before_the_snapshot_is_in_it(rig: ApiRig) -> None:
    """The documents of a new underlying take a moment; what the page asks meanwhile counts."""
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(chain={"underlying": "AAPL"})
    change(socket, number, underlying="AAPL", listed=["AAPL:2026-12-18"])
    await rig.pass_time(8)  # the figures of the expirations are made again every 5 s
    first = socket.of(number)[0]
    assert first.snapshot and len(first.chain.rows.strike) == 0
    methods = {e.key: e.expected_move_method for m in socket.of(number) for e in m.chain.expiration}
    assert methods["AAPL:2026-12-18"].startswith("straddle")
    await socket.close()


async def test_the_topic_is_unavailable_without_its_data(rig: ApiRig) -> None:
    """GEN-04: without T1 the topic is refused and says why."""
    await rig.log_in()
    rig.fake.rest.expire_tokens()
    rig.fake.rest.refuse_renewal()
    with pytest.raises(AuthError):
        await rig.backend.broker.equity("SPY")
    socket = await rig.socket()
    number = socket.subscribe(chain={"underlying": "SPY", "window": [{"expiration": KEY}]})
    await rig.clock.settle()
    (message,) = socket.of(number)
    assert message.refused.kind == REFUSAL_KIND_UNAVAILABLE
    assert message.refused.reason.startswith("the broker refuses its data: ")
    answer = await rig.http.get(ROWS)
    assert answer.status_code == 503 and answer.json()["code"] == "unavailable"
    await socket.close()


# --- the bulk route (API-06) ----------------------------------------------------------------------


async def get(rig: ApiRig, path: str):
    """A route that reads from the broker waits for its limiter, which sleeps on the clock."""
    asked = asyncio.ensure_future(rig.http.get(path))
    while not asked.done():
        await rig.pass_time(0.5)
    return asked.result()


async def test_a_whole_expiration_as_arrow(rig: ApiRig) -> None:
    await rig.log_in()
    answer = await get(rig, ROWS)
    assert answer.status_code == 200 and answer.headers["content-type"] == ARROW_TYPE
    table = pa.ipc.open_stream(answer.content).read_all()
    meta = {k.decode(): v.decode() for k, v in (table.schema.metadata or {}).items()}
    assert meta["underlying"] == "SPY" and meta["key"] == KEY and meta["settlement"] == "pm"
    # The entry was not in the metadata until 2026-11-29, and this line read its own default.
    assert int(meta["strikes"]) == table.num_rows > 100
    assert meta["expiration_kind"] in ("regular", "weekly", "quarterly", "end_of_month", "other")
    strikes = table.column("strike").to_pylist()
    assert strikes == sorted(strikes)
    names = set(table.column_names)
    for side in ("call", "put"):
        assert {f"{side}_{n}" for n in ("symbol", "bid", "iv", "delta", "source", "stale")} <= names
    # Nothing holds this expiration: no quotes, and NaN, never null, for every missing number.
    bids = table.column("call_bid")
    assert bids.null_count == 0 and all(math.isnan(x) for x in bids.to_pylist())

    socket = await rig.socket()
    socket.subscribe(chain={"underlying": "SPY", "window": [{"expiration": KEY}]})
    await rig.pass_time(10)
    table = pa.ipc.open_stream((await get(rig, ROWS)).content).read_all()
    sources = table.column("call_source").to_pylist()
    assert sources.count("own") >= 30
    await socket.close()


async def test_the_bulk_route_takes_its_symbol_as_a_parameter(rig: ApiRig) -> None:
    """Decided 2026-12-19 (WP-1.8): a symbol is the broker's name of an instrument and can hold
    a slash, so it never travels as a segment of a path. The route that had it there went when the
    page had moved (2026-12-20, part 3)."""
    await rig.log_in()
    # A symbol with a slash reaches the service whole: the broker is asked for it, by its name.
    for symbol in ("BRK/B", "/ES"):
        before = len(rig.fake.rest.requests)
        asked_for = f"/api/chain?underlying={quote(symbol, safe='')}&expiration={KEY}"
        answer = await get(rig, asked_for)
        assert (answer.status_code, answer.json()["code"]) == (404, "chain"), answer.text
        assert "the broker knows no stock, ETF or index" in answer.json()["message"]
        asked = [r.path for r in rig.fake.rest.requests[before:]]
        assert len(asked) == 1 and asked[0].endswith(f"/equities/{symbol}"), asked

    # In a path there is no route for any symbol.
    gone = await get(rig, f"/api/chain/SPY/{KEY}")
    assert (gone.status_code, gone.json()["code"]) == (404, "http")
    for bad in (
        "/api/chain",
        "/api/chain?underlying=SPY",
        f"/api/chain?underlying=&expiration={KEY}",
    ):
        refused = await rig.http.get(bad)
        assert (refused.status_code, refused.json()["code"]) == (422, "invalid"), bad


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/api/chain?underlying=NOPE&expiration=NOPE:2026-12-18", 404, "chain"),
        ("/api/chain?underlying=SPY&expiration=SPY:2020-01-17", 404, "chain"),
    ],
)
async def test_what_the_bulk_route_refuses(rig: ApiRig, path: str, status: int, code: str) -> None:
    await rig.log_in()
    answer = await get(rig, path)
    assert answer.status_code == status and answer.json()["code"] == code


async def test_the_health_route_has_the_chain(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    socket.subscribe(chain={"underlying": "SPY", "window": [{"expiration": KEY}]})
    await rig.pass_time(10)
    chain = (await rig.http.get("/api/health")).json()["chain"]
    assert "grace_s" not in chain and chain["flushes"] > 0 and chain["largest"] > 0
    assert [u["underlying"] for u in chain["underlyings"]] == ["SPY"]
    await socket.close()
