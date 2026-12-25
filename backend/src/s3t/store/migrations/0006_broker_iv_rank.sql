-- The broker's IV rank kept by day (VOL-09; WP-1.8H). Decided 2026-12-25 (owner): the broker's
-- own series of the rank cannot be had, so the rank of each day is kept from now on, for the
-- quoted symbols of the own lists, by a read that the backend makes by itself once a day.
--
-- One row a symbol and a day. `day` is the New York date of the broker's own stamp of the rank
-- (`ranked_at_us`), an ISO date, and never the day of the read: a figure that was read on a
-- later day is still of its own. `rank` is the broker's figure as the application holds it, the
-- broker's field times 100; it can be below 0 and above 100 and is kept as it is. A later stamp
-- of the same day takes the row's place; the same stamp or an earlier one writes nothing.
-- `iv_index` and `iv_at_us` are the broker's IV index and the stamp of its IV figures in the
-- same document: the two stamps can lie sessions apart (seen 2026-12-24). `read_at_us` is when
-- the document was read. `source` is the broker the figure came from, as on a ticket.
CREATE TABLE broker_iv_rank (
    source TEXT NOT NULL CHECK (source IN ('live', 'fake', 'replay')),
    symbol TEXT NOT NULL CHECK (symbol <> ''),
    day TEXT NOT NULL CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    rank REAL NOT NULL,
    ranked_at_us INTEGER NOT NULL,
    iv_index REAL,
    iv_at_us INTEGER,
    read_at_us INTEGER NOT NULL,
    PRIMARY KEY (source, symbol, day)
) STRICT, WITHOUT ROWID;

CREATE INDEX broker_iv_rank_of_day ON broker_iv_rank (source, day);

-- The daily reads that were made: one row a New York day whose read was made, so that a day on
-- which the backend did not read is told from a symbol that the broker states no rank of.
-- `day` is the day whose read it is (the read is owed at a New York time of that day and may be
-- made later, at the next start). `symbols` is how many were asked for, `answered` how many of
-- them came with a rank and its stamp, `kept` how many rows were written. `complete` is 0 while
-- a part of the read failed and is tried again.
CREATE TABLE broker_iv_rank_read (
    source TEXT NOT NULL CHECK (source IN ('live', 'fake', 'replay')),
    day TEXT NOT NULL CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    read_at_us INTEGER NOT NULL,
    symbols INTEGER NOT NULL CHECK (symbols >= 0),
    answered INTEGER NOT NULL CHECK (answered >= 0),
    kept INTEGER NOT NULL CHECK (kept >= 0),
    complete INTEGER NOT NULL CHECK (complete IN (0, 1)),
    PRIMARY KEY (source, day)
) STRICT, WITHOUT ROWID;
