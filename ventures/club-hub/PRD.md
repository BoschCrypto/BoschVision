# Club Hub — Product Requirements

A de-branded, remixable junior tennis program platform for private clubs.
Derived from the Tokeneke Tennis Hub build (tokenekejuniors.world).

---

## 0. The finding that drives this document

The existing Tokeneke build **cannot be remixed as-is.** It isn't a product with a
club's data in it; it's a bespoke app with one club's *events* compiled into the
schema and the file tree.

Evidence from the live codebase (`0f9d1947-717a-47f0-b6a8-fc5f10df3996`):

| Problem | Evidence | Consequence |
|---|---|---|
| Events are tables, not rows | `august_camp_signups`, `gobs_day_signups`, `junior_davies_cup_signups`, `parent_child_tournament_signups` | Every new event at every club = new table + migration + new code |
| Events are also files | `src/lib/august-camp.ts`, `gobs-day.functions.ts`, `davis-cup.functions.ts`, `routes/parents.august-camp.tsx` | A module named after a month. Next August it's wrong. |
| No tenant concept | No `clubs` table, no `club_id` on any row | Tokeneke is implicit everywhere |
| League is hardcoded | `src/lib/fcjtl/`, `src/lib/fsl/` with local `storage.ts` | Standings aren't data, they're source code |
| Payments aren't payments | `payment` is a free-text `string` column on `camp_attendance_overrides` | No money actually moves; it's a manual note field |

What **is** genuinely good and should be carried forward conceptually:

- `user_roles` + `has_role()` RBAC with `admin | coach | user` — clean, keep the pattern.
- The attendance model (`camp_attendance_marks` / `_notes` / `_overrides`, keyed by
  `week + bucket + row_key` with `updated_by`). This survived a real
  "marks disappear after refresh" bug fix and handles roster drift — campers added
  mid-week, name corrections, soft deletes. This is the most valuable engineering
  in the whole build and the hardest thing for a competitor to copy.

**Decision: rebuild from a clean schema. Do not clone.** This is also the clean answer
to the IP question — a new codebase built on a generic event model is demonstrably not
Tokeneke's property.

---

## 1. App summary

Club Hub is the operating system for a private club's junior tennis program:
registration, rosters, ladders, league standings, attendance, and parent
communication — on a club-branded public site.

One codebase. Each club gets its own deployment, domain, and theme config.
Remix-to-live target: **under one day.**

## 2. Target users

| Role | Who | What they need |
|---|---|---|
| **Director of Racquets** (buyer) | Runs the program, holds the budget | Sign-ups out of their inbox; a roster that isn't a spreadsheet |
| **Coach / Pro** | Runs sessions on court | Attendance on a phone, mid-week roster edits, printable sheet |
| **Parent** | Pays, registers, drives | Register a child in under 2 minutes on a phone, no account |
| **Player / Junior** | Plays | See the ladder and standings |

Design for the parent on a phone in a parking lot. That's the real load-bearing case.

## 3. MVP scope

**In:**
1. Branded public homepage — season status, next event, standings snapshot
2. Programs & registration — any event type, no code change
3. Parent hub — register, view confirmations, no login required
4. Coach attendance — mobile-first, offline-tolerant, PDF export
5. Roster management
6. Junior ladder with rank movement
7. League standings + schedule
8. Admin console — theme, programs, roles

**Out of MVP (deliberately):**
- Real Stripe money movement (phase 2 — see §8)
- Court booking / lesson scheduling (different product, don't get dragged in)
- Member accounts and SSO against the club's member system
- Native mobile app

## 4. Data model

The whole bet is here. Generic entities, not named events.

```
clubs
  id, name, short_name, slug, crest_url, primary_color, accent_color,
  font_heading, font_body, timezone, contact_email, active_season_id

seasons
  id, club_id, name, starts_on, ends_on, is_active

programs                      -- replaces august_camp / gobs_day / davis_cup / etc
  id, club_id, season_id, name, slug, kind, description,
  starts_on, ends_on, registration_opens_at, registration_closes_at,
  capacity, price_cents, age_groups[], session_slots[], days_of_week[],
  requires_payment, is_published, sort_order
  -- kind: camp | clinic | tournament | league | event | lesson_block

registrations                 -- ONE table for every sign-up, ever
  id, club_id, program_id, created_at, updated_at,
  participant_name, participant_dob, age_group, gender,
  guardian_name, guardian_email, guardian_phone,
  selected_days[], session_slot, session_hours,
  status,                     -- pending | confirmed | waitlisted | cancelled
  payment_status,             -- unpaid | paid | comped | refunded
  payment_ref, amount_cents, notes, source

players                       -- the roster
  id, club_id, first_name, last_name, dob, age_group, gender,
  guardian_email, ladder_rank, ladder_rank_prev, is_active, notes

attendance_marks              -- carry the Tokeneke design forward
  id, club_id, program_id, session_date, roster_key,
  mark,                       -- present | absent | late | excused
  updated_by, updated_at

attendance_roster_overrides   -- mid-week adds, corrections, soft deletes
  id, club_id, program_id, session_date_bucket, roster_key,
  first_name, last_name, is_custom, deleted, sort_order,
  source_player_id, updated_by, updated_at

attendance_notes
  id, club_id, program_id, session_bucket, roster_key, notes, updated_by

leagues
  id, club_id, season_id, name, short_name, division, external_url

league_fixtures
  id, league_id, play_date, opponent, home_away, location,
  is_bye, points_scored, points_against, status, notes

ladder_matches
  id, club_id, winner_id, loser_id, score, played_on,
  rank_before_winner, rank_after_winner, recorded_by

user_roles                    -- keep the existing pattern verbatim
  id, club_id, user_id, role   -- admin | coach | user
```

**Rules:**
- Every table carries `club_id` from day one, even in single-tenant deployments.
  This is the single change that makes the multi-tenant migration at club #4 cheap
  instead of a rewrite.
- RLS on every table. Public read only where `is_published`. Writes require a role.
- Registration submission is a server function, never a direct client insert.

## 5. Theme config

One file, `src/config/club.ts`, is the entire club identity:

```ts
export const CLUB = {
  name: "Tokeneke Club",
  shortName: "Tokeneke",
  crest: "/crest.png",
  colors: { primary: "#1B2F5E", accent: "#C06A3E", surface: "#FAF8F4" },
  fonts: { heading: "Canela, Georgia, serif", body: "Inter, system-ui" },
  contactEmail: "tennis@example.com",
  modules: {
    league: true, ladder: true, camps: true,
    tournaments: true, attendance: true, showcase: false,
  },
} as const;
```

Colors resolve to CSS custom properties on `:root`. No hex codes anywhere in
components. `modules` flags drive nav and routing — a club that doesn't run a
ladder never sees the tab.

**Remix checklist (target: under a day):** swap `club.ts`, drop in the crest,
point at a new Supabase project, seed programs, connect the domain.

## 6. Pages

| Route | Access | Purpose |
|---|---|---|
| `/` | Public | Hero with season status, next event, standings snapshot |
| `/programs` | Public | All published programs, filter by age group |
| `/programs/$slug` | Public | Detail + registration form |
| `/register/confirm/$id` | Public (token) | Confirmation, add to calendar |
| `/ladder` | Public | Junior ladder with movement arrows |
| `/league` | Public | Standings, schedule, results |
| `/league/rules` | Public | Static content, admin-editable |
| `/contacts` | Public | Staff directory |
| `/parents` | Public | Hub: open registrations, what my child is in |
| `/coach` | Coach+ | Today's sessions |
| `/coach/attendance/$programId` | Coach+ | The money screen — see §7 |
| `/coach/roster` | Coach+ | Roster CRUD, ladder reorder |
| `/coach/registrations` | Coach+ | Table, filters, CSV export |
| `/admin` | Admin | Programs, seasons, theme, users |

## 7. The attendance screen

This is what makes a Director of Racquets switch. Requirements:

- Mobile-first. Thumb-reachable marks. Works one-handed, outdoors, in sun.
- Tap cycles `— → present → absent → late`. No dropdowns.
- **Optimistic local write, then sync.** The original bug was marks vanishing on
  refresh; the fix must be structural: write local, queue, reconcile by
  `(program_id, session_date, roster_key)` with last-write-wins on `updated_at`.
- Add a walk-up camper inline without leaving the screen.
- Soft-delete a row, never hard delete — parents dispute attendance.
- Export the week to PDF, club crest in the header, in landscape.
- Show `updated_by` so two coaches marking the same session can see each other.

## 8. Payments — phased

**Phase 1 (MVP):** `payment_status` enum, manually set by staff, with a CSV export
the club's bookkeeper can reconcile. This matches how these clubs already work —
most bill to the member account, not a card.

**Phase 2:** Stripe Connect, funds settle **directly to the club's account.**
You never hold a balance, never touch PCI scope, never become a money transmitter.
Charge the club a flat platform fee; do not take a percentage of their revenue —
percentage pricing invites board scrutiny that flat SaaS pricing never attracts.

## 9. Design direction

Carry the Tokeneke aesthetic — it's the reason this sells. Private clubs want to
look like private clubs, and every competitor looks like a youth sports app.

- **Editorial, not SaaS.** Serif display headings, generous whitespace, thin rules.
- Deep club navy + warm cream + a single accent. Crest top-left, always.
- Full-bleed photo hero with a dark scrim, centered serif headline.
- Data in bordered cards on cream, not shadowed widgets on grey.
- Zero gradients, zero glassmorphism, zero emoji.
- shadcn/ui as the base, restyled hard — the default shadcn look reads "AI-generated"
  and these buyers notice.

## 10. Build order

1. Scaffold + `club.ts` + theme tokens + nav driven by module flags
2. Public homepage with hardcoded sample data — get the look right first
3. Supabase schema + RLS (**plan mode**, review SQL before applying)
4. Programs list + detail + registration form + confirmation
5. Auth + roles + coach shell
6. Attendance screen + offline sync + PDF export
7. Roster + ladder
8. League standings + schedule
9. Admin console
10. Seed script + remix documentation

Steps 1–4 are a sellable demo on their own. Get there first, start selling, build
5–10 against a signed club.

---

## 11. The Lovable build prompt

> Build the frontend shell of **Club Hub**, a junior tennis program platform for
> private clubs. This is step 1 of a multi-step build — **build the frontend only.
> Do not create any database tables, Supabase schema, or authentication yet.**
> Use hardcoded sample data for everything.
>
> **Stack:** TanStack Start, TypeScript, Tailwind, shadcn/ui.
>
> **Create `src/config/club.ts`** exporting a single `CLUB` object with: `name`,
> `shortName`, `crest`, `colors` (`primary`, `accent`, `surface`), `fonts`
> (`heading`, `body`), `contactEmail`, and a `modules` object of booleans
> (`league`, `ladder`, `camps`, `tournaments`, `attendance`, `showcase`).
> Seed it with: name "Westfield Racquet Club", primary `#1B2F5E`,
> accent `#C06A3E`, surface `#FAF8F4`, heading font Georgia serif, body font Inter,
> all modules true except `showcase`.
>
> **Critical:** every color in the app must come from CSS custom properties defined
> on `:root` from `CLUB.colors`. No hardcoded hex values in any component. The nav
> must render only the links whose `CLUB.modules` flag is true. Changing `club.ts`
> alone must completely re-skin the app.
>
> **Design direction — this matters more than the features.** Editorial private-club
> aesthetic, not a SaaS dashboard. Serif display headings in navy, generous
> whitespace, thin hairline rules, cream background. Data sits in bordered cards on
> cream, never shadowed widgets on grey. No gradients, no glassmorphism, no emoji,
> no rounded-pill buttons. Think a members' annual report, not a sports app.
> Restyle the shadcn defaults significantly — do not leave them looking stock.
>
> **Build these pages:**
> - `/` — full-bleed photo hero with a dark scrim and a centered serif headline
>   showing season status ("2027 Season Opens June 15"). Below: a "Season at a
>   Glance" card with a simple bar chart of league points by week, a "Next Up" card,
>   and three program cards.
> - `/programs` — grid of program cards with age-group filter chips.
> - `/programs/$slug` — program detail with a registration form: participant name,
>   date of birth, age group, guardian name, email, phone, day multi-select,
>   session slot, notes. Mobile-first, large touch targets. On submit just show a
>   success state.
> - `/ladder` — ranked table of junior players with up/down movement arrows.
> - `/league` — standings table plus a season schedule with dates, opponents,
>   home/away, and points.
> - `/parents` — hub listing currently open registrations.
> - `/coach/attendance` — **the most important screen.** A mobile-first attendance
>   grid: campers down the left, days across the top. Tapping a cell cycles through
>   blank → present → absent → late with clear color coding. Thumb-reachable, works
>   one-handed. An "Add camper" button appends a row inline. A "Export PDF" button
>   (non-functional for now). Must be genuinely usable on a phone held in one hand
>   outdoors — this is the screen that sells the product.
>
> Responsive down to 375px with no horizontal scroll. Use realistic sample data
> throughout — real-sounding junior names, real dates in summer 2027.

### Follow-up prompts, in order

2. "Now add the Supabase schema. **Use plan mode and show me the SQL before applying
   it.** Tables: clubs, seasons, programs, registrations, players, attendance_marks,
   attendance_roster_overrides, attendance_notes, leagues, league_fixtures,
   ladder_matches, user_roles. Every table must have a `club_id` column. Enable RLS
   on all of them. Explain each policy before you create it. Do not change any
   existing frontend file."

3. "Wire the registration form on `/programs/$slug` to insert into `registrations`
   through a server function — never a direct client insert. Validate server-side.
   On success redirect to a confirmation page. Don't change the design."

4. "Add Supabase auth with a `user_roles` table and a `has_role()` security-definer
   function, roles `admin | coach | user`. Protect `/coach/*` and `/admin/*`.
   Parents must NOT need an account to register. Don't touch the public pages."

5. "Make the attendance screen write-safe: optimistic local update, queued sync,
   reconcile on `(program_id, session_date, roster_key)` with last-write-wins on
   `updated_at`. Marks must survive a refresh and a lost connection. Show
   `updated_by` on each cell. Soft-delete roster rows, never hard delete."

6. "Add PDF export to the attendance screen — landscape, club crest in the header
   from `CLUB.crest`, one week per page."

7. "Build `/admin`: CRUD for programs and seasons, a registrations table with
   filters and CSV export, and user role management. Admin only."

---

## 12. Risk register

| Risk | Mitigation |
|---|---|
| **IP / conflict with Tokeneke** | Clean-room rebuild on a generic schema. Have the conversation with Tokeneke before the first outside sale; offer them flagship-reference status. Highest-severity item — handle first. |
| Becoming an agency | One codebase. Config, not forks. Custom work priced to discourage. |
| Holding customer money | Stripe Connect, club-direct settlement, flat fee not percentage. |
| Seasonality (summer-loaded) | Bill annually up front. Add platform tennis + pickleball — year-round and every one of these clubs is building courts. |
| One bug hits all clubs (post-consolidation) | Staged rollout, club #1 as canary, before multi-tenant migration. |
| Board-cycle miss | Clubs set next-season budgets Jan–Feb. Sell into that window or wait a year. |
