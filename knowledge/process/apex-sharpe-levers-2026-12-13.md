# What would actually raise the Apex Sharpe ratio — 2026-12-13

Waldo asked how else the system could be optimised to increase Sharpe.
Diagnosed first, rather than grid-searching. Baseline on the fresh bars:
**Sharpe 1.40, CAGR +37.2%, max drawdown −19.0%**, 332 trades.

Nothing here was applied. Rules stay frozen to the 2026-12-23 review.

## Lever 1 — diversification is already exhausted

| engine | standalone Sharpe | equity | trades |
|---|---:|---:|---:|
| btc_8h_ls | 1.37 | $52,613 | 92 |
| sysa_1h_long | 1.04 | $42,763 | 138 |
| eth_8h_ls | 1.15 | $40,029 | 102 |
| **portfolio of three** | **1.40** | $50,096 | 332 |

Daily return correlation between the three streams:

| | btc_8h_ls | sysa_1h_long | eth_8h_ls |
|---|---:|---:|---:|
| btc_8h_ls | 1.00 | 0.70 | 0.60 |
| sysa_1h_long | 0.70 | 1.00 | 0.45 |
| eth_8h_ls | 0.60 | 0.45 | 1.00 |

Mean standalone Sharpe 1.18, mean pairwise correlation **0.58**. The
diversification ceiling for three streams at that correlation is **1.39**.
The portfolio achieves **1.40** — it is already capturing essentially all of
the benefit available. There is nothing left in re-weighting the engines.

Worse, the correlation caps what breadth can ever deliver here:

| streams at corr 0.58 | implied Sharpe |
|---:|---:|
| 3 (today) | 1.39 |
| 6 | 1.47 |
| 10 | 1.50 |
| 20 | 1.52 |
| infinite | **~1.55** |

**Adding more crypto engines is close to worthless.** Every extra stream at
0.58 correlation buys a few hundredths. The whole remaining headroom from
breadth is about 0.15 of Sharpe.

## Lever 2 — parameters: nothing left, and it was already settled

Sharpe across the stress grid (the 2026-11-10 note reported CAGR only):

| variant | Sharpe | CAGR | maxDD |
|---|---:|---:|---:|
| **live settings** | **1.40** | +37.2% | −19.0% |
| lookback ×0.67 | 1.06 | +24.3% | −23.8% |
| lookback ×1.33 | 1.16 | +28.1% | −23.9% |
| trend EMA ×0.6 | 1.38 | +36.7% | −20.5% |
| trend EMA ×1.6 | 1.38 | +37.3% | −19.1% |
| stop ×0.75 | 1.37 | **+47.1%** | −23.1% |
| stop ×1.25 | 1.33 | +28.7% | −16.0% |
| stop ×1.5 | 1.33 | +24.3% | −14.5% |
| daily EMA ×0.5 | 1.38 | +37.1% | −17.4% |
| daily EMA ×2 | 1.15 | +26.4% | −19.6% |

**Every variant is equal or worse on Sharpe.** The live settings top the grid.
That matches the anchored walk-forward, which chose ×1.0 in all three folds
and found re-fitting beat leaving parameters alone in only 1 of 3 years.

Note `stop ×0.75`: CAGR jumps to +47.1% at Sharpe 1.37. That is not a better
system, it is a larger one — more return and more drawdown at the same
risk-adjusted quality.

## Lever 3 — sizing is not a Sharpe lever at all

| risk/trade | cap | Sharpe | CAGR | maxDD | ann vol |
|---:|---:|---:|---:|---:|---:|
| 1.0% | 3× | 1.36 | +18.6% | −10.9% | 13.3% |
| **2.0%** | 3× | **1.40** | +37.2% | −19.0% | 25.2% |
| 3.0% | 3× | 1.40 | +53.8% | −25.0% | 35.4% |
| 4.0% | 3× | 1.40 | +67.3% | −30.4% | 44.1% |
| 2.0% | 2× / 5× / 10× | 1.39 | ~+36.7% | ~−18.6% | 25.2% |

Sharpe is **flat at 1.40** from 2% to 4% risk while CAGR nearly doubles and
drawdown doubles with it. Sizing is leverage, not edge. The leverage cap never
binds. (1% is *worse* because contract rounding bites at small size — the same
effect behind the sizing-floor work.)

**"More return" and "better Sharpe" are different asks.** Raising risk/trade
delivers the first and does nothing for the second.

## Lever 4 — costs: the only real one, and it is arithmetic

Modelled: 0.06%/side of notional plus a flat 10%/yr carry. Measured on the
venue (`apex-kraken-us-perps-2026-11-11.md`): Kraken charges **$0.0113 per
contract per side**, about **0.002%** of notional on a 0.01 BTC contract near
$50k — roughly **26× less** than modelled. And per the funding study, carry is
charged to both sides when shorts would be paid it 85% of the time.

| fee %/side | carry %/yr | Sharpe | CAGR | maxDD | equity |
|---:|---:|---:|---:|---:|---:|
| 0.060 | 10.0 | 1.40 | +37.2% | −19.0% | $50,096 |
| 0.060 | 6.4 | 1.45 | +39.0% | −18.3% | $53,519 |
| 0.010 | 10.0 | 1.46 | +39.4% | −18.1% | $54,282 |
| 0.005 | 10.0 | 1.47 | +39.7% | −18.0% | $54,887 |
| 0.005 | 6.4 | 1.54 | +42.2% | −17.2% | $60,095 |
| 0.005 | ~0 | **1.64** | **+45.7%** | −15.8% | $67,959 |

**+0.25 of Sharpe and +36% of final equity, with no rule changed.** The honest
band is **1.54 to 1.64**, since netting carry fully to zero overstates it.

### Why this must not go into the planning band yet

1. **Zero real fills have been measured.** `apex-go-live-criteria.md` Gate C
   requires slippage measured on at least 5 real fills, and reopens the
   document if it exceeds 0.25% per fill. The backtest fills stops *at* the
   stop price unless the bar gaps, which reality will not do.
2. **The 0.06% may be doing useful work as a slippage proxy.** Cutting the fee
   assumption to 0.002% without having measured slippage removes a buffer that
   is currently absorbing an unmeasured cost. The stress tests that gave the
   +22% to +28% planning band exist precisely for this.
3. A change that raises backtest returns is the direction that should attract
   the most suspicion, not the least.

So: real, mechanical, and the largest lever available — but it belongs in the
Dec 23 review as a correctness item, not in the expected-return number.

## What would actually move the needle, and why it is out of reach

The 0.58 correlation is the ceiling. To get Sharpe meaningfully above ~1.55
the system needs return streams that are **uncorrelated with crypto** — trend
on FX, rates, commodities, equity index futures, where cross-correlations run
0.1–0.2 rather than 0.58. Ten such streams at 0.15 correlation would imply
Sharpe near 2.4 on the same per-stream quality.

That is a different venue, different data, and a far larger build. It also
does nothing about the actual blocker, which is capital, not Sharpe.

## The one structural idea still untested

**Trailing stops.** The stops never trail — the live BTC and ETH shorts carry
$1,561 of open profit with stops 65–74% away, protected only by the 8h signal.
Trend systems usually do *worse* with trailing stops because they cut winners
early, and 10 of 332 trades carry 87% of the profit here, so cutting winners
would be expensive. But it has not been measured. It is a rule change, so it
needs the full anchored walk-forward, not a single in-sample run.

## Reproduce

`scripts/apex/diagnose.py` and `scripts/apex/levers.py`.
