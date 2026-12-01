"""Services over the market state and the pricing core.

- ``units``: raw units of the pricing core to the units of a trader (PRC-04).
- ``surface``: the volatility surface of the underlyings that a view watches (WP-1.1).
- ``surface_task``: the fit as a task of the process pool. A worker imports only this and the
  pricing core.
- ``chain``: the option chain's views, with own IV and Greeks (WP-1.2).
- ``strategy``: the name of a structure of options and shares, by a list of rules (WP-1.3).
- ``ticket``: the ticket's record, its name and its evaluation from given marks (WP-1.3).
- ``tickets``: the tickets as a service: stored, evaluated while shown, shared.
- ``probability``: one probability or risk number of a ticket as a model gives it, and the
  early-assignment flag (WP-1.4).
- ``replica`` and ``replica_task``: the platform mode, on the broker's own figures (WP-1.4,
  part 1). ``implied``: the market-implied model, on the application's own surface (part 2).
  The two read different figures and neither knows the other.
"""
