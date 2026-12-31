# DRAFT — Amendment 1 to the Apex go-live criteria

**Drafted 2026-12-24 by Claude, at Waldo's request. UNSIGNED. Nothing is
authorised by this document and no money moves on it.**

Proposed amendment to `apex-go-live-criteria.md`, signed 2026-12-13.

---

## READ THIS BEFORE ANYTHING ELSE

The document this amends contains the following rule:

> "These criteria may be revised, but only in writing, with the reason and the
> date, and **never during or immediately after a run of wins or losses.**
> A criterion loosened the week it is about to be breached is not a criterion."

**This amendment is being written during a run of gains.** The simulator is at
+13.4% with two winning open positions. **This is the exact condition the rule
forbids, and this amendment does genuinely loosen a gate** — Gate A currently
says *"No real money goes into this system until Gate A is met,"* and this
permits money to move before it is.

That is not a technicality to be argued away. The framing "it's only
measurement, not really funding the system" is precisely the reasoning a
motivated person uses, and it should be distrusted on principle.

**Three things argue for adopting it anyway. Weigh them yourself.**

1. **It creates a new way for the system to fail.** The criteria already say
   that if measured slippage exceeds 0.25% per fill, the planning band falls
   below +22%/yr and the document reopens. Today that test cannot be run,
   because there are zero real fills. This amendment makes a *disqualifying*
   measurement possible. In effect it raises the bar rather than lowering it.
2. **It was proposed by the review**, which was run against the signed document
   on 2026-12-24, not invented at the moment of wanting to trade.
3. **It is capped in dollars and cannot become a position.**

**The argument against:** the rule exists because people are worst at judging
their own criteria exactly when things are going well, and that is now. If
this is adopted, it should be adopted knowing that, not by deciding the rule
does not apply.

---

## 1. WHAT THIS AMENDMENT CHANGES

It adds a **capped execution-measurement budget**, separate from and prior to
the strategy allocation.

**Permitted:** up to **$600** may be funded to a futures venue for the sole
purpose of measuring real execution — fills, slippage, commissions, funding,
and venue behaviour — before Gate B, C or D is met.

**Explicitly NOT permitted by this amendment:**

- Any position taken because the strategy signalled it.
- Any position sized by the strategy's rules.
- Converting this budget, or anything it earns, into a strategy allocation.
  If Phase 2 ever happens it is funded separately, from taxable surplus, at
  the sizing floor, under the unamended capital rule.
- Any waiver of Gate B, C or D. This is the **means of satisfying** Gate C's
  five-fill requirement, not an exemption from it.
- Any change to the paper simulator, which keeps running on frozen rules.

**Treat the full $600 as spent.** Expected cost is $20–50; the rest is
variance. If it is all lost, nothing about Waldo's life changes — that is the
test for whether this money qualifies.

**Stop trigger:** if cumulative loss reaches **$150**, stop and reassess. Losing
3× the expected cost means an assumption is wrong, and that is itself the
finding — not a reason to keep going.

## 2. PREREQUISITES — all must be true before a dollar moves

- [ ] *(2026-12-31: Waldo reports approval and the app offers futures once funded, but order previews were still refused at a $0 balance.)*
      **Coinbase futures approval confirmed.** US futures need approval beyond
      spot. Checked 2026-12-24: the account's futures balance summary did not
      return, which means unknown, not zero. Balance is $0.00.
- [x] *(Waldo, 2026-12-31: "I have the tax stuff sorted out". Taken on his word; the answer itself is not recorded here.)*
      **Tax treatment verified with a professional.** Section 1256 vs ordinary
      is unsettled. This happens *before* the trades, not after — otherwise it
      is learned from a tax form in April.
- [x] *(Waldo, 2026-12-31: confirmed that the $7,065 is in a government money market fund.)*
      **Emergency fund vehicle confirmed.** Reported ready 2026-12-13. The gate
      names **$7,065 in a government money market fund** — not a sweep, not
      equities. Confirm the vehicle, not just the amount.

## 3. GATE A ITEMS — recorded as Waldo has decided them

| item | status | recorded |
|---|---|---|
| Emergency fund $7,065 | **ready**; government money market fund, confirmed by Waldo | 2026-12-31 |
| 2026 Roth, $7,500 room | **deferred by his decision** | 2026-12-13 |
| Schwab balance | **waived by his decision** | 2026-12-24 |

Two notes, neither an argument:

**The Roth.** The gate's wording is "funded, **or the deadline consciously
allowed to pass in writing**." *Deferred* and *allowed to lapse* are different
things and the gate treats them differently. Deadline **2027-04-15**. Tick one:

- [ ] Deferred — a decision to fund it or not will be made before 2027-04-15.
- [ ] Consciously allowed to pass. Recorded cost: ~$128,582 at 65 in today's
      dollars at 7% real, unrecoverable.

**Schwab.** Declined on 2026-12-24. Consequence, recorded so it is a decision
and not an omission: **the 10%-of-TOTAL concentration cap cannot be checked by
anyone, including Claude.** Position size is therefore Waldo's judgement alone,
unverified against his own limit.

## 4. WHAT THIS BUYS

| open item | closed by Phase 1 |
|---|---|
| Gate C — slippage on 5 real fills | **yes, directly** |
| 3b — the carry sign | **yes**, with a real funding statement |
| 3a — the 30-trade gate | **replaced** by the three measurements |
| 3e — degraded-feed rule | gets a real execution path to build against |

**What it does not buy: any evidence about the edge.** Five deliberate round
trips are not a test of the strategy. If they are profitable, that is noise,
and reporting them as anything else is a breach of this amendment.

## 5. WHAT WOULD DISQUALIFY THE SYSTEM

Written now, before the measurement, so it cannot be argued with afterwards:

- Measured slippage **> 0.25% per fill** → planning band falls below +22%/yr,
  and `apex-go-live-criteria.md` reopens in full.
- Stop fills materially worse than the stop price on anything but a gap → the
  backtest's central fill assumption is wrong and every return figure in this
  project is overstated.
- Funding charged to shorts when the model says received, or vice versa, by
  more than the modelled 10%/yr → the cost model is wrong in a way that
  changes the planning band.
- Venue behaviour that makes systematic execution impractical — rejections,
  outages, automation not permitted, or eligibility refused.

**Any of these is a successful outcome of Phase 1.** It is cheaper to learn
them for $600 than for $5,000.

## 6. UNCHANGED

Every other gate, kill criterion and dollar figure in
`apex-go-live-criteria.md` stands exactly as signed. The $5,000 minimum
allocation, the six kill criteria, the capital rule, Gates B, C and D: all
unchanged. This amendment adds a capped carve-out and changes nothing else.

Standing constraints unchanged: **no order is placed without Waldo's explicit
real-time approval of that specific order**, and Claude has no Kraken access
and would place nothing on Coinbase without preview-then-approve, one order at
a time.

---

## SIGN-OFF

This is a draft. It takes effect only when signed and dated below, and only
after the Section 2 prerequisites are ticked.

By signing, Waldo records that he has read Section 1 — including that this
amendment loosens a gate during a run of gains, which the document he signed on
2026-12-13 tells him not to do — and is doing it anyway, with reasons.

**Amendment 1 adopted by:** ________________  date ________

Prerequisites confirmed complete: ________________  date ________
