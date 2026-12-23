"""Tastytrade's search of symbols and its watchlists as records of the interface (GEN-09, GEN-01;
WP-1.8, part 1).

The keys of the three documents stay in this file, and so does the broker's word for a kind. What
the answers hold was measured on 2026-12-19 by a stated live check of 10 requests (note B, addendum
of that date); the published schemas (``symbol-search.json``, ``watchlists.json``) were read the
same day. **Where the two differ the live answer holds, and the published shape is read too where
that costs a line:**

- The search answers with ``data.items``; the schema calls ``data`` one match. A text that matches
  nothing gives an empty list with 200, no 404. 20 matches came at most.
- A match has ``symbol``, ``description``, ``instrument-type``, ``options`` (a boolean) and, but
  for an index, ``listed-market``; a stock or an ETF also ``price-increments`` and
  ``trading-hours``, which are not read. The schema names no ``etf``, which a match can have.
- **``etf`` is true or absent, never false** (the owner's run of ``tools/broker_check.py`` on
  2026-12-19: about 100 matches of nine texts). It was true for every fund; absent for stocks, an
  exchange-traded note, indexes and futures. So the mark of the record is true or None here.
- **``options`` is not to be relied on:** it was false for the share class ``BRK/B`` in the same
  run that read its option chain, with 15 expirations.
- ``instrument-type`` was ``Equity``, ``Index`` and ``Future`` in the search, and also
  ``Cryptocurrency`` and ``Unknown`` in the public lists. The schema names no ``Index`` and no
  ``Unknown``, and names ``Equity Option`` and ``Future Option``, which were not seen.
- A list has ``id`` (a text), ``name``, ``order-index``, ``is-automated``, ``watchlist-entries``
  and an identifier of the person (a number). Its entries are an array of ``symbol`` and
  ``instrument-type``, empty for a list without entries; the schema calls them an object without
  saying of what, and has neither the identifiers nor ``is-automated``. The lists came in the
  order of ``order-index``, which a few lists do not prove.
- A public list read whole has the same keys and ``group-name``. **Read with ``counts-only``,
  which is the only way the client asks (decided 2026-12-19: names and sizes), it has three
  keys:** ``id``, ``name`` and ``watchlist-entry-count``, a number. No group, no index, no
  entries; 65 lists in about 5 KB (measured 2026-12-19, the owner's run). So a public list has no
  group here, and the lists stay in the order of the answer. The record of the interface has no
  field for one since 2026-12-19: ``group-name`` is not read.

**The identifier of the person is not read and not named here,** nor is the list's ``id``: no
record, log line or recording can hold what this file never takes out of the document. A list is
known by its name, and the lists are read whole in one answer, so no name is ever in a path.

**An entry without a symbol and a list without a name are left out** (2026-12-23, WP-1.8R). One
of either failed the read of all the person's lists until then (the review of that day; neither
was seen live). Each is left out by itself; :func:`parse_watchlists` counts them and logs the
counts once a read, without a name and without a symbol. A match of the search without a symbol
still fails its answer.

A share class is written with a slash here (``BRK/B``) and a future with one in front (``/ES``).
Both leave this module as they are: the symbol is the broker's name, an opaque key outside (decided
2026-12-19), and what an instrument is says its kind.
"""

import logging
from typing import Any

from s3t.broker.interface import (
    BrokerProtocolError,
    BrokerWatchlist,
    JsonObject,
    PublicWatchlist,
    SymbolKind,
    SymbolMatch,
    WatchlistEntry,
)

_KINDS: dict[str, SymbolKind] = {
    "Equity": "equity",
    "Index": "index",
    "Future": "future",
    "Equity Option": "option",
    "Future Option": "option",
    "Cryptocurrency": "crypto",
}
"""Every other word, ``Unknown`` among them, and no word at all: ``unknown``."""

_NO_INDEX = 1 << 62
"""Where a list states no place of its own: after those that do."""

LOG = logging.getLogger(__name__)


def _kind(doc: JsonObject) -> SymbolKind:
    stated = doc.get("instrument-type")
    return _KINDS.get(stated, "unknown") if isinstance(stated, str) else "unknown"


def _items(data: Any, what: str, mark: str) -> list[JsonObject]:
    """The objects of an answer: ``data.items`` as the broker sends it, or a bare list, or the
    one object that the published schema describes (it has ``mark``)."""
    found: Any = data
    if isinstance(data, dict):
        found = data["items"] if "items" in data else [data] if mark in data else None
    if not isinstance(found, list) or not all(isinstance(item, dict) for item in found):
        raise BrokerProtocolError(f"{what}: the response has no list of items")
    items: list[JsonObject] = found
    return items


def _text(doc: JsonObject, key: str, what: str) -> str:
    value = doc.get(key)
    if not isinstance(value, str) or not value:
        raise BrokerProtocolError(f"{what}: an item without a {key}")
    return value


def _mark(doc: JsonObject, key: str) -> bool | None:
    value = doc.get(key)
    return value if isinstance(value, bool) else None


def parse_matches(data: Any) -> list[SymbolMatch]:
    """The matches of a search, in the order of the answer."""
    found: list[SymbolMatch] = []
    for doc in _items(data, "symbol search", "symbol"):
        name = doc.get("description")
        found.append(
            SymbolMatch(
                _text(doc, "symbol", "symbol search"),
                name if isinstance(name, str) else "",
                _kind(doc),
                _mark(doc, "options"),
                _mark(doc, "etf"),
            )
        )
    return found


def _named(doc: JsonObject, key: str) -> str | None:
    """A text that is there; None for anything else."""
    value = doc.get(key)
    return value if isinstance(value, str) and value else None


def _entries(doc: JsonObject, what: str) -> tuple[tuple[WatchlistEntry, ...], int] | None:
    """The entries of a list, and how many were left out because they state no symbol; None
    where the document has no entries at all."""
    entries = doc.get("watchlist-entries")
    if entries is None:
        return None
    if isinstance(entries, dict):  # the published shape: one entry, or entries under some keys
        entries = [entries] if "symbol" in entries else list(entries.values())
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise BrokerProtocolError(f"{what}: the entries of a list are not a list of objects")
    found = tuple(
        WatchlistEntry(symbol, _kind(e)) for e in entries if (symbol := _named(e, "symbol"))
    )
    return found, len(entries) - len(found)


def _ordered(docs: list[JsonObject]) -> list[JsonObject]:
    """By the broker's own index; the order of the answer where it is equal or missing."""

    def place(doc: JsonObject) -> int:
        index = doc.get("order-index")
        return index if isinstance(index, int) and not isinstance(index, bool) else _NO_INDEX

    return sorted(docs, key=place)


def parse_watchlists(data: Any) -> list[BrokerWatchlist]:
    """The person's lists, whole, but for a list without a name and an entry without a symbol:
    left out, and the counts logged."""
    what = "watchlists"
    found: list[BrokerWatchlist] = []
    entries_out = lists_out = 0
    for doc in _ordered(_items(data, what, "name")):
        name = _named(doc, "name")
        if name is None:
            lists_out += 1
            continue
        entries, left_out = _entries(doc, what) or ((), 0)
        entries_out += left_out
        found.append(BrokerWatchlist(name, entries))
    if entries_out or lists_out:
        LOG.warning(
            "watchlists: %d entries without a symbol and %d lists without a name left out",
            entries_out,
            lists_out,
        )
    return found


def parse_public_watchlists(data: Any) -> list[PublicWatchlist]:
    """The names and sizes of the published lists: the size as the broker states it; where it
    states none, the number of the entries if they came, which are counted and not kept."""
    what = "public watchlists"
    found: list[PublicWatchlist] = []
    for doc in _ordered(_items(data, what, "name")):
        count = doc.get("watchlist-entry-count")
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            # Not the answer that was seen: the size is what the answer itself holds.
            entries = _entries(doc, what)
            count = None if entries is None else len(entries[0]) + entries[1]
        found.append(PublicWatchlist(_text(doc, "name", what), count))
    return found
