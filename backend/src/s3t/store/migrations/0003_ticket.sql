-- The tickets (STO-05; WP-1.3). Decided 2026-11-28 (owner): a working ticket and saved copies,
-- and a mark on each of the broker its data came from, so that the tickets of the synthetic
-- market and of a replay do not lie unmarked among the real ones.
--
-- `ticket` is the working ticket: what the windows show and change. `revision` rises with every
-- change, so that two windows cannot overwrite each other unseen. `body` is the record of
-- s3t.analysis.ticket as JSON: its legs, its name, its limit and its basis, with a version.
CREATE TABLE ticket (
    id TEXT NOT NULL PRIMARY KEY CHECK (length(id) = 12),
    source TEXT NOT NULL CHECK (source IN ('live', 'fake', 'replay')),
    underlying TEXT NOT NULL CHECK (underlying <> ''),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    body TEXT NOT NULL CHECK (json_valid(body)),
    created_at_us INTEGER NOT NULL,
    updated_at_us INTEGER NOT NULL
) STRICT;

CREATE INDEX ticket_of_underlying ON ticket (source, underlying, updated_at_us);

-- A saved copy: the body as it was saved, under its name, with the context snapshot of that
-- moment (underlying price, IV figures, the legs' quotes and Greeks, the time). One copy per
-- name, underlying and source: saving under the same name replaces it.
CREATE TABLE saved_ticket (
    id TEXT NOT NULL PRIMARY KEY CHECK (length(id) = 12),
    source TEXT NOT NULL CHECK (source IN ('live', 'fake', 'replay')),
    underlying TEXT NOT NULL CHECK (underlying <> ''),
    name TEXT NOT NULL CHECK (name <> ''),
    body TEXT NOT NULL CHECK (json_valid(body)),
    snapshot TEXT NOT NULL CHECK (json_valid(snapshot)),
    saved_at_us INTEGER NOT NULL,
    UNIQUE (source, underlying, name)
) STRICT;
