# Unseen-coins test: pre-registration

Written and committed BEFORE any strategy result on these coins was computed.
The git history is the proof: this file and `universe.json` are committed
before `run_coins.py` has ever been run on them.

## Question
Do the frozen Apex rules make money on coins they were not designed on?

## Coins
Top 30 by Binance spot USDT volume in Aug-Oct 2021, that were listed by April
2021 (warm-up) and had a perpetual by Oct 2021 (so they could be shorted).
BTC, ETH, stablecoins, fiat and wrapped tokens excluded. Chosen from all 794
USDT pairs Binance ever listed, including dead ones, using only information
available at the start date. List: `scripts/apex/coins/universe.json`.

## Rules (unchanged from the simulator)
Per coin, two engines at half the coin's capital each: the 8h long/short engine
(lookback 90, EMA50, daily EMA20, 2 ATR stop) and the 1h long-only engine
(lookback 48, EMA400, daily EMA50, 3 ATR stop). 2% risk, 3x cap. No refitting.
Contract size is made tiny, so rounding does not affect the result.

## Window and costs
2021-11-10 to 2026-11-30. Fee 0.10% per side (Coinbase's rate for Waldo),
slippage 0.10% per fill, funding 10%/yr on both sides as the simulator charges.
If a coin has a gap of more than 7 days its history ends there and its slot
stays in cash (tickers get reused, e.g. LUNA).

## Primary measure
Portfolio = equal weight across all 30 slots, daily returns.

| verdict | condition |
|---|---|
| **PASS** | Sharpe >= 0.60, AND at least 18 of 30 coins net positive, AND the 5th percentile of a month-block bootstrap of the mean daily return is above zero |
| **FAIL** | Sharpe <= 0.20, OR fewer than 15 of 30 coins net positive |
| **INCONCLUSIVE** | anything else |

## Also reported, cannot change the verdict
Each engine alone; longs vs shorts; by year; simulator costs instead of the
harsher ones; without LUNA; market exposure (alpha against the equal-weight
basket); BTC and ETH on the same data and costs; BTC and ETH from March 2018 to
June 2021, which is before the window tested so far in this project.

## What it cannot show
Coins move together, so 30 coins are far fewer than 30 independent tests, and it
is still the same five calendar years. Real fills remain unmeasured.
