# PROPOSAL — a degraded-feed rule for the Apex engines, 2026-12-24

Opened as item **3e** by the 8-week review. Waldo asked for it to be built as
a proposal to review.

**Nothing is applied.** The live simulator is untouched — no `sim-*.ts` edit,
no Lovable message, no `sim_*` write. The rule exists only in the research
port (`scripts/apex/simport.py`), default off, parity-verified.

---

## 1. The reframe: the problem is wicks, not closes

The review found `outlier_ETH` at **error** for 92 consecutive checks on
2026-12-05/06, with bars up to **414 bp** from Coinbase. But over those same
two days:

| check | what it compares | status, 193 checks |
|---|---|---|
| `price_BTC` / `price_ETH` | the hour's **close** | **ok, all 193** |
| `outlier_BTC` / `outlier_ETH` | the hour's **high and low** | warn / **error** |

**Closes stayed within 0.1% while wicks went 3.5–4.1% wrong.** That changes
the whole design:

- Entry and exit **signals** read closes (8h/1h close vs lookback and EMA).
  They were never exposed.
- **Stop execution** reads highs and lows. That is the exposed path.
- **ATR** reads highs and lows, so it sizes positions and sets stop distance
  from degraded data. Secondary exposure.

The checklist's first instinct — "block new entries and suspend stop
execution" — was too broad and dangerous in one direction: suspending stops
means not exiting a position that is genuinely running against you.

## 2. How big is the exposure? Measured, not guessed

Engine bars (Alpaca, from `sim_bars`) against Coinbase, **6,163 overlapping
hours / 257 days**:

| | hours | wick >50bp | >100bp | >200bp | worst |
|---|---:|---:|---:|---:|---:|
| BTC | 6,163 | 0.70% | 0.29% | 0.11% | **4.5%** |
| ETH | 6,163 | 0.55% | 0.29% | 0.16% | **9.9%** |

**Phantom stop-through** — the engine's bar goes through a stop that far from
the previous close while the reference feed does not:

| stop distance | BTC events/yr | ETH events/yr |
|---:|---:|---:|
| 1% | 31.3 | 10.0 |
| 2% | 8.5 | 8.5 |
| 3% | 2.8 | 8.5 |
| 5% | 2.8 | 2.8 |
| **7%** | **0.0** | **2.8** |

**The engines stop at 2 ATR, which is currently ≈6.9% (BTC) and ≈7.1% (ETH).**
So real exposure at the live settings is **0/yr on BTC and ~2.8/yr on ETH** —
roughly 1–3% of trades. Real, but small. The rate rises sharply for tighter
stops, which matters if the stop multiplier is ever reduced.

## 3. The rule

> A stop fill executes only if **one** of these holds:
> 1. the **reference feed's** bar for the same hour also went through the stop; or
> 2. the engine's own **close** is beyond the stop (closes are the reliable series); or
> 3. the fill has already been deferred `max_defer` times (default **1**).
>
> Otherwise the fill is held for one hour and re-checked.

Condition 2 is the safety valve. A genuine adverse move shows up in the close;
a phantom shows up only in a wick. So a real move still exits **in the same
hour**, and only a wick-shaped disagreement is delayed.

Condition 3 bounds the delay: at most one hour, then the stop executes whatever
the reference feed says. The reference feed can be the broken one, and this
rule must never be a reason to sit past a stop indefinitely.

**Secondary rule, recommended with it:** while the outlier check is at *error*,
block **new entries**. ATR comes from highs and lows, so degraded bars give a
wrong stop distance and wrong position size. A missed entry costs opportunity;
a mis-sized entry costs money.

## 4. Implementation

`simport.run(..., ref_hours=None, max_defer=1)`. Returns `deferrals`, a log of
every held fill with both feeds' bars.

**Parity verified three ways** — no argument, `ref_hours=None`, and
`ref_hours` set to the engine's own feed (which can never disagree) all give
**$49,810.01 on 332 trades**, identical.

## 5. Tested against the real degraded bars

The worst hour in the window, ETH 2026-12-05 13:00 UTC:

| | high | low | close |
|---|---:|---:|---:|
| engine (Alpaca) | **1,354.67** | 1,243.29 | 1,293.79 |
| reference (Coinbase) | **1,308.46** | 1,240.75 | 1,292.99 |
| gap | **3.53%** | 0.20% | 0.06% |

A synthetic short with its stop at 1,331.57 — above the reference high, below
the engine's:

- engine high goes through; reference high does not; engine close is not beyond
- **rule: DEFERRED.** Today's engine: EXECUTE.
- next hour (14:00): engine high 1,339.60, reference 1,339.70 — both through →
  **EXECUTE**.

**Honest reading of that result:** in the one real instance available, the move
was genuine one hour later, so the rule bought a one-hour delay rather than a
saved trade. The saving case is a phantom wick *not* followed by a real move —
the ~2.8 events/yr measured above. Do not oversell this.

Control: a genuine move where both feeds agree executes immediately
(ETH 2026-04-11 17:00 → EXECUTE). The rule does not block real exits.

## 6. What it costs

- Up to **one hour** of delay on a genuine stop whose move does not show in the
  close. In a fast gap that hour can be expensive.
- A second feed must be live at execution time. Today Coinbase is only read by
  the *health check*, after the fact. Making it a execution dependency adds a
  failure mode: what happens when the reference feed is down? Proposed answer —
  reference unavailable means **condition 1 is simply false**, so the fill
  rests on the close test and the one-hour bound, i.e. it degrades to roughly
  today's behaviour with a one-hour lag.
- More moving parts in the one path that protects capital.

## 7. Recommendation

**Build it for live money; do not apply it to the paper sim now.**

Reasons: the measured exposure at the live stop distance is ~2.8 events/yr, all
on ETH, which is real but not urgent; applying it to the sim mid-run breaks the
frozen-rules property the replay gate exists to prove; and the criteria forbid
rule changes during a run of gains. It belongs in **Gate C**, with the venue,
margin, tax and slippage work, where it can be built against the real
execution path rather than the simulator.

If it is ever applied to the sim, it is a rule change: it needs a written
revision with reason and date, and an anchored walk-forward like every other
change tested this month.

## Reproduce

`scripts/apex/feed_divergence.py` (the exposure measurement) and
`scripts/apex/test_confirm.py` (the Dec 5-6 test). Both read the sim's Alpaca
bars from a saved query result and Coinbase bars from
`fetch_coinbase_hourly.py`; paths are at the top of each.
