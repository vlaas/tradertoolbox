# Self-3-Trader: initial product definition

Status: draft 1, 2026-11-20, updated through 2026-11-22. Working name; the repo is
`tradertoolbox`. The technical requirements built on this document are in
`docs/technical_requirements.md`, and the work packages in `docs/implementation_plan.md`.

## 1. Purpose

A self-hosted, personal-use application that puts the options trader's analysis tools in one
place and lets them work together: build a trade, see its payoff and probabilities, put it on
a chart, stress it, compare it with the volatility picture, and later scan, monitor and
backtest.

The data comes from the user's own broker API (Tastytrade first). There is no hosted service
and no commercial intent. The code is likely to be open-sourced.

**First replacement targets:** OptionStrat (trade building and visualisation) and the part of
TradingView used for underlying charting. Both are available for side-by-side testing.

## 2. User

One experienced, self-directed options trader. Premium selling at 30-45 DTE first, also
7-14 DTE and up to 90 DTE. 0DTE is secondary. Equity and index options first, futures options
later.

The application is single-user. Usefulness to beginners is welcome but drives no requirement.

## 3. Principles

1. **Read-only first.** No order is sent until the read-only product is mature. Order entry
   stays a possible far-future feature, so the ticket model should not rule it out.
2. **Bring your own credentials.** Each installation uses its owner's broker access. The
   repository never contains market data.
3. **Credentials stay on the backend.** The browser and phone never hold broker secrets.
4. **Features are tiered by the data they need** (section 5). A feature states its tier and
   is hidden or degraded when the data is absent.
5. **One pricing core.** One implementation of pricing, IV, Greeks and forwards serves every
   tool, so the chain, the payoff graph and the simulations agree.
6. **Every probability names its model.** Where the platform's number can be replicated
   (POP, P50, CVaR), the replica is offered beside the application's own model, labelled.
7. **Tools link to each other.** A trade ticket is the shared object: any tool can open it,
   and any tool that produces a trade idea produces a ticket.
8. **Tastytrade only for now.** Broker access sits behind one interface. The list of what the
   application requires from a broker API is written down as features mature, and other
   brokers are judged against that list.
   Broker-neutral design is the goal: the interface, the wire and the screens name what the
   application needs, and deviate from that only where the neutral form would cost a
   significant regression (decided 2026-11-28).

## 4. Deployment

| Part | Where | Notes |
|---|---|---|
| Backend | Self-hosted machine, always on: the development machine at first, a dedicated Linux machine with the data stores later; no container for now | Python. Holds broker credentials, the one streaming connection, the local database, numerics, alerts, the LLM tool interface. It takes over the recording job of `streamer`, so one session serves both and subscriptions are budgeted in one place. It has full access to the T3 store and the historical underlying data; derived quick-access copies can be built when needed |
| Frontend | Laptop browser | Svelte and TypeScript, as in the backtester viewer |
| Phone | Later, reduced functions | The same web application in a container or as an installable web page |
| Network | WireGuard VPN between devices and backend, provided by a separate device | The backend still authenticates its one user from the start; hardening is not an early priority |

## 5. Data tiers

| Tier | Data | Available to |
|---|---|---|
| T1 | Live broker data: chains, quotes, Greeks, open interest, market metrics, positions, and underlying candles (daily for 31 years, 1-hour for about 9 months, 15-minute for about 90 days, 5-minute for about 28 trading days, 1-minute for about 6 trading days). Daily candles also carry an implied-volatility value per underlying since November 2016 (section 6.5). Option contracts have no daily history and only two weeks of continuous 15-minute marks | Anyone with a broker key |
| T2 | History the backend records itself from the day it is installed: daily chain and surface snapshots, open interest, IV series, alerts log | Any installation, growing with time |
| T3 | An external historical store: the Polygon-based 1-minute options store of `bt_dataset`, the `volcalc` lake, and the backtester. A compact IV-history set is derived from it for quick access (section 6.5) | Installations that have such a store |

## 6. Scope by release

Order is a proposal. Each release is usable on its own.

| Release | Content | Tier |
|---|---|---|
| R0 Foundation | Backend skeleton, broker connection, streaming fan-out to the browser, instrument model that fits equity, index and futures options, pricing core, backend login | T1 |
| R1 Trade workbench | Option chain in the Tastytrade style with expected move; ticket builder; payoff graph and table in the OptionStrat style; what-if on price, date and volatility; POP, P50, CVaR (section 6.4, stage a); saved tickets; watchlists; earnings and ex-dividend dates in the chain and ticket; probability of touch; early-assignment flag; a context snapshot stored with each saved ticket; buying power as a Reg-T estimate | T1 |
| R1b Path numbers and stress | Probability of reaching 25, 50 or 75% of maximum profit before a management date, probability of hitting the loss limit first, and the outcome mix at that date; stress grid of fixed price and volatility shocks; smile-dynamics selector for what-if (section 6.4, stage a) | T1 |
| R2 Chart | Underlying chart (section 6.1); the ticket drawn on the chart (strikes, breakevens, expected range, payoff profile) | T1 |
| R3 Volatility | **IV against realised volatility first** (section 6.5), with volatility cones; skew and term structure; IV rank and percentile; expected range and its estimated change over time; bid/ask width analysis; open interest by strike, also on the chart; earnings implied move against past earnings moves; expected-move scorecard per symbol | T1, T2, T3 |
| R4 LLM tools | The backend's functions exposed as read-only tools over MCP; Claude first; tools at task level (position review, roll candidates) rather than raw chain dumps; a daily management digest as an MCP resource | T1 |
| R5 Positions and risk | Read-only positions; delta and gamma risk over time; CVaR per position and portfolio; assignment risk; campaigns (the legs, rolls and assignments of one trade grouped from the transactions, with net credit, total result and days in trade); roll comparator (candidates side by side with credit, breakevens, days added, change in delta, buying power and probabilities); status of each position against the management rules (DTE limit, profit target, loss limit); earnings and ex-dividend dates against open positions; concentration and buying-power view; scenario grid for the whole portfolio | T1, T2 |
| R5b Review | Performance by strategy, tag, DTE, delta and IV rank at entry and by exit reason; decision log per ticket version; fill price against the mid at fill time | T1, T2 |
| R6 Scanners and alerts | Scanners with pre-filter on market metrics and rotating chain sweeps, including IV against realised volatility as a criterion (section 6.5); alerts and notifications, including the management rules of R5; custom markers on watchlists | T1, T2 |
| R7 History | Correlation; simulation of positions and management tactics on history; hand-off of a ticket to the backtester | T3 |
| R7b Probabilities, stage b | Historical-model POP; path numbers from joint resampling of price and implied volatility; CVaR and VaR over 1 day, 5 days and to the management date; replay of historical episodes; validation of every probability against the T3 store (section 6.4) | T1 to T3 |
| Recorder | The backend takes over the `streamer` recording job, as a backend module. Low priority (decided 2026-11-20): until then the old streamer keeps running in parallel on its own session, and the backend uses one session and stays inside the subscription limits. The streamer is retired once the module's output is shown equal | T2 |
| Later | Portfolio optimisation, futures options, phone, order entry, other brokers; estimated GEX (speculative and unreliable, section 9) | |

Decided 2026-11-22 after research A and D (`docs/research/reports/`): R1b, R5b and R7b and
the items from the reports were added; GEX moved to "Later"; IV against realised volatility
has priority over campaigns and the roll comparator, which lean towards backtester territory.

### 6.1 Chart requirements (R2)

These replace the part of TradingView in daily use.

- Candlestick chart, mainly at 1-day and 15-minute resolution. Offered: 1, 5, 15 and 30
  minutes, 1 and 4 hours, 1 day. Weekly and monthly come later (the broker has both since
  1993). Intraday history beyond the broker's depth comes from the local store.
- Intraday charts show the 24-hour feed (decided 2026-11-22: trading hours are being
  extended). The hours outside the regular session get a light background tint, early and
  late hours lightly and the overnight session a little more.
- Where the broker's bars of a resolution do not start at the regular open, the backend
  builds that resolution from finer bars (decided 2026-11-22). Today that applies to 1-hour
  and 4-hour bars, built from 30-minute bars.
- The time axis shows exchange time by default and can be switched to UTC or local time.
  Daily charts always show the trading date. Offsets are taken per instant from the time-zone
  database, because regions change their clocks on different dates.
- Drawings are stored as UTC instants. A drawing made on the 1-day chart is anchored at the
  market open, so it lands on the opening bar of an intraday chart.
- SMA lines of 15, 50, 100 and 200 bars; volume; RSI; ATR on demand.
- Ruler: measure a move between two points in price, percent and time.
- Horizontal lines for price levels, including the short strikes of open positions.
- Vertical lines for moments in time.
- Trendlines.
- **Automatic range marking from a template** (not available in TradingView): the opening
  range or any other defined range of the current day drawn as horizontal lines, and the
  template's critical moments of the day drawn as vertical lines.
- Drawings are saved per symbol.

### 6.2 Trade workbench reference (R1)

OptionStrat's builder and payoff views are the reference. Its optimiser and flow pages are
not in use and are not targets.

### 6.3 Screen layout (decided 2026-11-21 and 2026-11-22 from the mock-ups)

All screens:

- Panels sit close together: small gaps between them and small margins at the window edges.
- Instructions and explanations sit behind a small information icon in the header of their
  panel, the same way everywhere: option chain, probabilities, payoff, chart layers, range
  template. A legend that is needed to read a picture stays visible: the payoff panel keeps
  one legend line above the graph, and shows a different one in table mode (profit, loss,
  the price nearest the current one, the IV shift). Changed 2026-12-11 for the workbench: the
  icon stands in the first row of a panel without a title, and the legend of the payoff's lines
  is in its pointer window and behind its icon (below).
- The window itself does not scroll at laptop size. The top bars and the status bar stay in
  place, and each area that can overflow scrolls on its own. On a narrow window the areas
  stack and the page scrolls as a whole.
- The status bar shows the broker connection, and for REST: the state of the access token,
  including when the next call renews it and a renewal that is under way or refused, and the
  request rate (the configured limit beside the requests of the last minute, and a hold after
  a 429). It may be terse and technical. An information icon explains the numbers where
  needed. Decided 2026-11-22 (BRK-09).
- The status bar is compact and easy to grasp: short texts, abbreviated where they can be, in
  the order backend connection, stream, subscriptions, REST, then the mark below. Each part
  shows its whole sentence when pointed at, and a small information icon explains the figures.
  Decided 2026-11-27 (owner, WP-0.8 review).
- When the connection to the backend is lost, the top bar of every screen says so, and a row of
  values that are no longer live is greyed as a whole and says "stale" until the connection
  returns. Decided 2026-11-27 (UI-05; owner, WP-0.8 review).
- A time is shown by default in the exchange time of its instrument. The user can choose local
  time, UTC or a time zone by its name instead, and every time says its zone. Care is needed
  where data of different zones are put side by side; the owner's example is VIX and SPXW.
  Decided 2026-11-27 (UI-12; owner, WP-0.8 review).
- When the backend does not run on the live broker, a permanent mark sits in the status bar
  and in the header of every screen: "SYNTHETIC DATA" on the fake broker, "REPLAY" with the
  recording's date on the replay broker. Decided 2026-11-22 (GEN-11). Changed 2026-12-11 (owner,
  at the look of WP-1.7S S1 and S2): in the status bar alone, which every screen window has; in
  the top line it said the same twice.

Workbench:

- Option chain on the left; ticket and probabilities on the top right; payoff below them.
- The chain fills the height of the window and scrolls inside its panel. Its header, the row
  of the open expiration and the column titles stay visible while the strikes scroll, and it
  opens with the at-the-money line in view. The right side (ticket, probabilities, payoff)
  scrolls separately when it does not fit; the payoff graph takes the height that is left.
  Changed 2026-12-11: a narrow right side shows the ticket or the payoff by tabs (below).
  Changed 2026-12-13 (owner): no tabs; the person collapses the panels of the right side (below).
- A divider between the chain and the right side is dragged to widen the chain. The default
  columns are delta, bid and ask per side, with strike and IV in the middle. Widening reveals
  open interest, volume, theta and gamma, in that order.
- All listed strikes are shown; there is no "every n-th strike" filter, because strike
  spacing is not uniform across roots.
- The at-the-money position is a thin yellow or orange line between two strike rows and
  takes no row of its own. The expected range is a light background tint on the strike and
  IV cells only; the quantity marks stay outside it.
- In the chain, the instructions and the legend share one information icon in the header, so
  the chain has the full height. Changed 2026-12-11: the chain has no header; the icon stands
  over the first column of its titles row (below).
- The symbol box is wide enough for long symbols. Changed 2026-12-11: it stands in the top line
  (below).
- Asked by the owner on 2026-12-04, after the first look at the built chain, and not built yet
  (requirements, section 3, "WP-1.5, part 1", "The owner's look"): the dates of the expirations
  are written in numbers, `2026-12-31`; the divider snaps at the width the chain opens with; the
  bar above the chain keeps room for the IV rank, near the last price. Changed 2026-12-11: that
  bar goes into the top line, and the room for the IV rank with it (below).
- Several expirations can be open at once, and a ticket can mix expirations.
- The quantity mark of a bought or sold contract (+1, −2) opens a small pop-up that raises
  or lowers the number of contracts, in the chain and in the ticket.
- A ticket row shows the signed quantity (the colour gives the side, with no separate
  buy/sell word), expiration, strike, type, delta, theta, bid, mid and ask. The ticket also
  shows its total extrinsic value.
- A ticket can have more than two breakevens. The breakevens box then takes width from the
  boxes beside it, shows two values to a row without breaking a line, and may use a smaller
  type size. Changed 2026-12-11: the breakevens leave the ticket for the payoff's second row
  of controls (below).
- The ticket has one editable name. It is filled automatically from the strategy, the symbol
  and the expiration until the user types a name; a control returns it to the automatic
  name (since 2026-12-07 that is emptying the name: see below). Save stores the ticket under
  that name and Load recalls a saved ticket.
- The limit price is an editable field with minus and plus buttons. Untouched, it follows the
  market mid. An entered value stays, is marked by an outline, and becomes the entry price of
  the payoff; a "MKT" control lets it follow the market again.
- Stock can be a leg of a ticket. Held positions, stock or options, can be brought into the
  ticket through a control and are marked as held. A held leg shows its purchase price by
  default, with a small switch to the current price; the switch also sets whether its profit
  and loss counts from the purchase price or from now. The ticket's net and limit prices
  cover the new legs only. Changed 2026-12-11: stock is added by "+S" in the ticket's first row,
  and the switch of cost and now is in the pop-up of "+H" (below).
- Probabilities are one column with a switch between the models, not two columns. Changed
  2026-12-11: the model's main numbers stand in the ticket's second row of figures; the column
  keeps the switch, the levels and early assignment (below).
- The payoff panel can be maximised. It then hides the chain and carries the ticket and
  probability figures itself.
- The line at expiry is drawn thinner than the line of the selected date.
- Moving the pointer over the payoff graph shows a dotted vertical line with the price, the
  probability of the underlying being below or above it at expiry and on the selected date,
  and the profit and loss there.
- A range control limits how far the price axis reaches, which also limits the P/L axis.
  Where the expiry line leaves the graph still rising or falling, a mark says so ("loss
  unlimited", or the value it reaches at a price of zero).
- Decided 2026-12-07 (owner, at the looks of WP-1.6; technical requirements, section 3,
  "WP-1.6"):
  - The ticket's buttons are Load, Save and Clear. Clear empties the working ticket and keeps it.
    **Changed 2026-12-20 (owner, the brainstorm of WP-1.8, part 3b; below): Clear starts a new empty
    ticket, and the old one stays among the symbol's working tickets.**
    Save keeps its word; a green line around it says the ticket is unchanged since it was saved.
  - A held leg is marked by the dashed line of its quantity, explained behind the information
    icon; no word "held" stands in the row.
  - There is no Auto button: an emptied name is the generated one. Its place says the days to the
    first expiration, "DTE: 41".
  - A side or a profit is shown by a tinted mark or a coloured edge, never as coloured text: the
    semantic colours do not keep 4.5:1 as text on the light theme. This holds for every screen.
  - A leg stepped to zero stays in its place, grey and in italics, so that a short leg can become
    long and back without being lost; a leg can be left out of the calculation for a while,
    keeping its quantity and side. Until a package of its own (WP-1.6Z) such a leg stays only
    while its quantity control is open.
- Decided 2026-12-09 (owner, with the plan of WP-1.6Z; technical requirements, section 3,
  "WP-1.6Z"), and built:
  - A leg at zero and a leg left out stay in the ticket. A leg counts when its quantity is not 0
    and it is not left out; a leg that does not count is in no figure of the ticket: the name, the
    prices, the payoff, the buying power and the probabilities are those of the other legs.
  - Both are grey and in italics, in the ticket's row and in the chain's mark. The quantity ("0",
    "+2") tells them apart. The chain does not tint the bid or ask of such a leg, and a closed
    expiration counts only the legs that count.
  - The quantity control, in the ticket and in the chain, has a button that leaves a leg out and
    takes it back in. A step changes the quantity and never that state; a click on a bid or an ask
    in the chain is such a step.
  - A leg goes for good by the control's remove, at any quantity, and by Clear. Zero keeps it,
    also after a click in the chain. (Since 2026-12-20 Clear leaves the old ticket with its legs in the
    list of the symbol's working tickets; below.)
  - The row of such a leg shows what the row of any leg shows, and its quotes stay asked, so it is
    back at once.
  - A ticket in which no leg counts is an empty ticket with its rows. It can be saved.
  - Such legs are among the most legs of a ticket (16). Save keeps them, and Load brings them
    back.
  - Stock is stepped by 1 and by 100, and its quantity can be typed; below zero it is short. A
    held leg can turn short too.
  - A held leg's purchase price can be changed from its row.
  - The name starts from the generated one when typed, so that a prefix or a suffix is added.
  - Words to the user stand in the panel's header, with a close; a click shows the whole.
    Changed 2026-12-11: in the footer line under the legs (below).
  - Legs that do not fit their place are said: how many lie above and below it.
  - A leg's mid says cr or db; the convention of prices is explained behind the information icon.
- Decided 2026-12-17 (owner, with the plan of WP-1.7R, part 3b; technical requirements, section 3,
  "WP-1.7R, part 3b"), and built; looked at by the owner on 2026-12-18:
  - Save asks before it replaces a saved ticket of the same name with other legs: replace it, or give
    this one a name. The generated name keeps its form, without strikes.
  - Where no new leg counts there is no order: the limit shows a dash and its controls are off.
  - A price and dollars are rounded by their size, the half up, for a credit as for a debit and a
    loss as for a profit; the ticket, the leg's row and a step of the limit agree on it.
  - A working ticket deleted elsewhere gives its place to the symbol's next one, or to none, and the
    line under the legs says so.
  - The quantity control of stock takes the focus when it opens; Esc sets nothing; what is no whole
    number is refused in words.
  - A weak model's mark ("!") and an estimated input's ("e") stand beside the number's name,
    raised; a number without a value shows a dash, and why behind its title. The caption under
    the switch says only the time of the smile or of the broker's IV.
  - Wanted, each in a session of its own: beta-weighted delta, gamma, theta, vega and risk,
    switched with the raw figure by a click on its box; how the expected P/L is shown; a way to
    combine the two models; the use of screen space.
- Decided 2026-12-10 (owner, with the plan of WP-1.7; technical requirements, section 3, "WP-1.7,
  part A"), and built for the graph:
  - The graph is drawn on an own canvas, its texts above it; no chart library (after a trial of
    ECharts).
  - Three lines: at expiry (thin, without the IV shift, the profit and loss tinted under it), the
    selected date with the IV shift (thick), and now (dashed, without the shift). Told apart by
    width and dash, named in the legend line above the graph. Changed 2026-12-11: named in the
    pointer window and behind the information icon (below).
  - The pointer's values stand in a strip of two lines under the legend, not in a box beside the
    pointer; the graph is reached by the keys as a slider. Changed 2026-12-11: they stand in a
    window beside the graph (below).
  - The date steps through the grid's dates from now to the first expiry; the IV shift runs from
    −30 to +30 points, and can be set per expiration; the range is auto until moved, then ±1 to
    90 % in steps; Reset takes all three back.
  - The edge marks: "Profit unlimited" or "Loss unlimited" on the right; on the left the value at a
    price of zero where the line goes on below the range; a bounded line cut by the range "rises
    on" or "falls on", without a number.
  - Seen at the first look (the owner, 2026-12-10): vertical space is the main challenge of the
    screen, likely a change of every screen; a session of its own, a brainstorm first.
- Decided 2026-12-11 (owner, the session on vertical space; implementation plan, section 8,
  "From the session on vertical space"). The stages of WP-1.7S build it, before part B of
  WP-1.7. **Built 2026-12-11 (S1 and S2):** the top line, the chain and the payoff without their
  headers, the payoff's rows. **Built 2026-12-11 (S3):** the ticket's rows and figures, the
  probabilities panel. **Built 2026-12-12 (S4 and S5):** the pointer window, the tabs; the tabs
  were replaced by panels the person collapses on 2026-12-13 (below). At 1440 by 900 the plot was
  204 px high, 268 after S1 and S2, 374 after S3 and 432 with all of it (each measured; 430
  estimated). At 1024 by 600, with the ticket and the probabilities collapsed, the plot is 236 px
  and nothing scrolls (measured; 142 below the ticket before, 375 on the Payoff tab of
  2026-12-12; 340 estimated for the tab).
  - **The top line** (built, S1). The screens are in a menu that names the current one
    ("☰ Workbench"); each screen opens there or in a new window. A screen's own controls stand in
    the top line: on the workbench the symbol box, the last price with its source and the kind
    (later the IV rank), then the chain's state when it is not live. The time choice is "ET ▾";
    the account's name and Log out are one menu. The loss of the connection keeps a place of its
    own; the mark of GEN-11 stays (changed at the look: in the status bar alone, below). The
    workbench's symbol bar goes. A watchlist opened from the symbol box is WP-1.8's.
  - **Decided by the owner on 2026-12-11, with the plan of S1 and S2** (the line measured at 1024
    wide: with every piece, 56 px were left for the states):
    - The application's name heads the menu of the screens and the window's title, not the line.
      The word "Symbol" is the box's placeholder and its name for a screen reader. At 1024 with
      the mark of GEN-11 that leaves about 200 px for the chain's state and the loss of the
      connection.
    - "In a new window" is a window of its own at the size of the one it comes from, not a tab.
    - While the connection is lost, the top line's own mark says so, and the chain's state does
      not say it again.
    - The details of part A of WP-1.7 that were built and not decided stay as built: the method
      of the expected move in its title, legs on one strike sharing one mark, 45 s for the first
      values of a date in the browser tests.
  - **Decided by the owner at the look of S1 and S2 (2026-12-11), and built:**
    - The name stays at the top left: one button, "☰ Self-3-Trader" and the screen shown, opens
      the menu of the screens (in place of the name at the head of the menu, decided with the
      plan the same day). The mark of GEN-11 stands in the status bar alone (above, "All
      screens"). With both, the line has about 230 px for the states at 1024 wide (measured).
    - Below laptop size the line wraps only where its room ends: the time and the account first,
      then the screen's controls. At 800 wide it is one row.
    - The place of the IV rank shows a placeholder, "IVR —". The chain's icon has room before
      "Expiration": the list's first column is 26 px (20 before).
    - The payoff's second row: beside a control its value alone ("±8 %", "−6/+9 %" where auto is
      asymmetric, "0 pts", "+2 pts"); a control at its default (the range auto, no shift) and its
      value are muted, moved they take the accent and the weight, and the words ("auto, …",
      "unchanged") are the control's value for a screen reader and its title. Where the panel is
      narrow the shift is named "IV" and the sliders of the row are shorter, so that the range
      and the shift keep one row (at 1024 by 600). The button of the shifts per expiration is
      accented while an expiration has a shift of its own, and a double click or Delete in its
      pop-up takes that expiration back to the shift for all.
    - Kept as built: a double click on the shift leaves the shifts per expiration; several
      breakevens may take a row of their own. Safari works (the owner's look).
    - At the second look the same day: the date's slider takes all the room of its row. Wished,
      for a session of its own: a finer step of the date than a day (now the time to the first
      expiry over 60 steps of the grid).
  - **The workbench's panels have no title** (built for the chain and the payoff, S1 and S2): the
    chain, the ticket, the probabilities and the payoff say by their content what they are. The
    titles stay for a screen reader. The Status screen keeps its titles: its panels look alike. The information icon stands in a panel's
    first row: the chain's over the first column of its titles row, the ticket's after Clear,
    the probabilities' beside the switch of the models, the payoff's at the right of the date's
    row. What a header said moves too: the chain's state to the top line, the probabilities' to
    their caption, the payoff's to a badge in the plot's top left corner, the ticket's to the line
    under its legs.
  - **The ticket's rows** (built, S3). The first: the name, "+H" (a held position), "+S" (100
    shares; none for an index), the days to expiry, Load, Save and Clear as small outline icons,
    the mark of notes and the icon. The second: natural, mid and the limit, as before. The switch of cost and now is
    in the pop-up of "+H". The legs' rows are 24 px high, four in view. The line under the legs
    holds, on the left, the word to the user with its close and the ticket's state, and on the
    right the units ("1 unit · ×100"), the count of the legs and those out of view. "+H" may
    change: held positions get a session of their own.
  - **The ticket's figures, two rows** (built, S3). Money, as boxes: maximum profit, maximum loss, buying power
    (BPR), extrinsic value (Ext), P/L now; "∞" for unlimited; the signs kept. A compact row, a
    label and its value on one line: POP, CVaR and the model's third number (the expected P/L,
    "E[P/L]", under the market-implied model; P50 under the replica), each marked with its model
    and with its own state of being live; then Δ, Γ, Θ and Vega. POP leads, in bold. A click on a
    box is kept for the beta-weighted figures (wished 2026-12-07). The breakevens leave the ticket.
  - **The probabilities panel** (built, S3) keeps the switch of the models, the caption, the levels
    and early assignment, at the ticket's height.
  - **Decided by the owner on 2026-12-11, with the plan of S3** (each as proposed):
    - Each number of a model in the ticket's compact row carries a small lowered tag of its model:
      POP₍MI₎, CVaR₍MI₎ and E[P/L]₍MI₎ under the market-implied model, POP₍PR₎, CVaR₍PR₎ and
      P50₍PR₎ under the replica. Its title and its name for a screen reader give the model's whole
      name. Changed at the owner's look of 2026-12-12: the tag stands on the label's line in a
      smaller type ("POP MI"), not lowered: lowered, it did not fit its box.
    - The compact row is two lines where the ticket is narrower than 720 px (the model's numbers,
      then the Greeks), one line where it is wider. The width decides, never the figures, so its
      height stays and nothing is cut. At 1024 its text needs 544 px of about 440 (measured).
      Replaced at the look the same day (below).
    - On an index the form of "+H" offers options only, by the rule of "+S": the chain's head says
      the kind, and the backend refuses a stock leg on an index.
  - **Decided by the owner at the look of S3 (2026-12-11), and built:** the compact row is boxes
    as the money row's, lower: a small label over its value, one row of seven at every width (in
    place of a line of labels and values in two lines below 720 px). "Otherwise the decisions made
    are good." As built with it: the boxes' widths follow the lengths their figures reach (CVaR
    and Vega widest, Γ narrowest); a value longer than its box holds takes a smaller type, down to
    8 px, and is never cut at the three sizes (a ticket of 300 SPX condors at 1024 wide comes to
    8.7 px, measured); the money row's values are fitted the same way, where they were cut before;
    each box's title has its value. The money boxes are 38 px high, the compact ones 29.
  - **As built with S3, not decided:** POP and CVaR stand in the same places under both models,
    so that a switch of the model changes only the third number; the expected P/L keeps its own
    accent (decided 2026-12-01); the switch of cost and now stands under the form of "+H", below a
    rule; "+S" waits for the chain's head, so it comes a moment after the page; the units read
    "1 unit · ×100", the legs out of view "▲ 1 / ▼ 2 more", each with its sentence in its title;
    the word to the user takes the place of the ticket's state while it stands; under the
    replica, which has no levels, the probabilities panel holds the switch and the caption alone;
    stacked (below 720 px of the right side) the probabilities are 200 px high (320 before).
  - **The payoff's rows** (built, S2). The first: the date, as wide as there is room, its value of
    a fixed width; Reset and the icon (and Graph | Table and maximise, built with WP-1.7 part B). The second: the
    range on the left; the breakevens and the expected move in the middle ("BE 5,870 / 6,130 · EM
    ±226.82"; the type shrinks, and beyond what fits "+2" with the whole list in its title); the
    IV shift on the right, with a small button for the shift per expiration. The range and the
    shift go back to their default on a double click and on Delete. The hint on pointing goes
    behind the icon. As built: the breakevens are written with two decimals, as on the graph; a
    narrow panel puts them in a row of their own under the controls, which wrap whole (at 1024 by
    600 the range, the shift and the breakevens take a row each). The breakevens stood in the
    ticket too until S3; the legend line and the readout went with S4.
  - **The pointer window** (built, S4) takes the place of the legend line and the strip of two lines: a small
    window beside the graph (left of it over the chain's edge; above it where the areas stack;
    inside the plot, away from the pointer, when the panel is maximised). It shows the price and
    its move, each line with its stroke, its name and its P/L, the probabilities below and above
    at expiry and on the date, and the model. A click on the graph pins it; a second click, Esc,
    its close or a click elsewhere takes it away; the keys keep it. The legend of the lines is
    there and behind the icon.
  - **A narrow right side** (built, S5; 1024 by 600, or the chain widened) has two tabs, "Ticket"
    (the ticket with the probabilities under it) and "Payoff" (the payoff filling the side), always
    there. A click in the chain edits the ticket under either. **Replaced on 2026-12-13** (the
    owner, at the look of S5: the tabs "nice but not too convenient"; below).
  - **The person collapses panels** (decided 2026-12-13, owner, each answer as recommended; built
    the same day, in place of the tabs). The ticket, the probabilities and the payoff each have a
    control at the end of their first row that collapses the panel and opens it again; the choice
    is kept in the browser, and nothing is collapsed unless chosen.
    - A collapsed ticket keeps its first row and its figures, so POP still leads (PRB-01): 117 px
      of 293 (measured). The second row and the legs hide; the line under the legs stays while it
      holds a word to the user, so a refused click in the chain is said in the ticket.
    - The probabilities collapse only where they stand under the ticket (the right side narrower
      than 720 px), to their switch of the models: 40 px of 200. Beside the ticket collapsing frees
      no height, so there is no control there, and a choice kept from a narrow side does nothing.
    - A collapsed payoff keeps its date's row (40 px); the second row, the graph and the pointer
      window hide.
    - What is not collapsed takes the rest: the payoff, else the stacked probabilities, which then
      fill the side and scroll inside.
    - Measured at 1024 by 600: nothing collapsed, the side scrolls 242 px to the payoff, whose plot
      is 142; the ticket and the probabilities collapsed, the plot is 236 and nothing scrolls; the
      payoff collapsed, the ticket and the probabilities fit, the probabilities 178 px. At 1440 by
      900 the ticket collapsed gives a plot of 608 (432), and the probabilities beside it take its
      117 px and scroll inside.
  - **Decided by the owner on 2026-12-12, with the plan of S4 and S5** (the plan approved, each
    proposal as proposed):
    - Replaced on 2026-12-13 with the tabs, as the next point and the fourth and fifth: the tabs
      come where the chain stands beside the right side and the side is narrower than
      720 px or lower than 600 px. 600 is measured: the ticket 293 px, a gap of 6, the payoff 92
      besides its plot, and a plot of at least 200 beside the ticket (209 at 600). Where the areas
      stack the page scrolls as a whole: no tabs there. At 800 by 560 the areas stack and the
      right side is 788 px wide, so there are none; the plot there is 288 px.
    - Under the Payoff tab a refused click in the chain is said in the payoff's badge, read out
      at once; its close is the ticket's, which keeps the word in its line until closed.
    - Enter on the plot pins and unpins the pointer window, as a click does. Pinned, the mouse
      does not move the pointer; the keys do.
    - Ticket is the first tab until another is chosen; the choice is kept in the browser.
    - Under the Ticket tab, where the probabilities stand under the ticket, they take the rest of
      the side's height and scroll inside: the side itself does not scroll (at 1024 by 600 they
      are 194 px). Where they stand beside it (a short side of 720 px or more) they keep its
      height.
    - Where the areas stack the payoff keeps its 380 px, so its plot is taller there.
  - **As built with S4 and S5, not decided** (the tabs' points went with the tabs on 2026-12-13): the window is 300 by 170 px, on the panel's colour
    (on the pop-ups' colour the muted text of a not-live row fell below 4.5:1 in the dark theme);
    it always has the same rows (the line of the selected date also at now; the probability on
    the date a dash with its reason at now, at the expiry and under the replica); it stands at the
    top of the plot on the left, above the graph where the areas stack and the page is scrolled to
    the payoff's end, inside the plot away from the pointer where there is no room above (seen
    at 800 by 420); it is not a live region: the slider's value text, the
    readout's two lines as before, is what a screen reader hears; a click on the payoff's own
    controls is a click elsewhere and unpins it, while Tab to them keeps it; the payoff keeps
    asking while it is collapsed, so it is current when opened (**replaced 2026-12-16:** collapsed it
    asks nothing; below). As built with the collapse, not
    decided: the control is a chevron, "▾" open and "▸" collapsed, named "Collapse the ticket"
    and "Expand the ticket" for a screen reader, with what stays in its title; the payoff no longer
    needs its least height of 300 px (its controls and the graph's 160 hold it); where the areas
    stack the collapse shortens the page.
- Decided by the owner on 2026-12-13, with the plan of WP-1.7 part B (the plan approved, each
  proposal as proposed; technical requirements, section 3, "WP-1.7, part B"). The decisions of
  2026-12-11 hold where the plan of WP-1.7 said "in the header": the panel has none. **Built the same
  day.**
  - **The Table view** lists the profit and loss of the whole ticket in dollars by price and date:
    the line of the selected date (with the IV shift) at prices of the graph, high to low, about 25
    rows in the panel and 50 maximised; now, five dates between, the expiry, and the selected date
    as a column of its own where it is none of them; Move % beside the price. Five tints of profit
    and loss by size; the row nearest the price has an edge, not a colour of its text. It keeps a
    legend line of its own (UI-11), with the panel's state first. The area scrolls around the
    table, its head and its price column staying in view.
  - **Graph | Table and maximise** are icon buttons in the date's row, their words as their names.
    Where the panel is narrower than 560 px (1024 by 600), Reset is "↺" and the date's value drops
    the year and the zone, so the row keeps one line. The view is kept in the browser; maximised is
    in the address (`payoff=max`).
  - **Maximised,** the payoff fills the workbench's area, with the ticket's two rows of figures and
    the switch of the models above it; the chain and the ticket are hidden and come back as they
    were (the chain's scroll kept). The pointer window stands inside the plot, away from the
    pointer. Esc returns, once the pointer, the pinned window and any pop-up have had it. A word of
    the ticket to the user is said in the payoff's badge. The payoff is open whatever the person
    collapsed, and the collapses hold again after.
- As built with WP-1.7 part B, not decided: the rows step by a round number that is a multiple of the
  grid's step (1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5 or 8 times a power of ten), the least that keeps
  them within 25 (50): 19 to 25 rows, prices on multiples of that step (the plan's multiples gave
  15 rows for a range of 700 points); the switch of the models at the strip's right, level with the
  money row; the table's rows 20 px, its heads two lines (the day and the time; "Now", "Expiry");
  muted, the table loses its tints; the maximise button's title names Esc; the hidden chain keeps
  its subscriptions and streams while maximised. Seen at the session's look: at 1024 by 600
  maximised the pointer window covers the far strike's mark at the plot's top (since the owner's
  look below it stands on the left, and covers what is there).
- Decided by the owner at the look of WP-1.7 part B (2026-12-13), and built the same day ("everything
  else seems to be very good"):
  - **The table's rows:** "the current selection algorithm may be very good"; to be tested on a
    cheap underlying (a price of 15 to 50). Tested by unit tests on grids of 15, 25 and 50 and an
    eighth: rows of 0.15, 0.25, 0.75 and 0.125, 19 to 25 of them; a price is written with the
    decimals it needs, three for an eighth (it was rounded to two). A browser test needs a cheap
    symbol of the fake broker, which is the backend's (asked).
  - **The table's columns follow its width:** as many dates, evenly spaced from now to the expiry, as
    the width holds (a narrower chain or the maximised panel gives more resolution), up to every
    date of the grid; one place is kept for the selected date, so the table never scrolls sideways
    when a date is chosen. Measured: 11 dates beside the ticket at 1440 by 900, 21 maximised, 4 at
    1024 by 600 with the ticket and the probabilities collapsed.
  - **The price and the move stand close together,** each only as wide as its figures; the dates
    share the rest.
  - **No column moves as the date changes** (asked at the same look, before the commit: added among
    the dates in their order, the selected date shifted the columns after it). The columns keep
    their count and places: the selected date is one of them, or takes the place of the nearer of
    the two dates between which it lies (never now or the expiry), with its accent edges, in the
    order of the dates. A place of its own, first after the move, was built and tried first; the
    owner asked for the dates' order instead. The table is laid out by its heads' widths, so a
    figure that grows moves no column either.
  - **Maximised, the pointer window stays on the left** of the plot, wherever the pointer is: moving
    from side to side with the pointer was not good to use. Pinned, it has a button that moves it to
    the other side; the choice is kept in the browser.
  - **The range and the IV shift take more room where there is room,** their sliders growing up to
    360 px and shrinking to 96 where the panel is narrow. Wished, for a session of its own: a finer
    step of each (the range's ladder, the shift's point), which a longer slider makes usable.
- Decided by the owner on 2026-12-16, with the plan of WP-1.7R part 3a (the plan approved, each
  proposal as proposed; technical requirements, section 3, "WP-1.7R, part 3a"), and built the same
  day:
  - **A collapsed payoff asks nothing,** and asks at once when it is opened; until the answer comes
    its last lines are muted.
  - **The chain behind the maximised payoff keeps its view,** so that it comes back as it was.
  - **"floor"** is the word where a volatility shift is held at the least IV of 1 %: at the control,
    in the pointer window, the table's legend and the pop-up per expiration. **"estimated"** is the
    word, in the payoff's badge, where a leg is valued by the model for want of a usable mid.
  - **Each strike has a row of its own in the table,** marked as on the graph, and the arrow keys of
    the graph stop on it.
  - As built, not decided: the labels of the P/L axis in millions from a million on; the badge says
    what the payoff waits for ("no IV for the 5800 put of 2026-12-31"); Esc takes a pinned window
    away wherever the focus is; the table's legend begins with the shift.
  - **Decided at the look (2026-12-17, "All behaves right"): long and short strikes are told
    apart,** on the graph's marks and the table's rows. Blue and purple stay the colours of calls
    and puts; a long leg's is lighter, a short one's darker, so that the two are not read as long
    and short.
- Decided 2026-12-19 (owner, the session on the scope of WP-1.8; technical requirements, section 3,
  "The scope of WP-1.8"; implementation plan, section 8, "From the session on the scope of WP-1.8").
  The windows are built (2026-12-20, part 3; the next entry). The search and the chosen list in the
  box's pop-up are built (2026-12-22, part 4; its entry below), and the screen "Watchlists"
  (2026-12-23, part 5; its entry below):
  - **The symbol box finds a symbol.** It opens one pop-up. Without a typed text it shows the chosen
    watchlist; with one, the matches: the application's own lists and the symbols seen at once, the
    broker's matches under them. A symbol typed whole and entered opens as today.
  - **A watchlist's row** shows the symbol, the last price, its change in percent against the
    previous close, bid, ask, the broker's IV rank and the next earnings date. A value that is not
    live is muted, and a symbol without data says why.
  - **A list is opened and chosen in the box's pop-up; it is created and edited on a screen of its
    own, "Watchlists",** which can stand in a window of its own. A click on a symbol there moves the
    windows that follow.
  - **The lists are the application's.** A list kept at the broker can be copied into an own one by
    a click. Nothing is ever written to the broker's lists.
  - **A future, an option or a crypto symbol stays in a list** as a muted row, "not shown yet". It
    is not quoted in R1.
  - **The windows follow one symbol.** A symbol chosen in one window, typed, found or clicked in a
    list, is shown by every window that follows. A small link button at the symbol box lets a window
    stand on its own; its address keeps that. Such a window moves no other, neither by its symbol
    nor by an edit of its ticket.
  - **A window that is opened or loaded again shows the symbol of its address** and moves no other;
    it follows from the next choice on. Without a symbol in its address it shows the shared one.
  - **An address can name a ticket** (`ticket=ID`): it opens that ticket with its symbol, once. The
    window then follows as any other, and the id leaves the address.
  - **A ticket edited elsewhere** shows its change in every window that shows it, as today. **A
    ticket deleted elsewhere** gives its place to the symbol's next one with a word, as decided on
    2026-12-17. **When another ticket takes the place of the one shown,** an open quantity control
    closes, and a click that still waited is not made, and that is said. This changes a detail of
    2026-12-17: such a click landed on the next ticket.
  - **A hidden window that follows changes at once** and asks the broker for nothing until it is
    shown.
  - **The place of the IV rank in the top line is filled in WP-1.8** with the broker's figure, "IVR
    31", named as the broker's in its title with the time of its figures. It can be above 100. The
    application's own rank comes with R3.
- Decided 2026-12-20 (owner, with the plan of WP-1.8, part 3; technical requirements, section 3,
  "WP-1.8, part 3"). Built that day, the windows of the list above: one symbol followed, the link, the
  address, the ticket of an address, the hidden window, the edit that is not made:
  - **The link button** stands right of the symbol box, which gave it its room: the top line is as wide
    as before. Linked it is a chain; unlinked a broken chain, tinted and edged. Linked again, a window
    shows the shared symbol at once.
  - **A wrong symbol, and a broker that cannot be asked, are said in a small pop-up under the box.**
    Nothing moves for it, the text stays to be mended, and Esc or leaving the box gives the window's
    symbol back.
  - **An unlinked window** shows a ticket of its own symbol that is selected elsewhere, opens the ticket
    of its address without selecting it, checks a typed symbol as a linked one does, and finds its
    workbench again after another screen.
  - **What was not made is said in the ticket's line,** in one sentence for each case. The question of
    Save closes with the quantity control when another ticket takes the place.
  - **A symbol gets one ticket,** also from two windows of which one is unlinked: the page looks at the
    list once more before it makes the first.
  - **To come: a link by the ticket** (owner, at the look the same day), so that an unlinked window can work
    on another ticket of the same symbol. A part of its own, which begins with a brainstorm. Decided in
    that brainstorm the same day (below).
- Decided 2026-12-20 (owner, the brainstorm of WP-1.8, part 3b; technical requirements, section 3,
  "WP-1.8, part 3b, the brainstorm"). Nothing of it is built yet:
  - **One link, by both.** A linked window follows the shared symbol and its ticket. An unlinked window
    keeps its own symbol and its own ticket, and its address says which ticket; nothing selected
    elsewhere moves it. The link button stays as it is; its title says "symbol and ticket".
  - **An unlinked window keeps the ticket it showed** until the person takes another, so two windows of
    one symbol can work on two tickets.
  - **A linked window that comes to a symbol shows the ticket selected last for it,** not the symbol's
    newest, which could be the unlinked window's.
  - **Clear starts a new empty ticket.** The old one keeps its legs and stays in the list, so a Clear can
    be undone. In a linked window every linked window shows the new ticket; an unlinked window that
    showed the old one keeps it.
  - **New and Copy stand at the head of the Load menu,** and under them the symbol's working tickets,
    above its saved ones: each with its name, its legs in short and when it was changed, the one shown
    marked. A click shows one; a bin deletes it after a second click. Nothing is added to the ticket's
    first row or to the top line.
  - **Working tickets are kept until the person deletes them.** An unlinked window whose ticket is
    deleted elsewhere shows none and says so; its next click makes a ticket of its own.
- Decided 2026-12-21 and 22 (owner, with the plan of WP-1.8, part 4, and at its look; technical
  requirements, section 3, "WP-1.8, part 4"). Built 2026-12-22, the box's pop-up of the entry of
  2026-12-19:
  - **The broker is asked when the typing pauses** (400 ms). The own matches come at every key under
    "Yours", the broker's under "Broker". A match shows its symbol, its name and its kind; one that is
    not opened (a future, an option) is muted and is no choice.
  - **A watchlist's button stands left of the box,** an icon of a list with an eye. It, a click in the
    empty box or ArrowDown there shows the chosen list. The box gave it its room.
  - **The list is chosen at the pop-up's head, "Watchlist:",** and kept in the browser for every window.
    Without a list the pop-up says so and shows the symbols opened last.
  - **A row:** Symbol, Last, Chg %, Bid, Ask, IVR, Earnings. The earnings date is whole with the days
    to it, "2026-11-29 (9d)".
  - **The rank in the top line is the broker's,** "IVR 31", its title naming it so with its time.
  - Asked at the look and left for later sessions, not decided: the top line with Last, Chg %, Bid, Ask
    and IVR (Last and IVR larger, labels beside; the others smaller, labels above); a watchlist screen
    with columns to add, sort and filter by.
- Decided 2026-12-23 (owner, with the plan of WP-1.8, part 5, and at its look; technical requirements,
  section 3, "WP-1.8, part 5"). Built that day, the screen "Watchlists" of the entry of 2026-12-19:
  - **The own lists on the left, the chosen one on the right,** at an address that names the list, so that it
    can stand in a window of its own. The screen follows nothing and cannot be unlinked.
  - **A click on a row shows the symbol in the windows that follow,** and the row carries the mark of the
    link. **A double click also opens the workbench of the symbol in this window** (asked at the look).
  - **A list is made by its name, renamed in its name's field, and deleted by a second click.** An entry is
    added from a match of the search, and removed by one click. A future, an option or crypto can be added.
  - **Rows and lists are put into another order** by a drag of their six dots, or by Alt with ↑ or ↓.
  - **What was not made is said,** and is not made again by itself: the list was changed in another window at
    the same moment, was deleted there, or a name is taken.
  - **A list of the broker's is copied by a click.** Where the name is taken it asks: another name, or the
    entries replaced. Of a list of more than 100 entries it says how many were copied.
  - Asked at the look and left for later sessions, not decided: the columns Volume, Beta, Dividend yield,
    Correlation to SPY, Liquidity (as stars), Name, Sector and Part of index (S&P 500, Russell 2000,
    Nasdaq-100); a choice of the columns shown and of their order; sorting and filtering by a column.
- Decided 2026-12-23 and 24 (owner, before and with the plan of WP-1.8R, session 2, and at its look; technical
  requirements, section 3, "WP-1.8R, session 2"). Built:
  - **A link leads from the box's pop-up to the screen "Watchlists":** "Edit lists" at the right end of the
    pop-up's head, to the list that it shows; "Make or copy one" where there is none. It goes there in this
    window, and the browser's way back is the workbench, an unlinked one as it was. Tab in the box goes to the
    choice of the list and on to the link.
  - **An edit that was not made after its screen was left is said on the screen shown then,** in a pop-up under
    the menu of the screens, with a link to the list.
  - **A half-typed name of a list is dropped by the browser's way back.** Enter or leaving the field makes it.
  - **The link beside a row moves by a click on its place too,** as by a click on the row.
  - **The row under the pointer has a faint grey tint, the marked one the accent's.**
- Decided 2026-12-26 and 27 (owner, before and with the plan of WP-1.8Q, and at its look; technical requirements,
  section 3, "WP-1.8Q"). Built, the quote asked for on 2026-12-22:
  - **The workbench's top line shows the quote of its symbol:** Last, Chg %, Bid, Ask and the broker's IVR, all alike
    in two lines, the label over the figure, both to the right, at even distances. Changed at the look: Last and IVR were
    larger with their labels beside them, as asked on 2026-12-22, and the distances were uneven.
  - **One row at laptop size; below 1024 px of width the quote has a row of its own.** The application's name stays. The
    kind of the symbol and the source of the price moved into the title of Last.
  - **Last is the last trade,** as in a watchlist. Its title names the price that the chain computes with.
  - **An index has a dash for Bid and Ask,** and its title says that it has none.
  - **What is not live is muted** as in a watchlist's row, and the title of Last says why.

Chart:

- The chart is its own screen and window, not a panel of the workbench.
- Volume is drawn in the price pane, not in a pane of its own.
- The payoff profile at the right edge is a layer that can be switched on and off like an
  indicator. It is scaled to the prices in view, so the price scale is its range control and
  unlimited profit or loss needs no extra control or mark.
- The ticket layers are switched from the legend line above the chart: each legend entry is
  the switch of its layer. There is no separate layers panel.
- The chart takes the height of the window; the side panel scrolls on its own.

### 6.4 Probability and risk numbers (decided 2026-11-22 after research D)

Source: `docs/research/reports/Probability and Risk Methods for a Self-Hosted Short-Premium
Options Analyzer.md`. The report's own finding is that the platform numbers are honest
risk-neutral figures, and that the larger gain comes from adding a real-world estimate beside
them than from a more elaborate risk-neutral model.

| Stage | Number | Model, as named on screen | Data |
|---|---|---|---|
| a | POP, platform replica | Lognormal with the expiry IV and a flat drift | T1 |
| a | POP, market-implied | Risk-neutral distribution of the fitted smile (closed form from SVI) | T1 |
| a | CVaR 5% and expected P/L at expiry, own | Integral over the same distribution. No simulation is needed for numbers at one date, so they carry no sampling noise (own addition; the report simulates them) | T1 |
| a | P50 and CVaR, platform replica | Lognormal paths at the broker's IV index, 100,000 by default (the platform runs about 1,000) | T1 |
| a | Probability of touch, per short strike and breakeven | Constant volatility at the strike's own IV, risk-neutral, closed form | T1 |
| a | Reaching 25, 50 or 75% of maximum profit before the management date; loss limit first; outcome mix with the mean result of each outcome | Constant-volatility simulation, 20,000 paths, labelled as such | T1 |
| a | Stress worst loss | Fixed price grid (±15% for stocks, +6/−8% for broad indexes) with volatility shifts tied to the price move. A margin-style stress, not a probability | T1 |
| a | Early-assignment flag: high, watch or low, with the dollars at stake | Extrinsic value against the dividend (calls) or against the interest on the strike (in-the-money puts) | T1 |
| b | POP, historical model | GARCH-filtered resampling of daily returns | T1 (31 years of daily candles) |
| b | Path numbers with moving volatility | Joint resampling of price and at-the-money IV, the smile moved by a skew-stickiness ratio | T1 for a first version (the broker's daily IV since 2016, section 6.5); T3 for the precise one |
| b | CVaR and VaR for positions and the portfolio | Filtered historical scenarios with full repricing and a market factor | T1 to T3 |
| b | Skew-stickiness ratio estimated per underlying | Regression on recorded IV | T2, T3 |
| c | Stochastic-volatility and jump models; probability of rolling for a credit | Only if validation on T3 shows a gain | T3 |

Rules taken from the report:

- **Not shown:** a percentage probability of early assignment; risk-neutral expected value
  presented as an edge; a Kelly fraction for undefined-risk positions; a theta-to-tail-loss
  score; probabilities from Ross recovery.
- **Stage b numbers appear only after validation** against the T3 store: reliability curve,
  Brier score and PIT test, with entries split by volatility regime. The report estimates that
  a few years of data can separate models that differ by 5 percentage points of POP or more,
  and not by 1 or 2.
- **Path count** is a setting. The platform itself runs about 1,000 paths, as the `tt`
  captures show, so its own values scatter. The replica defaults to 100,000, the value they
  scatter around (decided 2026-11-29, owner, WP-1.4; until then this line said 1,000). Own
  simulations default to 20,000, because 1,000 paths leave only 50 in the 5% tail. Two separate tests apply once the code exists: repeated runs with different seeds
  show how much a number moves at a given path count (no history needed), and the comparison
  with history shows whether the model is right. More paths cannot repair a wrong model.

Decided 2026-11-22:

- The model switch shows the market-implied model first and the platform replica second.
- POP leads on the ticket, because it can always be computed. A better number may replace
  it once it exists and is validated.
- Management defaults, used by the path numbers, the rule status of R5 and the alerts:

| | Undefined risk | Defined risk (credit spreads, iron condors) |
|---|---|---|
| Entry | About 45 DTE (the nearest listed expiration) | About 45 DTE |
| Profit target | 50% of maximum profit | 50% of maximum profit |
| Management date | About 21 DTE: close, or roll if it can be done for a credit | About 7 DTE: exit. Earlier when the assignment flag turns high. European-style options: no forced exit |
| Loss limit | None by default | None by default |

  With no loss limit set, "loss limit first" is not shown, and the outcome mix has two
  outcomes: target reached before the management date, or not.

Decided 2026-12-01 (owner, WP-1.4, part 2; the reasons and the figures are in the technical
requirements, section 3, "WP-1.4, part 2"):

- **The expected P/L of the own model is shown, and never as an edge.** Under the
  market-implied distribution a ticket entered at the smile's own value expects about nothing,
  so the number is the entry price against the smile's value of the payoff. It gets its own
  colour accent, apart from the probabilities, and its explanation under the information
  button. This is how the "not shown" rule above holds for it.
- **The platform model also answers the probability below a price at an expiration:** the
  distribution that its POP is summed from, by the replica's own rule. It is named so, and not
  as a figure of the platform. On SPY it lies up to 15 points from the market-implied one: the
  flat model has no skew.
- **A probability read from a weak smile is marked unreliable, not hidden:** a smile further
  than 2.5 % of its at-the-money IV from its quotes, the fallback smile, a failed butterfly
  check. A CVaR whose tail reaches beyond the fitted strikes, where the loss still changes, is
  marked too: the fit sees about 95 % of the probability.
- **An expiration in use gets its wings,** whatever its distance, so that it has a smile of its
  own: one that holds a leg of a shown ticket, or lies around a date that is shown. An
  expiration that nothing uses has no wings and no smile (decided 2026-12-02; built 2026-12-04,
  WP-1.4D). Until then every expiration had them (`[surface] max_dte = 1100`, a setting that
  is gone). A number waits for the quotes of its smile and says so; it is never read from a
  smile without wings.

Not verified: the report's compute times, the size of the gap between risk-neutral and
real-world POP, and the default skew-stickiness ratio (1.5 for indexes) are its author's
estimates. They are measured on own data before they are relied on.

### 6.5 IV against realised volatility: what data it needs (measured 2026-11-22)

Realised volatility needs only daily underlying candles, which the broker gives for 31 years
for any symbol. Implied volatility has three sources of rising precision:

| Source | What it gives | Limits |
|---|---|---|
| `/market-metrics` (T1) | Current IV index, 30-day IV, HV 30/60/90, IV minus HV, IV rank and percentile, for many symbols in one call | Current values only. Enough for a scanner filter on today's IV minus HV |
| `impVolatility` on daily candles (T1) | A daily IV series per underlying since 2016-11-14 (or since listing), for every symbol tried: SPY, SPX, AAPL, IWM, GDX, SLV, SOFI | Undocumented definition. A hole in 2023 for stocks and ETFs (SPY 2022-12-30 to 2023-08-11; SPX has none). Noisy on less liquid names |
| Own surfaces from option history (T3, the `volcalc` lake) | IV matched to the exact DTE and delta, term structure, skew, and realised volatility over the option's exact remaining life | Per root: option trades, underlying minutes and quotes for validation have to be downloaded and processed. The lake holds SPY, IWM, SLV, GDX and SOFI; more roots are being added |

Comparison of the broker's daily value with the lake's 30-day at-the-money IV (last snapshot
of the day), 770 to 1,367 common days per root:

| Root | Broker minus lake, median (vol points) | Correlation of levels | Days with IV above 20-day RV: broker / lake | Same answer |
|---|---|---|---|---|
| SPY | +3.0 | 0.98 | 86% / 68% | 82% |
| IWM | +2.4 | 0.98 | 78% / 61% | 83% |
| GDX | +2.1 | 0.96 | 61% / 51% | 88% |
| SLV | +2.6 | 0.88 | 62% / 53% | 77% |
| SOFI | +5.3 | 0.62 | 62% / 52% | 83% |

Consequences:

- The display and the scanner criterion can start on broker data alone, for any symbol, with
  ten years of history.
- The broker's value sits 2 to 5 points above an at-the-money IV, probably because it is an
  index over all strikes and so includes the skew (not verified). A raw "IV above RV" test
  therefore depends on which IV is used. The criterion is expressed against the symbol's own
  history of the same series (percentile or z-score of IV minus RV), never across series.
- The conditions worth scanning for (which DTE, which delta, around which events) come from
  the `volcalc` study, not from this series.
- The broker's backtester API cannot supply IV history. Its responses hold only strategy P/L,
  the underlying price and, for a simulated trade, the price and delta of the given legs.
- **IV-history set (T3):** one compact Parquet file per root, derived from the lake's
  surfaces: per day and per intraday snapshot, at-the-money IV at fixed maturities (7, 14,
  30, 45, 60, 90 days), model-free IV, skew measures and realised-volatility windows. It
  serves the displays here, stage b of section 6.4 and the studies of section 11.2.

Still to check: whether the current IV index of `/market-metrics` is the same series as the
candle value; the time of day at which the daily candle value is taken (on 2026-11-20 it
matched the after-hours value, 3.5 points below the last regular-hours hour).

### Features that need evaluation before they get a release

- Probability of rolling for a credit: research D found no published method and calls the
  number easy to misread, because a roll credit adds time and risk without changing expected
  value. It is stage c. The roll comparator of R5 shows the facts of each candidate instead.
- Buying-power effect of a ticket from the broker. The API has
  `POST /margin/accounts/{account}/dry-run`, which creates no order. The docs do not say
  whether the `read` scope is enough. Decided 2026-11-22: not tried in the current phase,
  because most of the account is held at another broker for now and the numbers would not be
  representative. The ticket uses a Reg-T estimate from the margin model of `backtester`.
  The dry-run test stays on the to-do list.
- Bridge to the broker's backtester API (`backtester.vast.tastyworks.com`; documented, scope
  and coverage not stated). Of little use to an installation with T3, but it would give T1
  installations a historical check.
- Strategy optimiser (rank structures for a target price and date, as OptionStrat does).
- Option price charts: the broker gives candles for single contracts; history depth per
  contract has to be measured.

## 7. LLM integration

Jobs, in the user's order: find opportunities from data and natural-language input; evaluate,
comment on and criticise trades and positions; research tasks; natural-language queries
against scanners and what-ifs.

Design rules:

- The LLM calls the application's tools and never computes prices or probabilities itself.
- Tools are read-only.
- First client is Claude through MCP, so no chat UI has to be built at the start. An in-app
  chat and a self-hosted model can follow on the same tool layer.
- A hosted model may see positions and transactions, but only when the user switches the
  account tools on (decided 2026-11-21). With them off, nothing else is limited.

## 8. Not in scope

- A hosted or multi-user service.
- Order entry (until the read-only product is mature).
- A full TradingView replacement: scripting language, community indicators, non-broker data.
- Market-wide options flow and unusual-activity feeds (not reachable within the broker's
  streaming limits).
- Teaching content.
- Shipping or sharing market data.

## 9. Known constraints

Measured facts are in `docs/research/B_broker_api_capability.md`.

- **A backend is required.** The REST API answered 403 to a request carrying a browser
  origin; the same request without it succeeded.
- **The current OAuth grant is read-only** (scope `read`), which enforces principle 1.
- **Streaming limits (Tastytrade):** 5 concurrent sessions, 25,000 subscriptions per session,
  100 candle subscriptions. The SPX chain has 31,158 contracts and SPY 12,326, so chain views
  subscribe by expiration and strike window and scanners sweep in rotation. The recorder
  takes about 7,800 subscriptions.
- **No historical option data from the broker.** A contract has no daily candles, sparse
  trade candles, and two weeks of 15-minute marks. T2 and T3 exist for that reason.
- **15-minute underlying history is about 90 days** from the broker; longer history comes
  from the local underlying store.
- **Positions carry no marks or Greeks**; both come from the stream.
- **GEX is an estimate** from open interest with an assumed dealer side. Open interest updates
  once a day. Research A cites studies on exchange trade records in which market-maker gamma
  was usually positive and its measured effect on volatility small, and one in which the
  "gamma flip" level was ambiguous. Open interest by strike is a fact; signed GEX is shown
  only as a labelled convention.
- **Platform probabilities are convention-bound.** Per `tt/FINDINGS.md`: POP uses the expiry
  IV, the P50 and CVaR simulation uses the IV index, about 1,000 paths (the help centre says
  10,000; 83 captured histograms say 1,000); neither is shown for index options or 0DTE.
- **The Tastytrade account is not the whole account for now.** Most positions are held at
  another broker, so account figures from Tastytrade (positions, margin, buying power)
  are partial. R5 accepts the partial view (decided 2026-11-22).
- **Index options:** no underlying quote (trades only), European exercise, cash settlement,
  forward from put-call parity.
- **Licensing:** market data is for personal, non-professional use; a personal OAuth grant
  covers the owner's account only. The full API terms must be read before publication.
- **Charting library:** Lightweight Charts has no built-in drawing tools, indicators or
  timezone support. The libraries that have all three are closed to this project by licence
  (`docs/research/C_charting.md`). Drawing tools come from the community plugin
  `lightweight-charts-drawing`, confirmed by the prototype of 2026-11-22. Consequences found
  there: future whitespace in a series of its own; a session switch, because the broker's
  intraday feed runs around the clock; a filter for bad prints; drawings stored as UTC
  instants. The time model (zones, daylight saving, sessions, resolutions) was tried there as
  well: section 11 of the charting note.

## 10. Reuse from existing projects

Detail is in `docs/research/E_code_audit.md`.

| Source | What |
|---|---|
| `tt` | REST and DXLink client (the base for the broker module), fake broker for offline tests, payoff and breakeven functions, the POP, P50 and CVaR rules (prose only; no code implements them yet), capture set for validation |
| `volcalc` | Price, IV, Greeks, forward from parity, rates, dividends, clocks, SVI and SSVI surface with density and ITM probability, model-free IV |
| `backtester` | Expected move, margin model with a tastytrade preset, early-assignment rule; viewer tooling, design tokens and chart primitives; strategy simulation for R7 |
| `streamer` | Candle download and day finalisation; the recording job's output contract |
| `bt_dataset` | T3 store and its schema |

The pricing code is extracted into a package in this repo, not pulled in as submodules: the
projects pin conflicting dependencies and use different conventions (year length, rates,
dividends, Greek units).

Built new: the path simulator with POP, P50 and CVaR; the price-by-date P/L surface;
multi-expiry structures; American pricing; the live transport to the browser; the option-chain
grid; chart indicators and drawing tools; login.

## 11. Open decisions

1. Open-source licence.
2. Final name.

Decided on 2026-11-20: chart requirements (6.1); OptionStrat optimiser and flow are not
targets (6.2); the backend replaces `streamer` (section 4); the backend has the T3 store
(section 4); pricing conventions (11.1); the pricing core runs in the backend only, and the
browser receives a P/L grid for what-if; the backend starts as one process, with the broker
stream behind an internal feed interface so that a gateway can be split off later; live data
reaches the browser over one WebSocket with Protocol Buffers messages (QUIC was evaluated and
left for later); several windows can be open at once and follow each other; application state is kept in SQLite and recorded
series in Parquet files; the frontend is a plain Svelte 5 single-page application without
SvelteKit.

Decided on 2026-11-21: the backend machine and the VPN (section 4); a hosted model may see
account data when the user switches it on (section 7); the screen layout (6.3).

Decided on 2026-11-22: the scope additions from research A, with GEX moved to "Later" and IV
against realised volatility given priority (section 6); the probability stages, the order of
the model switch, POP as the leading number, the path count as a setting and the management
defaults (6.4); the what-if default (11.1); Reg-T buying power, with the margin dry-run test
deferred. R5 shows the Tastytrade positions only and accepts that this is a partial view
while most of the account is at another broker. Chart: the 24-hour feed with session tint, the
time-zone choice, daily anchors at the open, the resolution list and the bar-building rule
(6.1).

Decided on 2026-11-24: the settlement instant of an option (11.1).

Decided on 2026-11-27: the dividend schedule from the broker's last dividend, parity forwards for
every underlying, linear total variance between expiries, index Greeks against the index level
(11.1).

Decided on 2026-11-28: the expected move of the option chain is Tastytrade's straddle blend, 0.6
times the straddle at the money and 0.3 and 0.1 times the first and second strangles, centred on
the expiration's forward (requirements, section 3, "The chain package"); the rest of the chain
service's proposals with it.

Decided on 2026-12-02: subscriptions are a resource to be spent with care. A pair is subscribed
when something shown or computed now needs it and is released when the need is over; a function
that asks many pairs starts on the user's intent and has a time limit. The reasons are that the
broker may lower its limits and that another broker may allow far fewer. With it: where the quotes
of an expiration are not subscribed, its row may show an expected move from the broker's IV of the
expiration, named as that rule and not as the straddle blend (requirements, section 3, "The
subscription demand by need"). Built 2026-12-04 in the backend and in the app's connection (WP-1.4D:
the needs of a ticket and of a chain view, the hold of 15 s, the rest of 1 s, a hidden page after
10 s); the page that states its rows in view is the chain of the workbench (WP-1.5 part 1,
2026-12-04). With it a number
of a ticket is the same whatever else is open, which is tested. The details that were settled while
building were decided by the owner on 2026-12-04, as built (requirements, section 3, "WP-1.4D,
part 2"). Asked by the owner on 2026-12-04, after the first look at the chain, and not built: a
setting by which the page also asks for rows just beyond the view, where the broker has
subscriptions to spare (on by default for Tastytrade, one more view on each side to start with;
requirements, section 3, "WP-1.5, part 1", "The owner's look").

Decided on 2026-12-04: when subscriptions are short, the order of importance is open positions
and alerts, the visible views, the recorder, background work. The recorder came first until then.
Background work is delayed first, then the recorder is reduced, and a day on which that happened
is marked in its metadata: what the recorder misses can be bought from a data vendor, as long as
the gap is known (requirements, section 3, "The order of the priority classes"). Decided with
it: background work waits 15 minutes at most by default, and whether the views come before the
positions and alerts is a setting. The order is built; the mark, the bound and the setting come
with the recorder, the first background function and the first positions.

Decided on 2026-12-04: open interest does not change during the day, so it is caught once a day
and the kept value serves the whole day. It is collected when an expiration is opened for the first
time that day in a view that shows it, and by itself, as background work, for the underlyings that
are marked for it in a watchlist (requirements, section 3, "Open interest once a day", and SUB-06).
Not built yet: a view asks it for its rows while the column is shown.

Decided on 2026-11-28 (WP-1.3): a ticket is a working ticket in the backend, which every window
follows, with saved copies beside it: Save writes a copy under its name with the context of that
moment, Load puts a copy back, and an edit never changes a copy. Every stored ticket carries the
mark of the source of its data (live, synthetic, replay), and the state file stays one for all
sources (requirements, section 3, "The ticket package"). Decided the same day, after the package
was built: the other proposals of the package, among them these, which add to 6.3:

- The switch between purchase price and current price is one for all held legs of a ticket.
- Mid, natural and limit price are of one unit, as a broker quotes them: two iron condors show
  the price of one, with the number of units beside it. Dollar figures are of the whole ticket.
- An entered limit keeps its side, credit or debit, when the mid crosses zero.
- The strategy in the generated name comes from rules that can be extended. Sizes matter: an
  unequal vertical is a call or put ratio spread, or a ratio backspread when more is bought than
  sold. Shares cover options 100 a contract: 150 shares with one short call are a covered call,
  50 shares with one are not.
- The symbol and the ticket that the windows follow are a topic of their own, `selection`.
- A P/L grid is bounded at 120,000 values, a setting.

The mock-up's logic still has the earlier rules for the unit of the price, the side of the limit
and the names.

### 11.1 Pricing conventions (decided 2026-11-20)

`volcalc`'s methods are the default.

| Topic | Default |
|---|---|
| Year length | 365 days (525,600 minutes) |
| Time to expiry | Calendar time to the contract's settlement instant (changed 2026-11-24, below the table). A trading-time clock can be added later as an option |
| Rates | Continuous curve built from SOFR and Treasury yields (keyless FRED download); a flat configured rate as fallback |
| Dividends | Discrete cash dividends for stocks and ETFs: the broker's last ex-date and amount, repeated by a configured payment frequency, four a year by default. The forward of an expiration comes from put-call parity wherever it has three good strike pairs, for stocks and ETFs as for indexes; the schedule serves where parity cannot (changed 2026-11-27, below the table) |
| Exercise style | European formula on the out-of-the-money side plus an assignment-risk rule. An American pricer comes later, so in-the-money put values of stocks and ETFs are slightly understated until then |
| Greeks | Own values everywhere; the broker's are a cross-check and the fallback when the own inversion fails. Raw units inside, trader units on screen (theta per calendar day, vega per vol point, dollars per position). Delta and gamma of an index option are against the index level, with the implied yield held fixed (added 2026-11-27) |
| What-if | Each contract keeps its own IV (confirmed 2026-11-22). One volatility slider shifts all contracts; with several expirations it can be opened into one slider per expiration. Other smile and term-structure behaviour is offered only after the studies of section 11.2 |
| Surface | SVI per expiry as the main surface; free-gamma SSVI as the fallback for thin expiries. Between expiries, total variance is linear in time at fixed forward moneyness; before the first one, its IV is kept (changed 2026-11-27, below the table). Not built: the wing freeze with quality gates and the smoothing in time of `bt_dataset` |
| Rounding on the screen | A price and dollars: the size rounded to the digits shown, the half up, the sign put on after it, for credits and debits, profits and losses alike (decided 2026-12-17, WP-1.7R part 3b) |
| Platform mode | A separate, labelled set used only for the Tastytrade POP, P50 and CVaR replicas: flat 2.93% drift, calendar days over 365, expiry at 16:00 ET, expiry IV for POP, IV index for the simulation |

**Changed 2026-11-24 (owner, WP-0.5 review): the settlement instant.** Until then the row "Time to
expiry" took it from the broker's `expires-at`. That is not the instant for stock and ETF options.
For every one of them in the `tt` captures (133 files) `expires-at` is 15 minutes after the close
(16:15 New York, 13:15 on an early close), and `tt` found by measurement on SPY that the platform
counts to 16:00. For index options, SPXW and XSP, it is the close, and for an AM-settled SPX option
it was 09:30, the open (seen live 2026-11-23). Now:

- Stock, ETF and index options settle at the close of the regular session on the expiration date
  when PM-settled and at its open when AM-settled, from the exchange calendar.
- A date without a session settles with the session before it, as in `volcalc` (2025-01-09 was one).
- Futures options settle at the broker's `expires-at`.
- No IV is computed after the settlement instant. Options that are still quoted then, as ETF options
  may be until 16:15, show their quotes without an IV.

Effect (computed): counted to 16:15, the same price gives an IV 10.6% lower one hour before the
close, 0.5% lower one day before and 0.07% lower seven days before. The platform mode has the same
instant; it stays a separate set for its other conventions.

**Changed 2026-11-27 (owner, WP-1.1 review): dividends, the surface between expiries, index
Greeks.** The reasons and the details are in the technical requirements, section 3, "The surface
package".

- Dividends. Until then the row said "the broker's next ex-date and amount, later ones projected
  from the payment frequency", and gave parity to indexes only. The broker states the last
  ex-date and its amount, not the next one, and no frequency (measured on 135 of its documents).
  Parity gives the forward wherever an expiration has the quotes for it, whatever the
  underlying.
- Surface. Until then the row named an interpolating ATM-variance curve from `bt_dataset`. On
  five invented term structures the two rules differ by 0.05 to 0.85 vol points at the money
  between expiries, and not at all at an expiry (computed). Neither rule knows an earnings day.
- Greeks. The row did not say what the delta of an index option is taken against.

### 11.2 Studies on historical data (to do)

These decide later defaults. Each runs on the T3 store or the `volcalc` lake.

1. **Smile-aware volatility shift.** When the contracts of a ticket have very different IVs,
   does a shift that follows the smile or skew describe what happens better than the same
   shift for every contract?
2. **Volatility shift across expirations.** The distribution of IV changes by maturity
   (shorter maturities are expected to move more), to weight the common slider for tickets
   with several expirations. Known risk: the weights may fail around binary events such as
   earnings, where they would be most useful. The study reports event windows separately.
3. **Path count and model accuracy** for the path numbers of section 6.4.
4. **Broker IV series against own IV** on more roots, and the two checks left open in 6.5.
5. **How reliable the probability numbers are** (added 2026-12-05, owner). The POP, the P50
   and the CVaR of each model against what happened, over different market conditions: calm
   and stressed markets, short and long lives, an ex-dividend date inside the life, earnings.
   Today a number is called reliable or unreliable from the platform's captures and from the
   model's assumptions, not from outcomes. The replica of the platform is a usable version
   and not a settled one: its rules change as new captures come in.

To-do outside the studies: the margin dry-run test; the API terms of use; API checks in
regular hours.

## 12. Research tasks before technical requirements

| Task | Question | How |
|---|---|---|
| A Feature landscape | What other tools offer, what traders miss, ranked shortlist | **Done 2026-11-22** in research mode: `docs/research/reports/Options Tools for a Self-Hosted Premium-Selling App.md` (prompt in `docs/research/A_feature_landscape_prompt.md`). Its shortlist is folded into section 6 as proposals. Weak points: forum evidence is thin, six tools were not checked, most prices come from review sites |
| B Broker API capability | Scopes (read-only grant), browser access, event fields, per-contract candle depth, market-metrics content, terms of use | **Done 2026-11-19** except the terms of use and regular-hours checks: `docs/research/B_broker_api_capability.md` |
| C Charting | Lightweight Charts with custom drawing tools against libraries with drawing built in (for example KLineChart); licences | Desk research **done 2026-11-20**, prototype **done 2026-11-22**: `docs/research/C_charting.md` (results in its sections 10 and 11), code in `prototypes/chart/`. Six checks pass in Chromium, Firefox and WebKit, so Lightweight Charts with the `lightweight-charts-drawing` plugin is confirmed. Left over: touch on a real device; whether 4-hour bars are taken from the broker or built in the backend |
| D Probability and risk methods | Models beyond lognormal POP; roll-for-credit feasibility; assignment risk; CVaR for portfolios; what can be validated on the T3 store | **Done 2026-11-22** in research mode: `docs/research/reports/Probability and Risk Methods for a Self-Hosted Short-Premium Options Analyzer.md` (prompt in `docs/research/D_probability_methods_prompt.md`). Proposal in section 6.4. Still to do: checks against the `tt` captures and validation on the T3 store |
| E Architecture | Pricing core placement and language, code sharing with the existing repos, streaming fan-out, local database, MCP layer | Code audit **done 2026-11-20**: `docs/research/E_code_audit.md`. Architecture **decided 2026-11-20 and 2026-11-21**: `docs/research/E_architecture.md` |
| F UI | Layout of the trade workbench and the linked-tool navigation | Mock-ups as Claude Artifacts: first draft 2026-11-20, reviews on 2026-11-21 and 2026-11-22 (decisions in 6.3), fifth draft published 2026-11-22: workbench and chart window at https://claude.ai/artifact/4WMzVB4aDHEP94qirwLdMg |
