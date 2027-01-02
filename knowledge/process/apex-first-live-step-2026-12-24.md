# The first live step — a plan, 2026-12-24

Waldo asked what a first live step would look like. This is a plan, not an
authorisation. **Nothing here is approved, nothing is placed, and no order will
ever be placed without his explicit approval of that specific order.**

## The structural point: two different tests, two different budgets

The review's open items conflate two things that should be separated:

| | **measure execution** | **run the strategy** |
|---|---|---|
| question | do real fills match the model? | does the edge exist live? |
| needs | *orders* | the *strategy*, at the sizing floor |
| capital | **a few hundred dollars** | **$5,000** |
| time | days | years |
| cost of being wrong | tens of dollars | thousands |

**You do not need the strategy to measure slippage. You need orders.** Gate C
asks for "slippage measured on at least 5 real fills" — five deliberate round
trips produce that in an afternoon. Waiting for the strategy to generate them
takes a year, because it initiates ~26 trades/yr across three engines.

That is the whole insight. Phase 1 below is a **measurement exercise with a
capped budget**, not a scaled-down version of the system.

## Venue: measure on Coinbase, trade on Kraken later

| | Coinbase | Kraken | Robinhood |
|---|---|---|---|
| perp contract | BIP, 0.01 BTC | PBTCUCZ50, 0.01 BTC | in the app |
| taker fee | **0.10% of notional** (~$0.48/side on a $482 contract) | **$0.0113/side** | unknown |
| connector here | **yes, with a fills tool reporting commissions** | **none** | **no futures tools at all** |
| unknowns | futures approval not confirmed | 5 open items incl. CT eligibility, automation permission | contract specs, fees, API |

Checked today: the Robinhood connector exposes equity, options, spot crypto
and advanced orders — **no futures endpoints**. Its perps are app-only, so
fills could not be read back programmatically. That rules it out for a
measurement whose whole point is reading fills.

Coinbase's `orders_fills` returns each execution **with its commission and
maker/taker flag**. That makes Phase 1 measurable by tool rather than by hand,
which matters more than the fee difference at this size: 5 round trips cost
about **$5** in commission either way.

**Correction to the 2026-12-13 cost finding.** That note said the model's
0.06%/side is ~26× the real fee. That is true **for Kraken**. Coinbase's taker
rate of 0.10% is **1.67× the model** — the backtest *understates* Coinbase
fees. The "costs are the only real Sharpe lever" result is venue-specific and
does not survive a move to Coinbase. The +0.25 Sharpe figure applies to Kraken
only.

## Phase 1 — execution measurement

**Budget: $300–600. Expected total cost $20–50**, mostly slippage and position
drift, with maybe $100 of variance. This is a tuition payment, not an
allocation.

Steps, in order:

0. **Confirm Coinbase futures approval.** US futures need separate approval
   beyond spot. The account's futures balance summary did not come back today,
   which means *unavailable*, not zero — so this is genuinely unknown. Account
   balance is currently **$0.00**.
1. **Verify tax treatment with a professional first, not last.** Section 1256
   vs ordinary is unsettled and could swing after-tax return more than any
   optimisation in this project. Doing five trades before knowing the treatment
   means learning it from a tax form in April.
2. Fund $300–600.
3. **Five deliberate round trips on one contract** (0.01 BTC ≈ $482 notional).
   Not strategy signals — deliberate orders placed to be measured.
   - At least one must be a **stop order that actually triggers**. The backtest
     fills stops *at* the stop price unless the bar gaps, and that is its single
     most optimistic assumption. It is the one fill type that must be measured.
   - Vary the conditions: at least one in thin hours, one in a fast move.
4. **Hold one position across a funding timestamp.** That settles item 3b — the
   carry sign — with a real statement rather than an argument.
5. Read every fill back with the connector: intended price vs actual, and the
   commission charged.
6. Record any rejection, outage, or margin behaviour. If something like the
   Dec 12 feed outage happens with money on, that is the most valuable data
   point available and it costs $482 of exposure to observe.

### What Phase 1 closes

- **Gate C's five measured fills** — satisfied directly.
- **3b, the carry sign** — settled with a real funding statement.
- **3a, the 30-trade gate** — replaced. The three measurements the review
  proposed (slippage, carry, venue behaviour) are exactly what Phase 1
  produces, and none of them needs 30 closed trades.
- The **degraded-feed rule** (`apex-degraded-feed-proposal-2026-12-24.md`) gets
  a real execution path to be built against.

### What Phase 1 does not do

It says **nothing about whether the edge is real**. Five deliberate round trips
are not a test of the strategy and must never be reported as one. If they are
profitable, that is noise.

## Phase 2 — the strategy, later

Only after Gate C is complete and Gate A is formally closed. At the sizing
floor (~$3,000 measured, $5,000 chosen), on Kraken for the fee advantage,
accepting that below ~$20,000 the 0.5 ETH contract drops about a fifth of the
ETH engine's trades.

## What the signed criteria require before Phase 1

`apex-go-live-criteria.md` says **"No real money goes into this system until
Gate A is met."** A $500 execution test is real money. Phase 1 therefore needs
a **written amendment, with reason and date**, not a quiet exception. Four
things:

1. **Emergency fund** — reported ready 2026-12-13; the gate names $7,065 in a
   government money market fund, not a sweep. Confirm the vehicle.
2. **Roth** — deferred by his decision. The gate's wording is "funded, **or the
   deadline consciously allowed to pass in writing**." Deferring is not the
   same as letting it lapse; the deadline is **2027-04-15**. Write which it is.
3. **Schwab** — declined. Record it as a conscious waiver, so the concentration
   cap is a decision rather than an omission.
4. **A new carve-out**: a capped execution-measurement budget, named in dollars,
   separate from the strategy allocation, which Gate C work may spend. Written
   as what it is — buying information, not taking a position.

Point 4 is the honest framing. Phase 1 is not funding the system early. It is
spending a bounded amount to measure the assumptions the system's expected
return rests on. If it is written as anything else, it becomes the exact
failure the criteria exist to prevent: a gate loosened during a run of gains.

## Standing constraints, unchanged

- No order is placed without Waldo's explicit real-time approval of that
  specific order. This does not loosen because a plan exists.
- Claude has no Kraken access at all, and Coinbase trading here would still go
  through preview-then-approve on every order.
- The paper simulator keeps running untouched. Phase 1 is beside it, not
  instead of it, and it is not a reason to change a frozen rule.
