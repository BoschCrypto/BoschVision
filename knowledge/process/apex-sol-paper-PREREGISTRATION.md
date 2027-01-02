# SOL paper test: locked setup

Committed 2026-12-31, before the test period begins. Waldo approved adding SOL **on paper only**.

- **Start:** 2027-01-01 00:30 UTC. Prices: Coinbase SOL-USD hourly. $10,000 on paper.
- **Rules:** both engines exactly as in the unseen-coins test, half the capital each, 2% risk, 3x cap. No changes, ever.
- **Costs:** 0.10% fee a side, 0.10% slippage a fill, 10%/yr funding. Contract rounding is not modelled.
- **How:** `python3 scripts/apex/sol_paper.py` replays the period from public prices. Nothing runs in between.
- **Real orders:** `sol_8h_ls` and `sol_1h_long` are `paper_only`; the order code refuses to open them.

## When it is judged
Looks are allowed at any time; **decisions are not made before 2027-07-01**, and the full judgement is on **2028-01-01**.
SOL may be *discussed* for real money only if, over the full year, it is net positive AND its maximum drawdown is no worse than -35%.
That is a minimum, not proof: one year cannot confirm an edge. BTC and ETH going live does not bring SOL with them.

## Known beforehand
SOL was picked after seeing its backtest (about +20%/yr, of which 2023 alone was +128%). That is exactly why only data after
the start date counts.
