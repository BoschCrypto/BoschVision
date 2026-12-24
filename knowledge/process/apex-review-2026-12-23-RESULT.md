# Apex 8-week review — COMPLETED

**Run 2026-12-24, 09:44 ET** (one day after the scheduled 2026-12-23; the
8-week mark from the 2026-10-28 14:31 UTC start fell on 2026-12-23).

Scope, per `apex-go-live-criteria.md`: **machinery only — did it run, did it
fill, did the replay match. Explicitly not a verdict on profitability.**

## OUTCOME: machinery sound, with one item to fix

Not "carry on unchanged". A real defect surfaced, below.

---

## PART 1 — MACHINERY

| # | Check | Bar | Result | |
|---|---|---|---|---|
| 1 | Did it run? | ≥95% of expected rows, last run <45 min | **672 of 672** in 7 days; last run 0 min ago | **PASS** |
| 2 | Engine failures | <5% of runs failed | **9 of 2,880 = 0.31%** actual run failures | **PASS** |
| 3 | Did it fill? | Valid exit reason; every position stopped | 2 closed both `stop`; 2 open both stopped | **PASS** |
| 4 | Stops honest | No unconfirmed stop exit | clean; no stop exit since 2026-11-05 | **PASS** |
| 5 | Replay gate | Passing, no two consecutive failures | **Pass** — 56.3 days, 1,352 run hours, exact | **PASS** |
| 6 | Independent port | Same trades; equity within 0.5% | identical trades; **0.137%** | **PASS** |
| 7 | Price feed sane | Engine vs Coinbase within 0.1% | ±0.01% today — **but see the finding** | **FAIL for 2 days** |
| 8 | Kill criteria | All six clear | all clear | **PASS** |

### Check 6 — Gate B independent-port cross-check, run fresh today

| | live sim (Alpaca bars) | python port (Coinbase bars) | diff |
|---|---:|---:|---:|
| equity | $11,342.13 | $11,326.59 | −$15.55 (**−0.137%**) |
| cash | $9,858.13 | $9,856.13 | −$2.00 |
| closed trades | 2 | 2 | — |
| trade 1 | sysa_1h L5, stop, −$73.76 | L5, stop, −$74.57 | $0.81 |
| trade 2 | sysa_1h L4, stop, −$68.12 | L4, stop, −$69.30 | $1.18 |
| open BTC | S3 @ $81,256.30 | S3 @ $81,249.32 | $6.98 |
| open ETH | S7 @ $2,357.595 | S7 @ $2,356.89 | $0.71 |

Same engines, sides, contract counts, entry times, exit reasons. The gap is
the price feed, not the logic. **Explained divergence — Gate B satisfied.**

### Check 8 — the six kill criteria

| # | Criterion | Current | Fired |
|---|---|---|---|
| 1 | −25% from high-water mark | **−3.64%** | no |
| 2 | −35% from high-water mark | −3.64% | no |
| 3 | PF <1.0 after 30 closed trades | 2 closed — not applicable | n/a |
| 4 | Replay gate fails twice consecutively | 0 failures in 2,880 runs | no |
| 5 | Any manual override | none | no |
| 6 | 400 days below a prior peak | 19 days | no |

---

## THE FINDING — the feed was degraded for two days and it was not reported

**2026-12-05 and 2026-12-06.** `outlier_ETH` sat at **error** status for **92
consecutive checks**; `outlier_BTC` sat at **warn** for 80. The check's own
message:

> "4 of 23 hours have a high or low more than 50bp from Coinbase — worst: hour
> 13:00 UTC high 1354.67 vs Coinbase 1308.46 (353bp). **The feed looks
> degraded; stops may fire on ticks the real venue never printed.**"

Worst divergences in the window:

| asset | engine bar | Coinbase | gap |
|---|---:|---:|---:|
| BTC, hour 23:00 UTC | high **48,021.28** | 46,111.15 | **414 bp (4.1%)** |
| ETH, hour 13:00 UTC | high **1,354.67** | 1,308.46 | **353 bp (3.5%)** |

By the health routine's own rules, `outlier_*` at **error** (4+ suspect bars in
24h) "**IS an ALERT**". It ran for two days and nobody acted on it.

**Nothing was lost.** Both stops were 57–73% away, so no phantom print came
near one, and the replay gate still matches the frozen rules exactly. But the
entire risk control of this system is stop-based, and a 414bp print that the
real venue never made is precisely what takes out a stop that *is* close. This
is a live-money failure mode, demonstrated on paper, for free. It is the single
most valuable thing this review produced.

### Why it was not reported — a reporting failure, mine

Claude reviewed the simulator on 2026-12-11 and 2026-12-13 and reported it
clean apart from the 2026-12-12 outage. Both reviews queried only a **24-hour
window**. Dec 5–6 fell outside it and was never looked at. The Dec 12 outage
was caught only because it happened to land inside the window.

This is the second instance of the same pattern in this project (the NVDA watch
reported "no change" on 2026-11-20 while NVDA fell 14%). The fix is the same:
**a periodic review queries the whole period since the last review, not a
rolling 24 hours.**

---

## PART 2 — STATE (for the record, not a verdict)

| | 2026-12-24 |
|---|---:|
| Equity | $11,342.13 |
| Return since 2026-10-28 | **+13.42%** |
| Peak equity | $11,770.53 |
| From peak | −3.64% |
| Worst drawdown ever | −3.96% |
| Closed trades | **2** |
| **Realised P&L** | **−$141.87** |
| Unrealised | +$1,484.00 |
| BTC / ETH | $48,194 / $1,560.47 |
| Funding | BTC +1.7%/yr, ETH +0.8%/yr (normal) |

Both open shorts are unchanged since 2026-10-29. Every dollar of the gain is
unrealised, in two positions; realised P&L is negative. Open profit has fallen
from $1,567.90 on 2026-12-14 as both assets bounced ~6%.

---

## PART 3 — DECISIONS

### 3a. Trade rate — Gate B's date must be restated
57 days, **4 trades initiated, 2 closed**. That is ~26 initiated/yr against the
66/yr the criteria assumed. 30 **closed** trades is not April 2027; on this
rate it is 2028 or later. **Decision required: restate the date, or change the
gate.** Claude's standing recommendation is to replace the trade count with
three measurements (slippage on 5–10 real fills, carry actual vs modelled,
venue behaviour under stress), which do not require 30 trades.

### 3b. Carry sign — still open
Funding is positive ~85% of the time, so shorts receive it; the sim charges a
flat 10%/yr to both sides. Over the 332-trade backtest that over-charges $2,504
(5.0% of final equity). Fix should read real funding per side, not flip a sign
on a flat rate. **Open.**

### 3c. Sizing-floor contradiction — **CLOSED 2026-12-13**
Corrected; $5,000 minimum unchanged as a chosen margin. No bar moved.

### 3d. Signature — **CLOSED 2026-12-13**
`apex-go-live-criteria.md` signed and dated.

### 3e. NEW — feed quality needs a rule
The engine reads Alpaca; the health check compares against Coinbase and can
see when they diverge. Today there is no rule for what the engine should *do*
about it. **Decision required:** at minimum, a degraded-feed condition should
block new entries and suspend stop execution until the feed agrees again,
since the alternative is being stopped out on a price that never existed.
This is a live-money rule, not needed on paper, so it belongs in Gate C.

---

## PART 4 — UNCHANGED AND OUT OF SCOPE

- No funding or go-live decision. Gate B unmet.
- No parameter or rule change. Everything tested since the criteria were
  written says the settings are done.
- Planning band not revised on the measured Kraken costs; Gate C needs 5 real
  fills and there are zero.
- Gate A: emergency fund **reported ready by Waldo 2026-12-13, vehicle not yet
  confirmed** ($7,065 in a government money market fund, not a sweep);
  2026 Roth **deferred by his decision**, deadline 2027-04-15; Schwab balance
  **declined** — the concentration cap therefore goes unchecked by his choice,
  recorded here so it is a decision rather than an omission.

---

## NEXT REVIEW

Not a calendar date. At **30 closed trades**, or whenever 3a replaces that
gate. Until then the system runs unchanged, and the next check should query
**the whole period since 2026-12-24**, not a 24-hour window.

Reviewed by: ________________  date ________
