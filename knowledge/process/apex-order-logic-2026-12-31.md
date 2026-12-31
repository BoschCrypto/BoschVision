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
    python3 scripts/apex/sabotage_apex_exec.py                     # the 26 breakages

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
