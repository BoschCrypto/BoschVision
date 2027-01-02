# Apex engines: Monte Carlo (2026-12-31)

Scripts: `scripts/apex/monte_carlo.py` (method and pass marks fixed before the shuffle results) and `monte_carlo_fairness.py` (added afterwards).
Five years to 2026-11-10, Coinbase hourly prices, $10,000, fee 0.10%, slippage 0.10%, funding 10%/yr. Backtest: +28.9%/yr, Sharpe 1.13.

## 1. Range of luck (20,000 paths, 30-day blocks)
| world | losing year | worst 1 in 20 years | loss after 5 years | deepest drop in 5 years: middle / 1 in 20 | touches -35% in 5 years |
|---|---:|---:|---:|---:|---:|
| as backtested | 20% | -16% | 2% | -27% / -42% | 16% |
| planned, 15%/yr | 35% | -25% | 14% | -35% / -56% | 52% |
| no edge | 54% | -35% | 52% | -50% / -73% | 90% |

The engine halves its size at -25% and stops at -35%; the paths ignore that. In the planned world it is a coin flip whether the engine stops
itself at some point within five years.

## 2. The best trades
Best 5 never happen: +12.4%/yr. Best 10 never happen: -0.5%/yr. Entering those same trades late (blocked at the first entry, taken at the next
signal, 1 to 16 hours later) changes nothing: +29.0% and +28.9%. So an outage of hours costs little. **Corrects** the claim made to Waldo
the same day that missing one entry could cost much of a year's return.

## 3. Shuffled histories: is it luck?
Days of the real history in random order: same start and end, same wild days, no trends.
| | real | 500 shuffled: middle | best | p |
|---|---:|---:|---:|---:|
| live lookback, Sharpe | 1.13 | -0.51 | 0.83 | 0.002 |
| best of five lookbacks | 1.13 | -0.33 | 0.94 | 0.002 |

None of 500 matched it. Mark set in advance: below 0.01 = strong.
Fairness check (45 histories each): shuffling makes the engine trade more (about 450 against 332), which explains the losses. Keeping 5-day
stretches together, without costs, shuffled histories average Sharpe 0.09 and the real one is 3.5 standard deviations above (3.4 with costs).

## Reading it
- BTC and ETH really trended, and the rules really caught it. Pure luck on a trendless market is an unlikely explanation.
- It does not say the trends continue.
- Only five lookbacks are corrected for. Coins, engines and entry rule were chosen knowing this history, after many more tries than five. Nothing run on the
  same five years can fix that; the unseen-coins test (inconclusive) and the live record can.
- Edge odds moved from about 60% to about 65%: a judgement, not a calculation.

## Added 2027-01-02: how much can 30 trades tell? (Gate B and kill rule 3)
30 trades drawn at random from the backtest's 338 (fee 0.10%, slippage 0.10%), winners shrunk to get weaker worlds:

| true profit factor | passes Gate B (1.3 or better) | trips kill rule 3 (below 1.0) |
|---|---:|---:|
| 2.0, as backtested | 67% | 23% |
| 1.4, a modest edge | 49% | 37% |
| 1.0, no edge | 30% | 55% |

30 trades are a check for something broken, not a verdict on the edge. Nothing in the signed rules was changed. If Waldo wants to change them: in
writing, with the reason, and not during a run of wins or losses.
