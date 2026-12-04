-- The open interest of option contracts, collected once a day and kept (SUB-06; WP-1.5, part 2).
-- Decided 2026-12-04 (owner): a value that was collected serves every view for the rest of its
-- day, and a restart does not collect it again.
--
-- One row per contract: its latest value, with the day it is of. `contract` is the name the
-- stream gives the contract, since the value comes from the stream. `day` is the trading day
-- that the feed's summary stated, an ISO date. `source` is the broker the value came from, as on
-- a ticket, so that the figures of the synthetic market do not lie among the real ones. The rows
-- of an earlier day are deleted when a later one is written.
CREATE TABLE open_interest (
    source TEXT NOT NULL CHECK (source IN ('live', 'fake', 'replay')),
    contract TEXT NOT NULL CHECK (contract <> ''),
    day TEXT NOT NULL CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    value REAL NOT NULL CHECK (value >= 0),
    collected_at_us INTEGER NOT NULL,
    PRIMARY KEY (source, contract)
) STRICT, WITHOUT ROWID;

CREATE INDEX open_interest_of_day ON open_interest (source, day);
