# Task 0033: margin bands and counter offers
Issue: #203 · Branch: `feat/0033-margin-bands-counters` · Phase: v0.2 · Modules: Vecto (`services/`, `api/`, Tender,
TMS Settings), UI (`frontend/`)
Depends on: 0017 (Tender and Dispatch tab), 0018 (currency), 0028 (compliance gate).
Canvas: boards to request in vecto-UI-mockup (see "Boards"); the UI part waits for them.
Parts: 1 bands and counters in the service and tools (no new UI); 2 the bands and the Counter dialog on the Tender and
Dispatch tab, after part 1 is merged and the boards exist.

## Goal
A dispatcher sees at a glance whether each carrier option's margin is healthy, and can record a counter rate on a
tender, seeing the new margin before confirming, without leaving the load. Works from chat too: "Counter Great Plains
at $1,350 on L-13728".

## What exists today (facts)
- **Carrier Options** (`tendering.carrier_options`): per carrier the compliance state, equipment, loads on this lane,
  the last offer on this lane in the load's currency, and `margin` / `margin_pct` at that offer. `margin_at(load,
  offer)` runs `compute_load_totals` on a copy, so options, previews and the load after acceptance agree.
- **Tender** has `status` (Pending, Accepted, Rejected, Expired, Cancelled), `carrier`, `currency`, `offered_rate`,
  `expiry_datetime`, `response_datetime`, `responded_by`, `notes`, `compliance_override_reason`. `track_changes` is on.
- **respond** records accept or reject. Accept runs the compliance gate, then `on_accepted` sets the load's carrier and
  `buy_rate = offered_rate` (unless `rate_override`), moves it to Covered and cancels the other open tenders.
- `vecto.api.load.get` returns the load's tenders (number, carrier, offered rate, status, expiry), no margin.
- **TMS Settings** has no margin settings. The load's own margin (`margin`, `margin_pct`) shows in the load page's
  Totals card without a band.
- No outbound messages to carriers: a tender is recorded in Vecto, and the dispatcher talks to the carrier by phone or
  email.

## Decisions
All answered on 2026-12-22: as proposed.
1. **What a band measures.** **Decided:** margin **percent** of the sell rate, three bands: **Low** (below the low limit),
   **Fair**, **Good** (at or above the good limit). Bands are computed when read, never stored. Tones: Low warning,
   Fair neutral, Good success.
2. **Where limits live.** **Decided:** two Percent fields on TMS Settings, `margin_low_below` (default 10) and
   `margin_good_from` (default 15). Per customer or per lane limits come later (they need rating, #16). A load with no
   sell rate has no band.
3. **Where bands show.** **Decided:** Carrier Options (at the last offer), each tender (at its current rate), and the
   load's Totals card. Not on the Loads list in this brief.
4. **How a counter is kept.** **Decided:** a child table **Tender Counter** on Tender: `rate`, `side` (Carrier or Us),
   `countered_at`, `countered_by`, `notes`. A counter keeps the tender Pending and sets `offered_rate` to the new rate,
   so accepting accepts the latest rate and `on_accepted` needs no change. The first offer is the first row. No new
   tender per counter, no new tender status.
5. **Both directions.** **Decided:** the dispatcher records either the carrier's counter ("they asked $1,450") or ours ("we
   offered $1,350"). Vecto sends nothing to the carrier; outbound tendering is EDI (#43) and the carrier app (#77).
6. **Expiry on a counter.** **Decided:** unchanged unless the counter gives a new expiry.
7. **Low margin doesn't block.** **Decided:** a counter or an accept in the Low band shows a warning in the preview and is
   allowed (as in brief 0032, inform only). A minimum margin that needs approval belongs to transition rules (#6).

## In scope
- Margin band for carrier options, tenders and the load's totals; the two settings.
- Counter on a Pending tender, both directions, preview with the margin and band before and after, then commit.
- The counter history on each tender in `vecto.api.load.get`.

## Out of scope (do NOT build)
- Sending tenders or counters to carriers (email, EDI, portal).
- Per customer, lane or equipment limits; rate sheets and market rates (#16, #81).
- Automatic counters or negotiation by the assistant.
- Approval for low margins (#6).

## Design
### Part 1: service and tools
- **DocType changes:**
  - TMS Settings: `margin_low_below` and `margin_good_from` (Percent), defaults 10 and 15; validate low ≤ good.
  - Tender Counter (child table of Tender, module Vecto, `istable`): `rate` (Currency, `currency` from the parent),
    `side` (Select: Carrier, Us), `countered_at` (Datetime), `countered_by` (Link User), `notes` (Small Text).
  - Tender: `counters` (Table Tender Counter).
- **Service `vecto/services/margin.py`:** `band(margin_pct, has_sell) -> "low" | "fair" | "good" | None`, reading the
  limits from TMS Settings once per call.
- **`tendering.counter(tender, rate, side, notes=None, expiry=None, *, dry_run=True)`:** only a Pending tender
  (TENDER_NOT_OPEN), a rate above zero (INVALID_RATE), side Carrier or Us (INVALID_SIDE), the load still in a
  tenderable category (ALREADY_COVERED), write permission on Tender. The preview shows the rate change and the load's
  margin and band now and after (`margin_at`), plus a LOW_MARGIN warning in the Low band. Commit appends the row
  (the first counter also records the original offer as the first row) and sets `offered_rate` (and `expiry_datetime`
  when given).
- **carrier_options:** adds `margin_band`. **load_query._tenders:** adds `margin`, `margin_pct`, `margin_band` at each
  tender's rate and `counters` [{rate, side, countered_at, countered_by (+_title), notes}]. **get_load:** adds the
  load's `margin_band`.
- **Tool `vecto.api.tender.counter` → `vecto_tender_counter`** (WRITE, idempotent): `tender` (ID or tender number),
  `rate`, `side` (Carrier or Us), `notes`, `expiry`, `dry_run`, `idempotency_key`. Returns {ok, dry_run, replayed,
  tender, load, preview: {changes, margin: {now, after}}, warnings, errors}. Errors: TENDER_NOT_OPEN, INVALID_RATE,
  INVALID_SIDE, ALREADY_COVERED, IDEMPOTENCY_KEY_REQUIRED.
- **Patches:** none needed (new fields with defaults, a new child table).

### Part 2: the UI (boards)
- Band pill beside each margin in Carrier Options, each tender row and the Totals card.
- Counter button on a Pending tender, opening a dialog: rate, side (Carrier countered / We countered), optional new
  expiry and notes; then the preview with margin and band before and after; then Record Counter.
- The counter history under each tender, newest first.
- Settings: the two limits, on the TMS settings screen where the other load settings are (or Desk until one exists).

## Boards
Request from vecto-UI-mockup: Carrier Options with bands (Low, Fair, Good); the Tenders list with a countered tender and
its history; the Counter dialog (input, preview with a Low-margin warning); the Totals card with a band; light and dark.

## Acceptance criteria
- [ ] Bands follow the two settings; changing a limit changes the band with no other change.
- [ ] A load without a sell rate has no band anywhere.
- [ ] Counter on a Pending tender: preview shows the new rate, margin and band; commit records the row and the new
      `offered_rate`; accepting the tender then sets the load's buy rate to the countered rate.
- [ ] A counter on an Accepted, Rejected, Expired or Cancelled tender is refused (TENDER_NOT_OPEN).
- [ ] A Low-band counter is allowed with a LOW_MARGIN warning.
- [ ] Permission denied for a user without write access to Tender.
- [ ] dry_run returns the preview; commit with one idempotency key acts once.
- [ ] Part 2: the boards' bands, dialog and history, light and dark.

## Tests to write
- `vecto/tests/test_margin.py`: band edges (exactly the limits), no sell rate, settings changes.
- `vecto/tests/test_tendering.py`: counter preview and commit, both sides, history order, accept after a counter,
  refusals, permission, Low warning, currency kept from the tender.
- Tool contract test for `vecto_tender_counter` (schema, preview, one commit per key, error shape).
- Part 2, Vitest: band pill tones, the Counter dialog steps, history rendering.

## Notes for the implementer
- Use `margin_at` for every margin so options, previews and the accepted load agree.
- Counters never convert currency: the rate is in the tender's currency (brief 0018).
- Band names are fixed words, not configurable vocabulary; the limits are the configurable part.
