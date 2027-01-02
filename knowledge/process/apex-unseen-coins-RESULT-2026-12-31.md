# Unseen-coins test: result (2026-12-31)

Pre-registered in `apex-unseen-coins-PREREGISTRATION.md`, commit 0d06e8d, before any result existed.

## Verdict: INCONCLUSIVE

| | needed to pass | got |
|---|---:|---:|
| Sharpe | 0.60 | **0.45** |
| coins net positive | 18 of 30 | **19 of 30** |
| bootstrap 5th percentile above zero | yes | **no** (-5.7%/yr; 79% of resamples positive) |

+5.8% a year, max drawdown -28.6%, 6,936 trades. Fee 0.10% a side, 0.10% slippage a fill, 10%/yr funding.

## Detail (cannot change the verdict)

| | Sharpe | per year | max drawdown | coins positive |
|---|---:|---:|---:|---:|
| 30 unseen coins | 0.45 | +5.8% | -28.6% | 19/30 |
| 8h engine alone | 0.63 | +8.7% | -24.8% | 24/30 |
| 1h engine alone | 0.23 | +2.5% | -32.3% | 13/30 |
| simulator costs | 0.64 | +9.0% | -25.0% | 23/30 |
| buying and holding the 30 | -0.25 | -34.1% | -88.3% | 1/30 |
| BTC+ETH, same rules and costs | 0.89 | +21.5% | -24.2% | 2/2 |
| BTC+ETH, Mar 2018 to Jun 2021 | 1.92 | +80.6% | -21.5% | 2/2 |

By year: 2021 (part) -1.6%, 2022 -3.1%, 2023 +24.0%, 2024 +24.8%, 2025 -9.9%, 2026 0.0%.
Alpha against the basket +8.2%/yr, t = 1.29, not significant.

The real three-engine setup at Coinbase's 0.10% fee: +35.8% with perfect fills, +31.5% with 0.10% slippage, +24.6% with 0.25%.

## Reading it
1. The rules did not fall apart: they made a little while the basket lost 88% at worst. That is some support for a real trend effect.
2. They earned far less than on BTC and ETH. Either those two trend better, or choosing them (and the rules) with hindsight
   flattered the result. This test cannot separate the two.
3. 2025 and 2026 were weak on these coins, while BTC/ETH did well.
4. The 1h engine is the weak half and the most hurt by costs. Noticed after the fact, so it is a hypothesis, NOT a reason to drop it.
5. Mar 2018 to Jun 2021 is strong, but whoever designed the rules may have seen that period. It is not clean evidence.

Coins move together, so this is far fewer than 30 independent tests. Do not re-run with new pass marks.
