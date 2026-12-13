# Does funding rate predict the Apex strategy? — 2026-12-13

Waldo asked whether a correlation between funding rate and the strategy exists
by now, and whether using it would raise the Sharpe ratio. This tests the
playbook's **Rule 1** ("funding beyond ±20%/yr means that side is crowded"),
which has always been marked *a candidate under test, not active*.

## Data

- `sim_funding` holds only **46 days** (4,287 rows/asset since 2026-10-29).
  Far too short. Not used for the test.
- Downloaded **6 years of Binance perp funding** (BTCUSDT, ETHUSDT, 2021-01 →
  2026-12): **6,480 prints per asset**, 3 a day. `scripts/apex/get_funding.py`.
- Re-downloaded Coinbase hourly bars: **52,143 per asset, zero missing hours**
  (the 2026-11-10 pull had 13 missing).
- Backtest re-run on them: 332 trades, $10,000 → $50,096. Matches the
  2026-11-10 result ($45,031) allowing for the extra month of data.

## Finding 1 — the correlation is not there

Trade level (n=318), dependent variable = signed % move entry to exit:

| predictor | Pearson | t | Spearman |
|---|---:|---:|---:|
| funding at entry | −0.093 | −1.66 | −0.092 |
| mean funding while held | +0.077 | +1.36 | −0.009 |
| carry paid to the position at entry | −0.036 | −0.63 | −0.008 |

Nothing clears |t| = 1.96. The second row's Pearson and Spearman disagree in
sign, which means outliers, not signal. By side: longs r = −0.100 (t = −1.47),
shorts r = −0.130 (t = −1.33).

Day level (n=1,859 days), does funding **predict** forward returns:

| horizon | BTC funding | ETH funding |
|---|---:|---:|
| next 1 day | r = +0.031 (t = +1.34) | r = +0.018 (t = +0.77) |
| next 5 days | r = +0.003 (t = +0.13) | r = +0.012 (t = +0.50) |
| next 20 days | r = −0.029 (t = −1.22) | r = +0.003 (t = +0.11) |

**Flat zero.** Funding carries no forecast of this strategy's returns.

## Finding 2 — Rule 1 as written almost never fires

Over five years, the ±20%/yr threshold caught **12 of 332 trades**:

| | n | mean return | net |
|---|---:|---:|---:|
| shorts entered with funding < −20%/yr | **2** | +4.69% | +$69 |
| longs entered with funding > +20%/yr | **10** | −2.95% | −$1,130 |

Two short trades in five years. Rule 1 cannot be evaluated, let alone relied
on. It is not a rule, it is an anecdote waiting to happen.

## Finding 3 — an in-sample pattern that does not survive

Trades bucketed by funding at entry (quintiles):

| funding at entry | n | mean return | net |
|---|---:|---:|---:|
| −199.8% .. +2.0% | 63 | +2.88% | +$5,318 |
| +2.0% .. +5.7% | 63 | +3.93% | +$13,894 |
| +5.7% .. +8.9% | 63 | +4.68% | +$17,223 |
| +9.1% .. +11.0% | 63 | +0.07% | +$538 |
| +11.0% .. +74.7% | 66 | +0.28% | −$1,856 |

The top two buckets contribute −$1,318 of a ~$36,000 profit. That suggests
"don't enter when funding is rich". Fitted on the whole five years it looks
excellent:

| | Sharpe | CAGR | trades |
|---|---:|---:|---:|
| no filter | **1.33** | +35.6% | 332 |
| Rule A (skip the crowded side), best T=10 | 1.50 | +39.4% | 273 |
| Rule B (skip any entry when funding > T), best T=8 | **1.54** | +40.2% | 254 |

**Then walk it forward** — fit T on training years only, freeze, run the next:

| rule | fold 1 | fold 2 | fold 3 | mean ΔSharpe | t |
|---|---:|---:|---:|---:|---:|
| A — crowding (Rule 1) | +0.17 | −0.26 | +0.03 | **−0.02** | −0.16 |
| B — skip rich funding | +0.52 | −0.10 | +0.01 | **+0.14** | +0.75 |

Rule A gives nothing. Rule B's positive mean is **one fold** (+0.52 in
2023-11→2024-11); the other two are −0.10 and +0.01, and t = 0.75 is nowhere
near significant. Fold 2's CAGR fell from +32.9% to +24.1% under the filter.

The threshold T=8 was picked in all three folds, which is mild evidence of
parameter stability — but a stable parameter with no out-of-sample benefit is
still no benefit.

**Answer to the question asked: no.** On this evidence a funding filter does
not raise the Sharpe ratio. The in-sample lift from 1.33 to 1.54 is the same
shape as the ORB filter result from 2026-12-02: large in-sample, gone out of
sample.

## Finding 4 — the real one: the sim's carry has the wrong sign for shorts

Funding is **positive 85% of the time** (BTC mean +6.8%/yr over five years,
ETH +6.0%). Positive funding means longs pay and **shorts receive**.

`sim-core.ts` and the Python port both charge a flat **10%/yr carry to every
position, on both sides** — `net = gross − entry fee − exit fee − carry`, with
carry always subtracted.

Over the 332 backtest trades:

| | sim charged | real signed funding | difference |
|---|---:|---:|---:|
| longs (n=227) | $3,509 | $3,039 paid | +$470 |
| **shorts (n=105)** | **$1,461 charged** | **$573 received** | **+$2,034** |
| total | $4,970 | $2,466 | **+$2,504** |

The sim over-charges carry by **$2,504 — 5.0% of final equity** — and three
quarters of that is shorts being billed for funding they would have been paid.

Two things follow:

1. The backtest is **conservative**, not inflated, on this axis. Correcting it
   raises five-year equity from $50,096 to about $52,600.
2. It cuts the other way in the current regime. BTC funding was **−23.5%/yr on
   2026-12-11** and −7.9% on 2026-12-13; negative funding means shorts pay. So
   the live sim's two open shorts are, right now, genuinely paying — and at
   −23.5% the flat 10% charge was *under*-stating the cost, not over-stating it.

## What this does and does not authorise

**Does not:** any change to the live simulator. Rules are frozen until the
2026-12-23 review and nothing here is a reason to break that. Rule 1 stays
inactive — this is evidence it should stay inactive permanently, not evidence
to activate it.

**Worth raising at the 2026-12-23 review:** the carry sign is a correctness
bug, not a parameter. A cost model that bills a position for income it would
receive is wrong in the same category as the ET/UTC class of error. It should
be fixed by reading real funding per side rather than by flipping a sign on a
flat rate, since the flat rate is also wrong in both directions depending on
regime.

## Reproduce

`scripts/apex/get_funding.py <outdir>` then `funding_study.py`,
`funding_filter_wf.py`, `carry_check.py` (paths at the top of each).
`simport.py` gained an optional `entry_filter(asset, side, t_ms) -> bool`
hook, default `None`, so every existing caller is unchanged.

## Caveats

- One strategy, two assets, five years, 332 trades of which 10 carry 87% of
  the profit. Bucket totals are hostage to where those 10 landed.
- Binance perp funding stands in for the venue the system would actually
  trade. Kraken's funding differs.
- Three walk-forward folds inside one five-year sample are not three
  independent experiments.
- Several hypotheses were tested; no multiple-comparison correction was
  applied, which makes the weak negative results weaker still, not stronger.
