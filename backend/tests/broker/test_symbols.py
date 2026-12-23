"""The search of symbols and the broker's lists as neutral records (GEN-09, GEN-01; WP-1.8,
part 1).

The parsers' cases are the shapes that the live check of 2026-12-19 saw (note B, addendum of that
date), written by hand with invented values, and the shapes of the published schema where it
differs. The reads run against the fake broker, whose names and lists are made up.
"""

import logging
from typing import Any

import httpx
import pytest

from s3t.broker.fake.market import WATCHLIST_USER_ID, SyntheticMarket
from s3t.broker.fake.rest import FakeTastytrade
from s3t.broker.interface import (
    AuthError,
    BrokerProtocolError,
    BrokerWatchlist,
    PublicWatchlist,
    RateLimited,
    SymbolMatch,
    WatchlistEntry,
)
from s3t.broker.tastytrade.rest import TastytradeRest
from s3t.broker.tastytrade.symbols import (
    parse_matches,
    parse_public_watchlists,
    parse_watchlists,
)

from .conftest import MakeClient

# ---------------------------------------------------------------------- the search: shapes

STOCK = {
    "symbol": "AAPL",
    "description": "APPLE INC",
    "instrument-type": "Equity",
    "options": True,
    "listed-market": "XNAS",
    "price-increments": "0.0001 under 1, then 0.01",
    "trading-hours": "regular and extended",
}
FUND = {**STOCK, "symbol": "SPY", "description": "SPDR S&P 500 ETF TRUST", "etf": True}
INDEX = {
    "symbol": "SPX",
    "description": "S&P 500 INDEX",
    "instrument-type": "Index",
    "options": True,
}
FUTURE = {
    "symbol": "/ES",
    "description": "E-Mini S&P 500",
    "instrument-type": "Future",
    "options": True,
    "listed-market": "XCME",
}
SHARE_CLASS = {
    **STOCK,
    "symbol": "BRK/B",
    "description": "BERKSHIRE HATHAWAY INC",
    "options": False,
}


def test_a_match_with_the_fund_mark_and_one_without() -> None:
    """Live the mark is true or absent (2026-12-19). False was never seen, and is read."""
    found = parse_matches({"items": [FUND, STOCK, {**STOCK, "etf": False}]})
    assert found == [
        SymbolMatch("SPY", "SPDR S&P 500 ETF TRUST", "equity", True, True),
        SymbolMatch("AAPL", "APPLE INC", "equity", True, None),
        SymbolMatch("AAPL", "APPLE INC", "equity", True, False),
    ]


def test_an_index_has_no_listed_market() -> None:
    assert "listed-market" not in INDEX
    assert parse_matches({"items": [INDEX]}) == [SymbolMatch("SPX", "S&P 500 INDEX", "index", True)]


def test_a_future_and_a_share_class_keep_their_slash() -> None:
    found = parse_matches({"items": [FUTURE, SHARE_CLASS]})
    assert [(m.symbol, m.kind, m.options) for m in found] == [
        ("/ES", "future", True),
        ("BRK/B", "equity", False),
    ]


def test_a_text_that_matches_nothing_is_an_empty_answer() -> None:
    """Live: 200 with an empty list, no 404."""
    assert parse_matches({"items": []}) == []


def test_twenty_matches_in_the_brokers_order() -> None:
    items = [{**STOCK, "symbol": f"SP{n:02d}"} for n in range(20, 0, -1)]
    found = parse_matches({"items": items})
    assert [m.symbol for m in found] == [f"SP{n:02d}" for n in range(20, 0, -1)]


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("Equity", "equity"),
        ("Index", "index"),
        ("Future", "future"),
        ("Equity Option", "option"),
        ("Future Option", "option"),
        ("Cryptocurrency", "crypto"),
        ("Unknown", "unknown"),
        ("Bond", "unknown"),  # a type the module does not know costs nothing
        (None, "unknown"),
        (7, "unknown"),
    ],
)
def test_the_kinds(kind: object, expected: str) -> None:
    doc = {k: v for k, v in {**STOCK, "instrument-type": kind}.items() if v is not None}
    assert parse_matches({"items": [doc]})[0].kind == expected


def test_what_a_match_may_lack() -> None:
    found = parse_matches({"items": [{"symbol": "X", "options": "yes", "etf": 1}]})
    assert found == [SymbolMatch("X", "", "unknown", None, None)]


def test_the_published_shapes_of_the_answer_are_read_too() -> None:
    """The schema calls `data` one object; the live answer has `data.items`."""
    assert parse_matches(STOCK) == parse_matches({"items": [STOCK]}) == parse_matches([STOCK])


@pytest.mark.parametrize(
    "data",
    [
        {"items": "none"},
        {"items": [1]},
        {"items": [{"description": "no symbol"}]},
        {"items": [{**STOCK, "symbol": ""}]},
        {"items": [{**STOCK, "symbol": 5}]},
        {},
        "text",
        None,
    ],
)
def test_an_answer_of_the_search_that_is_no_list(data: Any) -> None:
    with pytest.raises(BrokerProtocolError, match="symbol search"):
        parse_matches(data)


# ---------------------------------------------------------------------- the lists: shapes

USER = 4200004200  # invented, as every value here; live it is a number, and the id a text
LIST = {
    "id": "31",
    "name": "Made up",
    "order-index": 2,
    "is-automated": False,
    "user-id": USER,
    "watchlist-entries": [
        {"symbol": "SPY", "instrument-type": "Equity"},
        {"symbol": "SPX", "instrument-type": "Index"},
        {"symbol": "/ESH7", "instrument-type": "Future"},
        {"symbol": "SPY   270115C00600000", "instrument-type": "Equity Option"},
        {"symbol": "BTC/USD", "instrument-type": "Cryptocurrency"},
        {"symbol": "ZVZZT"},
    ],
}


def test_a_list_with_a_future_and_an_option_among_its_entries() -> None:
    assert parse_watchlists({"items": [LIST]}) == [
        BrokerWatchlist(
            "Made up",
            (
                WatchlistEntry("SPY", "equity"),
                WatchlistEntry("SPX", "index"),
                WatchlistEntry("/ESH7", "future"),
                WatchlistEntry("SPY   270115C00600000", "option"),
                WatchlistEntry("BTC/USD", "crypto"),
                WatchlistEntry("ZVZZT", "unknown"),
            ),
        )
    ]


def test_the_lists_come_in_the_brokers_order() -> None:
    """By the broker's own index; the answer's order where it is equal or missing."""
    lists = [
        {**LIST, "name": "c", "order-index": 9999},
        {**LIST, "name": "b", "order-index": 2},
        {**LIST, "name": "a", "order-index": 1},
        {**LIST, "name": "d", "order-index": 2},
        {k: v for k, v in LIST.items() if k != "order-index"} | {"name": "e"},
    ]
    assert [w.name for w in parse_watchlists({"items": lists})] == ["a", "b", "d", "c", "e"]


def test_the_owner_of_a_list_is_in_no_record() -> None:
    found = parse_watchlists({"items": [LIST]})
    assert str(USER) not in repr(found)
    assert {f for w in found for f in w.__slots__} == {"name", "entries"}


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ([], ()),
        (None, ()),
        # The published schema calls the entries an object; the live answer has an array.
        ({"0": {"symbol": "T", "instrument-type": "Equity"}}, (WatchlistEntry("T", "equity"),)),
        ({"symbol": "T", "instrument-type": "Equity"}, (WatchlistEntry("T", "equity"),)),
    ],
)
def test_the_entries_of_a_list(entries: Any, expected: tuple[WatchlistEntry, ...]) -> None:
    doc = {k: v for k, v in {**LIST, "watchlist-entries": entries}.items() if v is not None}
    assert parse_watchlists({"items": [doc]})[0].entries == expected
    assert parse_watchlists(doc) == parse_watchlists([doc])  # one object, and a bare list


@pytest.mark.parametrize(
    "data",
    [
        {"items": {"name": "x"}},
        {"items": ["x"]},
        {"items": [{**LIST, "watchlist-entries": "SPY"}]},
        {"items": [{**LIST, "watchlist-entries": ["SPY"]}]},
        {},
        7,
    ],
)
def test_an_answer_of_the_lists_that_is_no_list(data: Any) -> None:
    """Until 2026-12-23 also a list without a name and an entry without a symbol, three cases
    here: each is left out by itself now (WP-1.8R; the test below; with the owner's word)."""
    with pytest.raises(BrokerProtocolError, match="watchlists"):
        parse_watchlists(data)


def test_an_entry_without_a_symbol_and_a_list_without_a_name_are_left_out(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The review of 2026-12-23: one such entry, or one such list, failed the read of all the
    person's lists. Each is left out by itself, counted, and the counts are logged once a read,
    without a name and without a symbol."""
    odd = [
        {"instrument-type": "Equity"},
        {"symbol": "T", "instrument-type": "Equity"},
        {"symbol": "", "instrument-type": "Equity"},
        {"symbol": 7},
    ]
    lists = [
        {**LIST, "name": "Odd ones", "watchlist-entries": odd},
        {**LIST, "name": None},
        {**LIST, "name": ""},
        {**LIST, "name": "Whole"},
    ]
    with caplog.at_level(logging.DEBUG):
        found = parse_watchlists({"items": lists})
    assert [(w.name, len(w.entries)) for w in found] == [("Odd ones", 1), ("Whole", 6)]
    assert found[0].entries == (WatchlistEntry("T", "equity"),)
    said = [r.getMessage() for r in caplog.records]
    assert said == ["watchlists: 3 entries without a symbol and 2 lists without a name left out"]
    with caplog.at_level(logging.DEBUG):
        assert len(parse_watchlists({"items": [LIST]})) == 1
    assert len(caplog.records) == 1  # nothing is said of an answer that is whole


def test_a_public_list_states_its_name_and_its_size() -> None:
    """Under `counts-only` a list is three keys (the owner's run of the check, 2026-12-19): no
    group, no index, no entries."""
    counted = [
        {"id": "12", "name": "Made-up sector", "watchlist-entry-count": 212},
        {"id": "7", "name": "Made-up movers", "watchlist-entry-count": 0},
    ]
    assert parse_public_watchlists({"items": counted}) == [
        PublicWatchlist("Made-up sector", 212),
        PublicWatchlist("Made-up movers", 0),  # the order of the answer: there is no index
    ]


def test_a_public_list_that_came_whole_is_counted() -> None:
    """Not what the client asks for, and read all the same: the keys of a list with its group
    (the check of 2026-12-19, which read them whole). The size is the number of the entries."""
    whole = {
        "id": "5",
        "name": "Made-up sector",
        "group-name": "Sectors",
        "order-index": 3,
        "watchlist-entries": LIST["watchlist-entries"],
    }
    assert parse_public_watchlists({"items": [whole]}) == [PublicWatchlist("Made-up sector", 6)]
    # A stated size wins over the entries; one that is no size is not taken.
    assert parse_public_watchlists({**whole, "watchlist-entry-count": 9})[0].count == 9
    for bad in (True, -1, "212", 2.5, None):
        assert parse_public_watchlists({**whole, "watchlist-entry-count": bad})[0].count == 6
    assert parse_public_watchlists({"items": [{"name": "Bare"}]}) == [PublicWatchlist("Bare", None)]
    with pytest.raises(BrokerProtocolError, match="public watchlists"):
        parse_public_watchlists({"items": [{"watchlist-entry-count": 3}]})


# ---------------------------------------------------------------------- the reads, on the fake


@pytest.mark.anyio
async def test_the_search_finds_by_a_part_of_a_symbol_and_by_a_name(
    client: TastytradeRest, fake: FakeTastytrade
) -> None:
    exact = await client.search_symbols("T")
    assert exact[0] == SymbolMatch("T", "AT&T INC (synthetic)", "equity", True, None)
    assert len(exact) > 1  # and the names that hold the letter, after it
    assert [m.symbol for m in await client.search_symbols("AAP")] == ["AAPL"]
    by_name = await client.search_symbols("apple")
    assert [(m.symbol, m.fund) for m in by_name] == [("AAPL", None)]  # a stock: no word of it
    assert await client.search_symbols("aapl") == await client.search_symbols("AAPL")
    spy = await client.search_symbols("SPY")
    assert spy[0] == SymbolMatch("SPY", "SPDR S&P 500 ETF TRUST (synthetic)", "equity", True, True)
    assert await client.search_symbols("ZZZZQQ") == []
    assert {r.status for r in fake.requests} == {200}


@pytest.mark.anyio
async def test_the_search_gives_twenty_matches_at_most(client: TastytradeRest) -> None:
    """As live: `SP` has more names than the answer holds, and SPY and SPX are not among the
    twenty, so the application's own symbols have to come first (decision 1 of the scope)."""
    found = await client.search_symbols("SP")
    assert len(found) == 20 and all(m.symbol.startswith("SP") for m in found)
    assert not {"SPY", "SPX"} & {m.symbol for m in found}
    index = await client.search_symbols("SPX")
    assert index[0] == SymbolMatch("SPX", "S&P 500 INDEX (synthetic)", "index", True)


@pytest.mark.anyio
async def test_a_symbol_with_a_slash_is_one_segment_of_the_path(
    client: TastytradeRest, fake: FakeTastytrade
) -> None:
    futures = await client.search_symbols("/ES")
    assert [m.symbol for m in futures] == ["/ES", "/ESH7", "/ESM7", "/ESZ6"]  # the product first
    assert {m.kind for m in futures} == {"future"}
    for text in ("BRK/B", "BRK.B", " brk.b "):
        found = await client.search_symbols(text)
        assert [(m.symbol, m.kind, m.options) for m in found] == [("BRK/B", "equity", False)]
    assert [r.raw_path for r in fake.requests if "search" in r.raw_path] == [
        "/symbols/search/%2FES",
        "/symbols/search/BRK%2FB",
        "/symbols/search/BRK.B",
        "/symbols/search/brk.b",
    ]


@pytest.mark.anyio
@pytest.mark.parametrize("text", ["", "   ", "AT&T", "A" * 65, "x?y=1", "é", ".", "..", "a\nb"])
async def test_a_text_that_cannot_be_asked_gives_no_match_and_no_request(
    client: TastytradeRest, fake: FakeTastytrade, text: str
) -> None:
    assert await client.search_symbols(text) == []
    assert fake.requests == []


@pytest.mark.anyio
async def test_the_brokers_lists(client: TastytradeRest, fake: FakeTastytrade) -> None:
    lists = await client.watchlists()
    assert [w.name for w in lists] == ["Odd lots", "Core", "Empty", "Long list"]
    core = lists[1]
    assert [e.kind for e in core.entries] == ["equity", "index", "equity", "future", "option"]
    assert [e.symbol for e in core.entries[:4]] == ["SPY", "SPX", "AAPL", "/ESZ6"]
    assert [(e.symbol, e.kind) for e in lists[0].entries] == [
        ("T", "equity"),
        ("BRK/B", "equity"),
        ("BTC/USD", "crypto"),
        ("ZVZZT", "unknown"),
    ]
    assert lists[2].entries == () and len(lists[3].entries) == 120
    assert [r.raw_path for r in fake.requests if r.method == "GET"] == ["/watchlists"]


@pytest.mark.anyio
async def test_the_public_lists_are_asked_for_their_sizes_only(
    client: TastytradeRest, fake: FakeTastytrade
) -> None:
    public = await client.public_watchlists()
    assert public == [
        PublicWatchlist("Synthetic funds", 18),  # no group comes with the sizes
        PublicWatchlist("Synthetic futures", 4),
    ]
    asked = [r for r in fake.requests if r.path == "/public-watchlists"]
    assert [r.query for r in asked] == [(("counts-only", "true"),)]


@pytest.mark.anyio
async def test_the_owner_of_a_list_reaches_no_record_and_no_log(
    client: TastytradeRest, market: SyntheticMarket, caplog: pytest.LogCaptureFixture
) -> None:
    documents = market.watchlists()
    assert all(doc["user-id"] == WATCHLIST_USER_ID for doc in documents)  # the fake states it
    with caplog.at_level(logging.DEBUG):
        lists = await client.watchlists()
        public = await client.public_watchlists()
    assert str(WATCHLIST_USER_ID) not in repr(lists) + repr(public)
    assert caplog.records and str(WATCHLIST_USER_ID) not in caplog.text
    assert "Core" not in caplog.text  # nor a name of a list: none is ever in a path


# ---------------------------------------------------------------------- the failures


@pytest.mark.anyio
@pytest.mark.parametrize("call", ["search", "watchlists", "public"])
async def test_a_refusal_and_a_limit(
    client: TastytradeRest, fake: FakeTastytrade, call: str
) -> None:
    async def read() -> Any:
        if call == "search":
            return await client.search_symbols("SPY")
        return await (client.watchlists() if call == "watchlists" else client.public_watchlists())

    await client.search_symbols("T")  # the token is held from here on
    fake.fail(1, status=403)
    with pytest.raises(AuthError) as refused:
        await read()
    assert refused.value.status == 403
    fake.throttle(1, retry_after=2)
    assert await read()  # one 429, a wait, then the answer
    assert client.status().rate_limited == 1
    fake.throttle(20)
    with pytest.raises(RateLimited):
        await read()
    assert client.status().state == "ready"  # a refused read is no refused grant


@pytest.mark.anyio
@pytest.mark.parametrize(
    "body",
    [{"data": {"items": "none"}}, {"data": "text"}, {"nodata": 1}, {"data": {"items": [3]}}],
)
async def test_a_document_that_is_no_list(
    make_client: MakeClient, fake: FakeTastytrade, body: dict[str, Any]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            return fake.handle(request)
        return httpx.Response(200, json=body)

    client = make_client(transport=httpx.MockTransport(handler))
    with pytest.raises(BrokerProtocolError):
        await client.search_symbols("SPY")
    with pytest.raises(BrokerProtocolError):
        await client.watchlists()
    with pytest.raises(BrokerProtocolError):
        await client.public_watchlists()
