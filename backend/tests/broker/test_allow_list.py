"""The allow-list of broker calls (GEN-01; implementation plan 3.6).

The frozen copy below is the reviewed table. Adding, removing or changing an entry makes
the first test fail on purpose: a new broker call is a decision for review. The account
reads of R5 will change ``test_no_entry_touches_the_account`` deliberately.

The last three entries came with WP-1.8, part 1, each with the owner's word (2026-12-19): the
search of symbols, the person's lists read whole, and the names and sizes of the published lists.
The lists are read only (GEN-01): the tests below hold that no entry, no method of the client
and no call of the interface writes, changes or deletes one.
"""

import pytest

from s3t.broker.fake.rest import FakeTastytrade
from s3t.broker.interface import Broker, ForbiddenCall
from s3t.broker.tastytrade.endpoints import BY_NAME, ENDPOINTS, Endpoint, match
from s3t.broker.tastytrade.rest import TastytradeRest

from .conftest import ACCOUNT

FROZEN = (
    ("token", "POST", "/oauth/token", ()),
    ("quote_token", "GET", "/api-quote-tokens", ()),
    ("equity", "GET", "/instruments/equities/{symbol}", ()),
    ("equity_option", "GET", "/instruments/equity-options/{symbol}", ()),
    ("option_chain", "GET", "/option-chains/{symbol}/nested", ()),
    ("future", "GET", "/instruments/futures/{symbol}", ()),
    ("future_option", "GET", "/instruments/future-options/{symbol}", ()),
    ("futures_option_chain", "GET", "/futures-option-chains/{symbol}/nested", ()),
    ("market_metrics", "GET", "/market-metrics", ("symbols",)),
    ("symbol_search", "GET", "/symbols/search/{symbol}", ()),
    ("watchlists", "GET", "/watchlists", ()),
    ("public_watchlists", "GET", "/public-watchlists", ("counts-only",)),
)

# Fragments of Tastytrade paths that place or change orders, move money or change settings.
STATE_CHANGING = (
    "order",
    "dry-run",
    "margin",
    "transfer",
    "withdraw",
    "deposit",
    "ach-",
    "password",
    "session",
    "customers",
    "/accounts",
)


def test_table_is_the_reviewed_one() -> None:
    table = tuple((e.name, e.method, e.template, tuple(sorted(e.query))) for e in ENDPOINTS)
    assert table == FROZEN


def test_only_the_token_renewal_is_not_a_get() -> None:
    assert [e for e in ENDPOINTS if e.method != "GET"] == [BY_NAME["token"]]


def test_no_entry_touches_the_account() -> None:
    for endpoint in ENDPOINTS:
        path = endpoint.template.lower()
        assert not [f for f in STATE_CHANGING if f in path], endpoint


def test_the_lists_are_read_whole_and_never_by_name() -> None:
    """The word left the fragments above on 2026-12-19 (owner). In its place: the entries that
    name the broker's lists are these two, each a GET of the whole collection. The broker's paths
    that replace and delete a list name one list (``/watchlists/{name}``), and the one that
    creates a list is a POST: neither can match an entry without a parameter."""
    lists = [e for e in ENDPOINTS if "watchlist" in e.template.lower()]
    assert [(e.method, e.template, e.params) for e in lists] == [
        ("GET", "/watchlists", ()),
        ("GET", "/public-watchlists", ()),
    ]


@pytest.mark.parametrize(
    ("method", "path", "query"),
    [
        ("PUT", "/watchlists/Core", ()),
        ("PATCH", "/watchlists/Core", ()),
        ("DELETE", "/watchlists/Core", ()),
        ("GET", "/watchlists/Core", ()),
        ("PUT", "/watchlists", ()),
        ("DELETE", "/watchlists", ()),
        ("GET", "/watchlists", ("counts-only",)),
        ("POST", "/public-watchlists", ()),
        ("GET", "/public-watchlists/1", ()),
        ("GET", "/public-watchlists", ("counts-only", "name")),
        ("GET", "/pairs-watchlists", ()),
        ("GET", "/symbols/search", ()),
        ("GET", "/symbols/search/", ()),
        ("GET", "/symbols/search/SPY/extra", ()),
        ("GET", "/symbols/search/BRK/B", ()),  # a slash that was not encoded is a second segment
        ("POST", "/symbols/search/SPY", ()),
        ("GET", "/symbols/search/SPY", ("limit",)),
        ("POST", f"/accounts/{ACCOUNT}/orders", ()),
        ("POST", f"/accounts/{ACCOUNT}/orders/dry-run", ()),
        ("POST", f"/margin/accounts/{ACCOUNT}/dry-run", ()),
        ("PUT", f"/accounts/{ACCOUNT}/orders/1", ()),
        ("PATCH", f"/accounts/{ACCOUNT}/orders/1", ()),
        ("DELETE", f"/accounts/{ACCOUNT}/orders/1", ()),
        ("GET", f"/accounts/{ACCOUNT}/positions", ()),
        ("POST", "/instruments/equities/SPY", ()),
        ("DELETE", "/oauth/token", ()),
        ("GET", "/oauth/token", ()),
        ("GET", "/instruments/equities/SPY/extra", ()),
        ("GET", "/instruments/equities/", ()),
        ("GET", "/market-metrics", ("symbols", "account")),
        ("POST", "/watchlists", ()),
    ],
)
def test_match_refuses(method: str, path: str, query: tuple[str, ...]) -> None:
    with pytest.raises(ForbiddenCall) as info:
        match(method, path, query)
    assert ACCOUNT not in str(info.value)


def test_a_parameter_stays_one_segment() -> None:
    path = BY_NAME["equity"].path(symbol="../accounts")
    assert path == "/instruments/equities/..%2Faccounts"
    assert match("GET", path) is BY_NAME["equity"]  # a read of an unknown symbol, no more
    assert BY_NAME["equity_option"].path(symbol="SPY   261120C00588500") == (
        "/instruments/equity-options/SPY%20%20%20261120C00588500"
    )


@pytest.mark.parametrize("symbol", ["SPY?x=1", "SPY#", "SP%59", "", "A" * 65, "SPY\n"])
def test_a_parameter_must_look_like_a_symbol(symbol: str) -> None:
    with pytest.raises(ForbiddenCall):
        BY_NAME["equity"].path(symbol=symbol)


def test_parameters_must_be_complete() -> None:
    with pytest.raises(ForbiddenCall):
        BY_NAME["equity"].path()
    with pytest.raises(ForbiddenCall):
        BY_NAME["quote_token"].path(symbol="SPY")


@pytest.mark.anyio
async def test_the_client_refuses_before_the_network(
    client: TastytradeRest, fake: FakeTastytrade
) -> None:
    http = client._http
    with pytest.raises(ForbiddenCall) as info:
        await http.post(f"/accounts/{ACCOUNT}/orders", json={})
    assert ACCOUNT not in str(info.value)
    with pytest.raises(ForbiddenCall):
        await http.get("https://elsewhere.invalid/instruments/equities/SPY")
    with pytest.raises(ForbiddenCall):
        await http.get("/instruments/equities/SPY", headers={"Origin": "http://localhost:5173"})
    order = Endpoint("order", "POST", "/accounts/{symbol}/orders")
    with pytest.raises(ForbiddenCall):
        await client._send(order, order.path(symbol=ACCOUNT), body={})
    # Only the token renewal that _send made first reached the fake.
    assert [r.path for r in fake.requests] == ["/oauth/token"]


def test_the_client_has_only_reads() -> None:
    # Public methods and properties of the class; a new one is a decision for review.
    public = {n for n in dir(TastytradeRest) if not n.startswith("_")}
    assert public == {
        "aclose",
        "equity",
        "equity_option",
        "future",
        "future_option",
        "futures_option_chain",
        "granted_scopes",
        "market_metrics",
        "option_chain",
        "public_watchlists",  # WP-1.8, part 1: names and sizes
        "quote_token",
        "rest_status",
        "search_symbols",  # WP-1.8, part 1
        "searchable",  # WP-1.8R: whether a text would be asked; it makes no request
        "status",  # the neutral state of the interface, beside the client's own (WP-1.3R)
        "watchlists",  # WP-1.8, part 1: read whole, never written
    }


WRITES = (
    "add",
    "append",
    "change",
    "copy",
    "create",
    "delete",
    "edit",
    "insert",
    "make",
    "move",
    "new",
    "post",
    "put",
    "remove",
    "rename",
    "reorder",
    "replace",
    "save",
    "set",
    "store",
    "update",
    "write",
)
"""Words of a call that would write, change or delete something at the broker."""


def test_the_interface_is_the_reviewed_one() -> None:
    """Everything the application asks of a broker; a new call is a decision for review."""
    asked = {n for n in vars(Broker) if not n.startswith("_")}
    assert asked == {
        "aclose",
        "data_time",
        "equity",
        "equity_option",
        "future",
        "future_option",
        "futures_option_chain",
        "market_metrics",
        "option_chain",
        "public_watchlists",
        "search_symbols",
        "searchable",  # WP-1.8R (decided 2026-12-23): no request, a question about a text
        "source",
        "status",
        "stream",
        "watchlists",
    }


def test_no_call_writes_changes_or_deletes() -> None:
    """GEN-01, and decision 2 of the scope of WP-1.8: the broker's lists are copied by reading
    them. Neither the interface nor the client has a call whose name says anything else, and
    the calls of the lists are the two that read."""
    names = {n for n in vars(Broker) if not n.startswith("_")}
    names |= {n for n in dir(TastytradeRest) if not n.startswith("_")}
    words = {word for name in names for word in name.split("_")}
    assert not words & set(WRITES)
    assert {n for n in names if "list" in n} == {"watchlists", "public_watchlists"}
