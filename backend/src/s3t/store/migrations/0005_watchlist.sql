-- The watchlists and the symbols seen (WB-09, STO-01; WP-1.8, part 2). Decided 2026-12-19
-- (owner): a list is the application's own, also one that was copied from the broker; a symbol
-- of a list is the broker's name of the instrument, an opaque key, with the kind the broker
-- stated; and a mark on each row of the broker its data came from, as on a ticket.
--
-- `watchlist` is a list. `position` is its place among the lists of its source, from 0.
-- `revision` rises with every change of the list, its name or its entries, so that two windows
-- cannot overwrite each other unseen. One name per source.
CREATE TABLE watchlist (
    id TEXT NOT NULL PRIMARY KEY CHECK (length(id) = 12),
    source TEXT NOT NULL CHECK (source IN ('live', 'fake', 'replay')),
    name TEXT NOT NULL CHECK (name <> ''),
    position INTEGER NOT NULL CHECK (position >= 0),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    created_at_us INTEGER NOT NULL,
    updated_at_us INTEGER NOT NULL,
    UNIQUE (source, name)
) STRICT;

-- An entry of a list: a symbol is in a list once. `position` is its place in the list, from 0.
-- `kind` is what the symbol is, as far as the broker said when it was added: the application
-- tells by it what it can quote, and never reads the symbol for that. `collect_open_interest`
-- marks an underlying whose open interest a background sweep collects (SUB-06); the sweep comes
-- with R3, and nothing shows the mark yet.
CREATE TABLE watchlist_entry (
    watchlist TEXT NOT NULL REFERENCES watchlist (id) ON DELETE CASCADE,
    symbol TEXT NOT NULL CHECK (symbol <> ''),
    position INTEGER NOT NULL CHECK (position >= 0),
    kind TEXT NOT NULL
        CHECK (kind IN ('equity', 'index', 'future', 'option', 'crypto', 'unknown')),
    collect_open_interest INTEGER NOT NULL DEFAULT 0 CHECK (collect_open_interest IN (0, 1)),
    added_at_us INTEGER NOT NULL,
    PRIMARY KEY (watchlist, symbol)
) STRICT, WITHOUT ROWID;

-- A symbol whose option chain was read: what a search finds before the broker is asked, and
-- what is chosen while the broker cannot be asked. `fund` is 1 for a fund (an ETF), 0 for what
-- is none, NULL where it is not known. `name` is the broker's description, empty without one.
CREATE TABLE symbol_seen (
    source TEXT NOT NULL CHECK (source IN ('live', 'fake', 'replay')),
    symbol TEXT NOT NULL CHECK (symbol <> ''),
    kind TEXT NOT NULL
        CHECK (kind IN ('equity', 'index', 'future', 'option', 'crypto', 'unknown')),
    fund INTEGER CHECK (fund IN (0, 1)),
    name TEXT NOT NULL,
    first_seen_at_us INTEGER NOT NULL,
    last_seen_at_us INTEGER NOT NULL,
    PRIMARY KEY (source, symbol)
) STRICT, WITHOUT ROWID;
