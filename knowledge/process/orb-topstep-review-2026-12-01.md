# The 15-min ORB / TopStep post — tested, 2026-12-01

Waldo sent two screenshots of a thread ("beyondbetares…", dated 7 July)
claiming a 15-minute Opening-Range Breakout on CME micro futures passes a
TopStep 100K Combine ~53% of the time, compounding at ~12–16%/yr.
Instruction: execute and backtest it, don't touch the Apex simulator.
The Apex simulator was not touched: no `sim_*` write, no Lovable message,
no engine change. All work is new, under `scripts/orb/`.

## What the post claims

| | frame A (244 attempts) | frame B (31 attempts) |
|---|---|---|
| CAGR | 12.0% | 16.3% |
| MaxDD | −5.2% | −5.2% |
| Vol63 | 5.1% | 4.6% |
| Sharpe | 1.44 | 1.75 |
| EV/mo | $1,129 | $1,460 |
| PASS | 64% | 100% |

Rules: $100k account, +$6,000 to pass, $3,000 trailing drawdown, 0.40%
risk/trade, hard $800 daily stop, flat by the close. Headline verdict in
the text: **~53% pass per attempt**.

The two images are frames of one animation at 31 and 244 of 500 paths, so
the differing panels are a converging counter, not a contradiction.

**The author explicitly withholds the edge:** "The vanilla version is
public and mediocre. The edge is entirely in what it refuses to trade, and
that part stays in the vault." That sentence governs everything below —
the testable part is, by his own description, not the part that works.

## Finding 1 — the public strategy has negative expectancy before costs

Vanilla 15-min ORB exactly as described: mark the 09:30–09:45 ET range,
take the first break, stop at the opposite end of the range, flat at the
close, one trade per day. Tested on SPY/QQQ/IWM/DIA — the RTH proxies for
MES/MNQ/M2K/MYM. 60 sessions (2026-09-04 → 2026-11-30), 239 trades.

| round-trip cost | expectancy | profit factor | annualised @0.40% |
|---|---|---|---|
| **0 bp (free)** | **−0.082 R** | **0.85** | — |
| 1 bp | −0.110 R | 0.81 | — |
| 2 bp (realistic for micros) | −0.138 R | 0.77 | −44.3% |
| 4 bp | −0.195 R | 0.69 | −55.6% |

Win rate 35.1%, avg win +1.36R, avg loss −0.86R, 51% of trades stopped.
Per symbol at zero cost: SPY +0.015R, IWM +0.030R, QQQ −0.287R,
DIA −0.084R — two marginally positive, two negative, pooled negative.

**It loses before it pays anything.** That is a stronger statement than
"costs kill it".

No filter search was run. With 60 sessions, searching for the filter that
makes this work would manufacture one — that is the overfitting trap, not
a test. The vanilla version is what is public, so the vanilla version is
what was measured.

## Finding 2 — the claimed pass rate does not follow from the claimed stats

Monte Carlo of the combine (200k paths, daily P&L normal, $800 daily stop,
trailing DD both pure and TopStep-style locking at +$3k):

| strategy assumption | pass (pure trailing) | pass (locked) |
|---|---|---|
| losing, −5%/yr | 3.8% | 4.3% |
| **zero edge, 0% drift** | **15.6%** | **18.0%** |
| +7%/yr | 52.0% | 58.2% |
| **the post's 12.0% CAGR** | **76.9%** | **82.5%** |
| **the post's 16.3% CAGR** | **89.5%** | **92.9%** |

The post's own displayed CAGR implies a **77–93%** pass rate. Its headline
is **~53%**, which corresponds to a strategy earning about **7%/yr** —
little more than half what the top panel shows.

The gap is reconcilable only through his stated pessimistic resampling
("losing days are forced to cluster into worse streaks than history ever
actually served"). Measured: dragging 77% down to 53% takes roughly a
**1.5× inflation of effective volatility**. That is a large, undisclosed
knob. Turn it and you can print any number from ~40% to ~82%.

So the criticism the post levels at prop-firm funnels — that the headline
number is an artefact of undisclosed modelling — applies to its own 53%.

## Finding 3 — the combine on the measured distribution

Bootstrapping the real measured daily P&L into the same combine engine:

| cost | mean $/day | pass | bust |
|---|---|---|---|
| 0 bp | −$131 | 33.2% | 66.8% |
| 2 bp | −$221 | 27.0% | 73.0% |
| 4 bp | −$311 | 21.7% | 78.3% |

**21–33%**, against the post's 53% and a zero-edge baseline of 18%.

## What the post gets right, and it is not nothing

1. **"The binding constraint was never the edge, it's the drawdown limit."**
   Confirmed. Even at the claimed Sharpe 1.44 you still bust 16–22% of
   attempts. The trailing DD, not the signal, decides the outcome.
2. **"Five accounts is one bet cloned five times, not five independent
   bets."** Correct, and the single most valuable line in the thread.
   Same signal, same days, correlation ≈ 1.
3. Advertised prop-firm pass rates genuinely are selection-biased.

## Internal inconsistency worth noting

Point 6 claims "~$3K/mo of raw expected edge" per account. Both on-screen
panels read EV/mo **$1,129** and **$1,456**. The text overstates his own
chart by roughly 2×.

## Limits of this test — stated plainly

- **60 sessions only.** Yahoo caps 5-minute history at 60 days and no
  other intraday source is reachable from this environment. Bootstrap 95%
  CI on pooled Sharpe at 2bp is **−8.02 to +1.60** — a positive Sharpe is
  not excluded. This test *fails to find* the claimed edge; it does not
  prove the strategy loses.
- ETF RTH proxies, not the micro futures themselves. Close, not identical.
- The private filter was not and cannot be tested.
- A proper test needs ~2+ years of 5-minute data (Polygon free tier would
  do it, via `request_credential` on `api.polygon.io`).

## Verdict

Nothing here is actionable. The one component that is public measures
negative before costs; the component that produces the claimed Sharpe is
withheld by the author; and the headline pass rate is not derivable from
the author's own displayed statistics. Taking the post at face value means
trusting an undisclosed filter to turn a negative-expectancy strategy into
Sharpe 1.44.

Against Waldo's standing rules this also fails on capital: a TopStep 100K
Combine costs a monthly fee to attempt, his emergency fund is unfunded,
and $7,500 of 2026 Roth room expires 2027-04-15.

## Environment note

`query1.finance.yahoo.com` and `stooq.com` were added to the BoschVision
allowlist to run this. Stooq turned out to be behind a JS challenge and is
unusable; Yahoo supplied the data. The Yahoo host is worth keeping.
