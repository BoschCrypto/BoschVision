# Apex 8-week review — 2026-12-23 checklist

Prepared 2026-12-14. Values below are live as of **2026-12-14 01:05 UTC**;
re-read them on the day and write the real numbers in the right-hand column.

---

## READ THIS FIRST — what this review decides

From `apex-go-live-criteria.md`, written 2026-11-10, before any of this:

> **2026-12-23 | ~10 closed trades | Machinery only: did it run, fill, and
> replay cleanly. No verdict.**

> "That is a machinery check — did it run, did it fill, did the replay match —
> and **explicitly not a verdict on profitability. Do not treat it as one.**"

And the rule that matters most on the day:

> "These criteria may be revised, but only in writing, with the reason and the
> date, and **never during or immediately after a run of wins or losses.**
> A criterion loosened the week it is about to be breached is not a criterion."

**You will walk in up to ~+14% with two shorts printing money.** That is
exactly the condition this rule was written to defend against. If the review
ends with "it clearly works, let's accelerate," the document did its job only
if you notice that is what happened.

**This review cannot fund anything.** Funding is Gate B at 30 closed trades,
and only with Gates A, C and D also met.

---

## PART 1 — MACHINERY (the whole job). Bars set in advance.

| # | Check | Pass bar (pre-registered) | As of 2026-12-14 | On the day |
|---|---|---|---|---|
| 1 | **Did it run?** | ≥95% of expected 15-min health rows in the last 7 days, and last run <45 min old | 672 of 672 rows (100%); last run fresh | ☐ |
| 2 | **Engine failures** | <5% of runs failed | 9 of 672 = **1.3%** (all one outage, see below) | ☐ |
| 3 | **Did it fill?** | Every closed trade has a valid exit reason; no open position without a stop | 2 closed, both `stop`; 2 open, both stopped | ☐ |
| 4 | **Stops honest** | No stop exit unconfirmed by Coinbase in the period | `stop_confirm` clean | ☐ |
| 5 | **Did the replay match?** | Gate currently passing, no two consecutive failures | **Pass** — 46.3 days, 1,112 run hours, exact match | ☐ |
| 6 | **Independent port agrees** | Same trades, sides and sizes; equity within 0.5% | Identical trades; equity differs **0.07%** | ☐ |
| 7 | **Price feed sane** | Engine vs Coinbase within 0.1% on the hour | ±0.01% | ☐ |
| 8 | **No kill criterion fired** | All six below clear | All clear | ☐ |

### Check 6 detail — run it fresh on the day

`cd scripts/apex && python3 -I` the port seeded at `2026-10-28T16:30:00Z`.
Last run:

| | live sim (Alpaca bars) | python port (Coinbase bars) | difference |
|---|---:|---:|---:|
| equity | $11,426.02 | $11,417.85 | $8.17 (0.07%) |
| cash | $9,858.13 | $9,856.13 | $2.00 |
| closed trades | 2 | 2 | — |
| BTC short entry | $81,256.30 | $81,249.32 | $6.98 (0.009%) |
| ETH short entry | $2,357.595 | $2,356.89 | $0.71 (0.03%) |

Same engines, sides, contract counts, entry times and exit reasons. The gap is
the price feed, not the logic. **That is an explained divergence, which is what
Gate B asks for.**

### Check 8 — the six kill criteria, verbatim

| # | Criterion | Current | Fired? |
|---|---|---|---|
| 1 | −25% from high-water mark → halve risk | **−2.9%** | ☐ no |
| 2 | −35% from high-water mark → flat, stop, review | −2.9% | ☐ no |
| 3 | Profit factor <1.0 after 30 closed trades | only 2 closed — **not yet applicable** | ☐ n/a |
| 4 | Replay gate fails twice consecutively | 0 failures | ☐ no |
| 5 | Any manual override of a system entry or exit | none | ☐ no |
| 6 | 400 days below a prior peak | 9 days | ☐ no |

### The one incident in the period — disclose it, don't bury it

**2026-12-12, 19:20–21:20 UTC.** Nine consecutive runs failed: the Alpaca feed
returned HTTP 522 and bars went 80 minutes stale. Recovered unaided by 22:20.
No 8-hour bar closed inside the window, and the replay gate still matches the
frozen rules exactly, so nothing was lost or corrupted.

Also **2026-12-10, 08:05–18:50 UTC**: 44 consecutive `outlier_ETH` warnings
(2 of 23 hours more than 50bp from Coinbase). FYI-level by the routine's own
rules; cleared unaided.

**Question for the day:** a single upstream outage took the engine down for two
hours. On paper that cost nothing. With real money and a stop in the way, would
it have? Worth a written answer, not a shrug.

---

## PART 2 — STATE, for the record only (not a verdict)

| | 2026-12-14 | On the day |
|---|---:|---|
| Equity | $11,426.02 | |
| Return since 2026-10-28 | +14.26% | |
| Peak equity | $11,770.53 | |
| From peak | −2.93% | |
| Worst drawdown ever | −3.96% | |
| Closed trades | **2** | |
| Realised P&L | **−$141.87** | |
| Unrealised | +$1,567.90 | |
| Open | BTC short 3 @ $81,256; ETH short 7 @ $2,357.60 | |

**Write this sentence into the record and do not soften it:** every dollar of
the gain is unrealised, in two positions, and realised P&L is negative.

---

## PART 3 — THREE THINGS THAT NEED A DECISION

### 3a. The trade-count projection missed badly — Gate B's date moves

The criteria projected **~10 closed trades by today**. There are **2**. Four
trades have been *initiated* in 46 days (~32/yr) against the 66/yr assumed,
because both 8h shorts have been held for six weeks. That is the system working
as designed, and it pushes Gate B's 30 closed trades well past the April 2027
estimate.

**Decide:** restate Gate B's expected date from the observed trade rate, or
leave it and accept that it is now optimistic. Either way, write it down.

### 3b. The carry sign is wrong — a correctness bug, not a parameter

`knowledge/process/apex-funding-study-2026-12-13.md`. Funding is positive 85%
of the time, meaning shorts *receive* it, but the sim charges a flat 10%/yr
carry to **both** sides. Over the 332-trade backtest it over-charged $2,504 —
5.0% of final equity — of which $2,034 is shorts billed for income they would
be paid.

The backtest is therefore **conservative** on this axis. But it flips with the
regime: BTC funding was −23.5%/yr on 2026-12-11, where shorts genuinely pay and
the flat 10% *understated* the cost.

**Decide:** fix now, fix at go-live, or leave it. If fixing, it must read real
funding per side, not flip a sign on a flat rate. Note that fixing it *raises*
backtest returns, which is the direction that deserves the most scrutiny.

### 3c. Sizing-floor contradiction — ~~decide~~ **CLOSED 2026-12-13**

The criteria document said *"Below about $5,000 the system cannot execute its
own rules."* Corrected: the measured execution floor is nearer **$3,000**
(1 skipped trade of 332, 0.69% median risk against a 0.667% target). The
**$5,000 minimum allocation is unchanged**, restated as a chosen margin rather
than a measured limit. Logged in the criteria document's revision log. No bar
moved. Nothing to decide on the day — just confirm you are happy with it.

### 3d. Signature — ~~decide~~ **CLOSED 2026-12-13**

`apex-go-live-criteria.md` is **signed, dated 2026-12-13**, recorded by Claude
on Waldo's explicit instruction. It is now the standard this review is run
against. Nothing to decide on the day — but read the seven numbered bindings
in its SIGN-OFF section before the review, and say so if any of them is not
what you meant.

---

## PART 4 — EXPLICITLY OUT OF SCOPE TODAY

Do not open these. They are not what this date is for.

- **Any funding or go-live decision.** Gate B, ~30 trades, 2027 at the earliest.
- **Any parameter or rule change.** Everything tested since has said the same
  thing: the funding filter does not survive walk-forward (−0.02 to +0.14 mean
  Sharpe, not significant), no parameter variant beats the live settings on
  Sharpe, engine re-weighting is already at its diversification ceiling (1.40
  actual vs 1.39 theoretical), sizing is leverage not edge, and trailing stops
  lose **in-sample and out** (−0.17 mean OOS Sharpe, −11.1pp CAGR).
- **Revising the planning band upward** on the measured Kraken costs. Gate C
  requires slippage on 5 real fills; there are zero. The modelled 0.06% may be
  absorbing unmeasured slippage.
- **Gate A.** Unchanged and not this review's business: emergency fund **$0** of
  $7,065; 2026 Roth **unfunded**, $7,500 of room expiring **2027-04-15**;
  Schwab balance **still unreported**.

---

## PART 5 — OUTCOME

Tick one. Most 8-week machinery reviews should end in the first box.

- ☐ **Machinery sound. Carry on unchanged.** Next review at ~30 closed trades.
- ☐ **Machinery sound with items to fix** — list them, with dates.
- ☐ **Machinery not sound** — name what failed and stop until it is understood.

Decisions recorded (3a–3d):

```
3a trade-rate / Gate B date ........................................
3b carry sign ......................................................
3c sizing-floor contradiction ....... CLOSED 2026-12-13 (confirm only)
3d signature ........................ CLOSED 2026-12-13 (confirm only)
```

Reviewed by: Waldo Bosch ________________  date ________

Next review due: ____________ (at ~30 closed trades, not a calendar date)
