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
