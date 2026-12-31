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
    python3 scripts/apex/sabotage_apex_exec.py                     # the 38 breakages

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
**Not tested: a real iPhone, or the public ntfy.sh.** ntfy documents that its iPhone app sometimes stops receiving alerts, so the
exchange's own app stays the backup for closing positions. Messages pass through ntfy.sh unencrypted to its operator; the random topic
names are the only lock. If the engine's computer is down, the kill switch is too: stops at the exchange still work.

    python -m hf_trading_bot.apex_exec.phone setup    then    ... phone test
