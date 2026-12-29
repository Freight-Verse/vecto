# Task 0044: Claims
Issue: F-032 (Claims: cargo claims with evidence, amounts, who pays and filing with the carrier; new row) · Phase: v0.2 ·
Modules: Vecto Claims (new), Vecto (TMS Settings, roles), `services/`, `api/`, `frontend/`
Depends on: 0038 (invoices, charges), 0042 (exceptions, load events), 0041 (sending email with a PDF).
Boards: `claims` 83 (Claims list), 84 (Claim: evidence and who pays), 85 (Claim: file with carrier preview).
Parts (each starts after the one before is merged):
- **Part 1: Claims, backend** (branch `feat/0044-claims-backend`): the Vecto Claims module, the Claims Manager role,
  the settings, the rules and the tools.
- **Part 2: Claims, screens** (branch `feat/0044-claims-screens`): the Claims list, the claim page with its filing
  preview, and Settings → Claim Statuses (boards 83–85).

## Goal
Claims staff record a cargo claim on a load (damage, shortage or loss) with what happened, photos and documents and
the amounts; Vecto proposes who pays; they file it with the carrier by email after a preview, track the carrier's
deadlines, record what is paid and close it as settled or denied.

## What exists today (facts)
- Load Order: `shipper`, `assigned_carrier`, `delivery_date`, `currency`, `commodity`, `pieces`, `weight` with
  `weight_uom`, `pod_received`, stops with `actual_datetime`. Load Events and Load Exceptions record what happened in
  transit (brief 0042). Customer invoices are ERPNext Sales Invoices linked from the load (brief 0038).
- Carrier: `email`, `cargo_insurance_amount`, `cargo_insurance_expiry`, and documents (Carrier Document Detail: type,
  file, expiry). No claims contact and no insurer name field.
- Quotes are emailed with a PDF after a preview, through the site's outgoing email account (`services/quote.py`
  `send`, brief 0041). Configurable statuses with fixed categories exist for loads, freight bills and quotes
  (ADR-0006).
- No Claims module, Claim DocType or Claims Manager role exists. ARCHITECTURE lists "Claim: OS&D / damage claims,
  links Load"; AGENTS.md §3a lists Vecto Claims as planned.

## Decisions (maintainer, 2026-12-29)
1. **A new Claims Manager role** creates, edits and files claims and records payments. Dispatchers and Account
   Managers can open (create) a claim and read claims; TMS Finance reads them; TMS Admin and System Manager can do
   everything.
2. **Who pays:** Responsible starts as the load's carrier; the person may pick another party and writes the Why.
   The insurer and policy come from the carrier's cargo insurance. AI suggestions come later (no Vecto AI here).
3. **Deadlines are settings** with US carrier claim rule defaults: **Claim File Within** 9 months from delivery,
   **Carrier Acknowledges Within** 30 days and **Carrier Decides Within** 120 days from filing.
4. **Money is recorded on the claim:** payments received (from the carrier or the insurer) with amount, date and
   reference. Posting to ERPNext (a Journal Entry, the customer's credit note) is a later brief.
5. **Statuses are configurable**, like quotes: a Claim Status DocType with fixed categories and a Settings → Claim
   Statuses page.
6. **File With Carrier emails from Vecto**, like quotes: the preview shows To, Subject and Attachments; the claim
   moves to the Filed category only after the email is sent; if sending fails it stays unfiled.
7. **Two PRs**, backend first.

## Proposals (for the maintainer's OK)
- **Module and DocTypes (Vecto Claims, `vecto_claims/`):**
  - **Claim** (track_changes, UUIDv7, number from Vecto Numbering `CL-.####`): `load` (required), `claim_type`
    (Damage, Shortage, Loss; fixed, translatable: they decide the claim form's wording, not configurable
    vocabulary), `status` (Link Claim Status), `currency` (from the load, read-only), `carrier` and `shipper` (from
    the load, read-only), `what_happened` (Text), `reported_by` and `reported_on`, `responsible_party` (Carrier,
    Shipper, Consignee, Broker, Other), `responsible_carrier` (Link Carrier, default the load's carrier), `why`
    (Text), `insurer` and `policy_number` (Data), `customer_remedy` (Data, for example "credit memo after
    recovery"), `file_to` (Data email, default the carrier's `email`), `filed_on`, `acknowledged_on`,
    `decided_on`, child tables `lines` and `payments`, and attachments as Frappe File records on the claim.
  - **Claim Line** (child): `description`, `kind` (Product, Salvage, Freight, Other), `amount` (Currency; salvage is
    entered positive and counts as a deduction), `source` (Data, for example "Commercial invoice INV-55120"),
    `claimed` (Check, default on; off shows "Not claimed").
  - **Claim Payment** (child): `paid_on`, `amount`, `payer` (Carrier, Insurer, Other), `reference`.
  - **Claim Status**: `status_name`, `category` (Collecting Evidence, Under Review, Filed, Settled, Denied; fixed),
    `color`, `sort_order`, `is_default_for_category`; seeded with one per category on install. Reuses the shared
    status-vocabulary service that freight bill and quote statuses use.
- **Amounts (board 84):** Claimed = sum of claimed Product and Other lines; Salvage = sum of claimed Salvage lines,
  shown negative; Freight = claimed Freight lines; Proposed Net Claim = Claimed + Freight − Salvage, in the load's
  currency with `flt(x, precision)`. Paid So Far = sum of payments. The carrier's cargo insurance limit is shown,
  and a net claim above it is a warning (not a refusal).
- **Rules:**
  - A claim is opened on a load whose status category is In Transit, Delivered, Billing or Closed (cargo moved).
  - Lines, who pays and what happened are edited only before filing (Collecting Evidence or Under Review); after
    filing only dates, payments and notes change.
  - **File** (dry run → confirm): needs a claimed line, a net claim above 0, a `file_to` address, a responsible
    party and an outgoing email account. The email goes to `file_to` with the claim form PDF (a Print Format) and
    the attachments the person picks; the claim moves to the default Filed status and sets `filed_on` only after
    the email is queued. A repeat with the same idempotency key replays.
  - **Deadlines:** file by `delivery_date` + Claim File Within months; after filing, acknowledge by `filed_on` +
    Acknowledges Within and decide by `filed_on` + Decides Within. `next_deadline` is stored for sorting.
  - **Record payment** (dry run → confirm) on a Filed claim; when payments reach the net claim the claim may be
    marked Settled; **Settle** and **Deny** (with a reason note) move to those categories; **Reopen** moves a Denied
    claim back to Under Review.
  - **Progress (board 84):** Reported, Evidence Collected (first attachment), Filed, Acknowledged, Settled, from the
    claim's dates and status.
- **Settings:** `claim_file_within_months` (9), `claim_acknowledge_within_days` (30), `claim_decide_within_days`
  (120), stored as defaults on install and migrate before any whole-record save (the 0043 lesson).
- **Tools (`vecto.api.claim`):** `list` (READ: status category, carrier, shipper, load, search; `limit`/`cursor`),
  `get` (READ: the claim with amounts, progress, deadlines and attachments), `create`, `update`, `add_line` /
  `update_line` / `remove_line` (or one `save_lines`), `file`, `record_payment`, `settle`, `deny`, `reopen` (all
  WRITE with `dry_run` and `idempotency_key`); `vecto.api.claim_status.list` and `.save` like quote statuses.
- **Who sees what:** reads go through `frappe.get_list` / `has_permission`, so User Permissions on Shipper or
  Carrier limit claims too; a Website User is refused.

## Part 1: Claims, backend
- The module, DocTypes, role (fixture), settings, numbering, `services/claims.py`, `api/claim.py`,
  `api/claim_status.py`, the claim form Print Format, install seed and a patch for existing sites.

## Part 2: Claims, screens
- **Claims** in the sidebar under Operations (board 83): the list on the shared DataTable with Claim, Status, Type,
  Load, Carrier, Customer, Claim Amount, Filed and Next Deadline; New Claim from a load.
- **Claim page** (board 84): KPI tiles (Claimed, Salvage, Proposed Net Claim, Paid So Far), What Happened, Photos and
  Documents with Upload, the Amounts table, Who Pays, Progress and Deadlines; **File Claim With Carrier** opens the
  preview (board 85) with Cancel and Confirm and Send; Record Payment, Settle, Deny and Reopen with previews.
- **Settings → Claim Statuses**, reusing the freight bill and quote statuses screen.

## Out of scope (do NOT build)
- AI-proposed responsibility, posting to ERPNext (Journal Entry, credit notes), insurer filing, claims against the
  shipper, a carrier claims portal, EDI, a Claims column in carrier scorecards (a follow-up once claims exist),
  reminders before deadlines (the next deadline shows and sorts; notifications later).

## Acceptance criteria
- [ ] A claim on a delivered load shows the amounts of board 84 from its lines, in the load's currency.
- [ ] File sends one email with the PDF and picked attachments and only then moves the claim to Filed; a failure
      leaves it unfiled; a repeated key doesn't send twice.
- [ ] Lines can't change after filing; payments can't be recorded before filing.
- [ ] Deadlines follow the three settings; changing a setting changes the dates of open claims.
- [ ] A Dispatcher can open and read a claim but not file it; a Website User is refused.

## Tests to write
- `vecto/tests/test_claims.py`: amounts (salvage, not claimed, freight), currency precision, each rule and error code,
  deadlines at month ends, file with and without an email account, replay, payments to Settled, permissions per role.
- Tool contract tests for every tool; frontend tests for the amounts, progress and filing preview (part 2).

## Notes for the implementer
- Never compare status names: use the Claim Status category (ADR-0006).
- Follow `services/quote.py` `send` for the email, PDF and the `confirm` token that refuses a changed preview.

## Open questions
- None at approval (maintainer, 2026-12-29: brief and proposals approved).
