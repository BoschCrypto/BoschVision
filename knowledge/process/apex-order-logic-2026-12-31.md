# Apex order logic: what exists and what does not (2026-12-31)

`hf_trading_bot/apex_exec/`. Venue-neutral, **connected to nothing**: no exchange adapter, no credentials, no money.
The paper simulator is untouched.

## Found while building
**The simulator holds opposite BTC positions; an exchange cannot.** Both closed trades were BTC longs opened while the 8h engine
was short BTC. An exchange nets them. Positions are therefore tracked per engine from their own fills, compared with the
exchange as a net, and stops cannot be "reduce only".

## How it stays safe
Orders are recorded before they are sent, under an id derived from the signal, and only ever resent under that id. Stops rest at
the exchange. Exits go out while the stop is still there. `tick()` returns False whenever anything is unconfirmed, meaning "run me
again within a minute". A mismatch blocks new trades and alerts; it is never traded away. -25% halves risk until a new high,
-35% closes everything until `resume()`.

## Tests
56 scripted failure tests; random runs mixing refusals, lost, late and invisible replies, partial fills, outages, crashes and price
jumps; and 26 deliberate breakages, each of which the scripted or random tests must catch. The wider random search found one serious bug:
an accepted order the exchange briefly denied knowing was written off, leaving a position with no stop. Fixed.

    pytest tests/test_apex_exec.py tests/test_apex_exec_fuzz.py
    APEX_FUZZ_SEEDS=5000 pytest tests/test_apex_exec_fuzz.py      # wider search
    python3 scripts/apex/sabotage_apex_exec.py                     # the 62 breakages

## Not proven, and not built
- Tested against a fake exchange written by the same author. A real one will misbehave in ways not imagined here.
- Relies on the exchange accepting a client id at most once, and showing an accepted order within 2 minutes (a longer delay
  recovers, but the position has no confirmed stop until then). Both must be verified on the real venue.
- **A gap remains between an entry filling and its stop landing.** If the program dies in between, the position is bare until the next run.
  An entry with an attached stop closes it, if the venue offers one. A stop also cannot guarantee its price in a gap.
- Still to build: the exchange adapter (tick sizes, contract sizes, margin), a scheduler that honours the one-minute retry, live
  signals, phone alerts and kill button, the 30-day shadow run.

## Added later the same day: live signals
`signals.py` turns hourly prices into the frozen rules' signals, and `run_once()` joins it to the order logic. On real prices all
five engines matched the simulator trade for trade, exit prices included (80 trades). Bad, missing or stale prices give no signals
but stops are still maintained. SOL is `paper_only`: the order code refuses to open it. Still no exchange connection.

## Added 2026-12-31: phone alerts, kill switch and clock
`phone.py` and `runner.py`, over ntfy (free app, no account). The runner looks for commands every 15 seconds, trades 90 seconds
after each quarter hour, and retries within a minute when unsure.
- **Kill:** type `kill`, or tap Close everything and then YES. "Everything is closed" is sent only after the exchange itself shows
  nothing left. It stays off; the phone cannot turn it back on.
- **Silence alarm:** a message set 40 minutes ahead and pushed back by each healthy run, so it arrives only if the engine dies.
- **Cannot hear the phone for 30 minutes:** no new trades.
- Messages are held back to stay within ntfy.sh's 250 a day, about 96 of which go to the silence alarm.

Tested over HTTP with a stand-in, and once end to end against the real ntfy server software (docs of 2026-12-30) run locally.
**Tested on Waldo's iPhone over the public ntfy.sh, 2026-12-31 (test messages only, no engine):** Status, Close everything and YES
all came back. Waldo confirmed at about 2 AM ET that the lock-screen alert
works. One night's test: repeat it during the shadow run, since ntfy says iPhones can stop receiving alerts. ntfy documents that its iPhone app sometimes stops receiving alerts, so the
exchange's own app stays the backup for closing positions. Messages pass through ntfy.sh unencrypted to its operator; the random topic
names are the only lock. If the engine's computer is down, the kill switch is too: stops at the exchange still work.

    python -m hf_trading_bot.apex_exec.phone setup    then    ... phone test

### Found in the live test
ntfy.sh's free limit of 250 messages a day is counted per internet address. This cloud session shares its address with strangers who
had used it up, so replies were refused (HTTP 429, code 42908) while commands could still be read. Changes:
- Sending refused for 30 minutes now also pauses new trades (before, only a failure to *read* commands did).
- Unanswered button presses are kept and answered within about a minute of sending working again; repeated taps get one answer.
- "Everything is closed" is retried every minute instead of at the next quarter hour.
**Before real money:** run the engine from its own internet address or with a paid ntfy plan, never from a shared one.

## Added 2026-12-31: read-only Coinbase connection
`coinbase_read.py` uses only public market data: no key, no login, no order code. Signals come from Coinbase **spot** hourly bars; the
contract checked is the perpetual-style future (`BIP-20DEC30-CDE` 0.01 BTC, `ETP-20DEC30-CDE` 0.1 ETH). The feed refuses to give
signals if the contract size or price step changed, the market is closed, the order book is over 5 minutes old, futures and spot differ
by more than 2%, or history is incomplete. A wide spread never blocks, because it must not block an exit.

    python -m hf_trading_bot.apex_exec.coinbase_read

**Bug this found:** stops were not rounded to the contract's price step ($5 BTC, $0.50 ETH). Coinbase would be expected to refuse them, and
after three refusals the engine closes the position: safe, but every trade would have been lost. Fixed; the test exchange now refuses such prices.

Read once at 07:00 UTC: spread 0.010% BTC and 0.030% ETH; funding +7%/yr BTC, +12%/yr ETH (longs pay); overnight margin long / short
21% / 26% BTC, 24% / 30% ETH. One moment, not an average. The paper simulator uses Alpaca prices, so its trades will differ slightly.
**Still missing:** the order half (needs approval and a key) and the no-money trial runner.

## Added 2026-12-31: the no-money trial
`paper.py` (pretend exchange) and `trial.py`, packaged for Windows by `scripts/apex/make_trial_zip.py`. Pretend $10,000. Market orders walk
Coinbase's live order book, stops are checked against one-minute prices (also for the time the computer was off) and fill 0.05% worse
than their trigger, 0.10% fee per fill, hourly funding at Coinbase's rate, and overnight margin is enforced. BTC and ETH only.
Simplifications: no delay between signal and fill, no partial fills, and funding missed while switched off uses the current rate.
The zip holds the phone topics, which act as passwords: never commit it.

Rehearsed from the zip on Python 3.11 with live Coinbase prices and a local ntfy server: practice trades, kill, stop, report, resume.
**Not tested: Windows itself, and therefore the .bat files.**

Coinbase account check the same day: an order *preview* for one BTC contract was refused, "US futures trading is not enabled for this
account". Balance $0. Also to settle when building the order half: the connector lists stop-*limit* and bracket orders for futures, no plain
stop-market, while the order logic assumes a stop that always fills once triggered.

## Added 2026-12-31: the order half, and stops that do not fill
`coinbase_orders.py` sends, reads and cancels futures orders. **It has never spoken to Coinbase.** It was written from their API reference
and tested against `tests/fake_coinbase.py`, a pretend server that behaves as that reference describes. Nothing else imports it.
Two locks: it refuses to send unless created with `armed=True`, and entries above a dollar limit are refused (exits and stops never are).
Needs `pip install .[apex-live]`; the key is read from a file on the server and is never printed.

### The stop problem
Coinbase offers no stop-market order for these futures, only stop-limit: once triggered it fills only up to a limit price. If the price
jumps past the limit, the position is open and unprotected while the order still says OPEN. Two measures:
1. The limit sits 5% beyond the trigger (3%, then 1.5%, if Coinbase's price band refuses; the engine remembers which one worked).
2. The engine looks every minute, not only every quarter hour, while a position is open. A stop that went off without filling is cancelled,
   and only when it is confirmed gone is the rest closed at market. Phone alert: "Stop did not fill completely".

How often it could matter: Binance spot one-minute candles on the 40 wildest days per coin, 2021 to November 2026. Minutes that moved
more than 5% from their open: 13 for BTC (worst 8.8%), 35 for ETH (worst 12.4%). In such a minute the loss can be larger than planned: nothing
caps it until the market order fills. If the engine's computer is off at that moment, nobody rescues the position.

### Found while building
- A market order still working at the end of a run was looked at a quarter hour later; now within a minute.
- A leftover stop that could not be cancelled after an exit was looked at a quarter hour later; now within a minute. It could have opened
  a position nobody asked for. (Found because a sabotage check was missed.)
- An accepted order whose read-back failed was first reported as "nothing happened". Now "unknown", so it is looked up.

### Only a real test can settle
- whether Coinbase's price band accepts a 5% limit on a stop
- whether a used client id returns the first order or a refusal (the reference mentions both; both are tested)
- whether `trigger_status` says STOP_TRIGGERED as soon as a stop goes off, and whether the triggered part keeps the same order id
- whether the two ways of adding up the balance agree while a position is open (if not, the engine refuses to trade)
- how market orders are treated just before, during and after a closed session

## Added 2026-12-31: what stop-limit orders cost in the five-year backtest
`scripts/apex/stop_limit_backtest.py DATADIR`: 2021-11-10 to 2026-11-10, frozen rules, $10,000, every stop priced from Coinbase one-minute
spot candles. Assumptions were written down before the first run. Baseline reproduces the November result (+35.2% now, +35.1% then).

| stops | fee 0.06%, no slippage | fee 0.10%, slippage 0.10% | worst drop |
|---|---:|---:|---:|
| fill exactly at the trigger (old) | +35.2%/yr | +28.9%/yr | -19.0% / -20.7% |
| normal, 5% limit | +34.6% | +28.6% | -18.8% / -20.9% |
| pessimistic (worst price of the minute), 5% limit | +33.6% | +27.4% | -19.0% / -21.4% |

- With a 5% or 3% limit **no stop got stuck**. With 1.5%, one or two did, in the pessimistic case only.
- Worst fill in the pessimistic case: 2.7% past the trigger (BTC, 2024-12-05).
- So the stop-limit itself cost nothing here; the difference is ordinary slippage.

**Not in this history:** none of the very worst minutes landed on a stop. If one had: BTC (8.8%) about 2.4% of the account on a typical position,
8.9% on the largest; ETH (12.4%) 1.7% and 4.2%. All engines at the largest combined exposure (162% of the account): roughly 15%.
Same history the rules were chosen on, spot prices instead of futures, engine always switched on. The planning numbers (10-20%/yr, -30% to
-40%) stay as they are.

## 2026-12-31 11:29 ET: the no-money trial is running on Waldo's Windows desktop
Python 3.15.3. The practice, phone alerts and the kill button all worked there, so Windows and the .bat files are now tested. Started flat at
$10,000 with no signal on any engine at the 16:00 UTC bar. The simulator still held BTC and ETH shorts opened earlier (seen 2026-12-30), so
the two will differ until those close. Thirty days end on 2027-01-30.

## Added 2026-12-31: `live.py`, the last piece (OFF)
Connects the tested engine, the Coinbase order adapter, live prices and the phone. No key exists, nobody has run it against Coinbase, and it is
left out of the Windows trial package.

- **Rehearsal by default.** `run` reads the real account and opens nothing until `arm`.
- **`check`** reads and *previews* only: clock, key file, key permissions (a key that can move money out is refused), balance, foreign positions, market,
  and whether Coinbase would accept a one-contract order and a stop with room to fill of 5%, 3% or 1.5%. The widest accepted one is used. This may settle the
  price-band question without a real order.
- **`arm`** needs every check to pass, a person at the keyboard, a "yes" to each signed go-live rule (Gates A-D and the money rule), and a typed
  phrase. A changed limit or key switches it off again. It survives a restart, because a server reboot must not leave positions unattended.
- **`disarm`** stops new trades only; open ones stay protected and close by the rules. `kill` also works when the engine is not running.
- **Separate phone names from the trial**, or the trial's heartbeat would hide that the real engine is dead.
- **Deposits and withdrawals**: with nothing open, a balance change over 2% is taken as money moved and the high-water mark moves along. Before
  this, a withdrawal of 35% would have shut the engine down. Rule for Waldo: move money only while nothing is open.

Found while building: the adapter asked for a price before *every* market order, so an exit could have failed because prices were unavailable. Now only
new positions need one.

**Order of events under the signed rules** (this corrects what Claude said on 2026-12-31, "decide on January 30"): 30 closed simulator trades comes
around April 2027; before that, any real order, even one contract, needs Amendment 1 signed and its prerequisites met.
