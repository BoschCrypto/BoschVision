# Trailing stops, walk-forwarded — 2026-12-13

The last structural idea left on the list from `apex-sharpe-levers-2026-12-13.md`.
Waldo asked for it to be tested properly. **Answer: no. Decisively.**

Nothing was applied. Rules stay frozen to the 2026-12-23 review.

## Implementation

`simport.py` gained `trail_atr=K`: the stop ratchets to
`extreme since entry −/+ K × ATR-at-entry`, **tightening only**. The initial
stop (2 ATR on the 8h engines, 3 ATR on sysa_1h) is untouched, so a very large
K reproduces the frozen system.

Two guards:
- **Parity verified.** `trail_atr=None`, no argument, and `trail_atr=1e9` all
  return **$50,095.55 on 332 trades**, identical to the cent.
- **No intrabar look-ahead.** The ratchet is applied *after* the bar's stop
  check, so a bar's own extreme can only move the stop for later bars.

## In-sample over five years — it loses with full hindsight

| trail | Sharpe | CAGR | maxDD | trades | win% | PF | avg win | top-10 profit | stopped |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **none (live)** | **1.33** | **+35.6%** | −19.0% | 332 | 26% | 2.12 | +$722 | **+$28,871** | 40% |
| K=6.0 ATR | 1.09 | +20.8% | −13.3% | 452 | 30% | 1.58 | +$285 | +$11,305 | 65% |
| K=4.0 ATR | 1.01 | +18.3% | −13.3% | 660 | 34% | 1.39 | +$200 | +$9,783 | 82% |
| K=3.0 ATR | 0.74 | +12.1% | −14.1% | 977 | 36% | 1.19 | +$128 | +$6,495 | 91% |
| K=2.0 ATR | 0.30 | +3.7% | −20.9% | 1,938 | 35% | 1.04 | +$71 | +$4,200 | 97% |
| K=1.0 ATR | −1.39 | −20.2% | −68.5% | 5,591 | 34% | 0.85 | +$20 | +$1,656 | 100% |
| K=0.5 ATR | −4.24 | −39.2% | −91.9% | 7,909 | 33% | 0.69 | +$8 | +$847 | 100% |

**No value of K beats the frozen system, at any setting, fitted on the whole
sample.** That is stronger evidence than a walk-forward failure: normally
in-sample fitting flatters a change, and here even hindsight cannot rescue it.

## The mechanism is right there in the table

As the trail tightens:
- **win rate rises** (26% → 34%)
- **average win collapses** (+$722 → +$20)
- **top-10 trade profit collapses** (+$28,871 → +$1,656)
- **stop-outs go to 100%**, and trade count goes from 332 to 7,909

The trail converts a few enormous trend winners into many small ones. Since
**10 of 332 trades carry 87% of the five-year profit**, destroying those
trades destroys the system. This is the concentration finding from the
five-year backtest acting as a constraint, not a curiosity.

## Walk-forward — same answer

Fit K on training years only, freeze, run the next year:

| test year | K fitted | OOS Sharpe | frozen | Δ | OOS CAGR | frozen | OOS maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2023-11 → 2024-11 | 4.0 | 1.17 | 1.22 | −0.05 | +23.6% | +33.3% | −12.1% |
| 2024-11 → 2025-11 | 4.0 | 0.90 | 1.38 | **−0.48** | +15.6% | +32.9% | −10.1% |
| 2025-11 → 2026-11 | 6.0 | 1.34 | 1.30 | +0.04 | +30.5% | +36.7% | −8.3% |

**Mean out-of-sample Sharpe change −0.17** (t = −1.02), 1 of 3 folds improved,
**mean CAGR −11.1 percentage points**.

## The one thing the trail does do

It cuts drawdown, substantially and consistently: −19.0% → −13.3% in-sample,
and out-of-sample −8.3% to −12.1% in every fold. It works as designed on the
risk side. It simply costs far more return than it saves risk, and Sharpe is
the ratio that prices exactly that trade-off.

**That matters if the objective is ever survival rather than risk-adjusted
return.** Under a hard trailing-drawdown constraint — a prop-firm combine of
the kind tested in `orb-topstep-review-2026-12-01.md`, where the binding
constraint is the drawdown limit and not the edge — a trailing stop becomes a
legitimate tool, because busting ends the account regardless of expectancy. It
is the wrong tool for a system trading its own capital to a Sharpe objective.

## Verdict

Keep the stops fixed. This closes the last structural idea on the list.

Taken together with the funding study and the lever diagnosis, everything
tested against this system now says the same thing: **the parameters and rules
are done, and the only genuine improvement left is using the venue's real
costs** — which is a correctness item for the Dec 23 review, not an
optimisation, and must not enter the planning band until slippage is measured
on real fills.

## Reproduce

`scripts/apex/trail_wf.py`.
