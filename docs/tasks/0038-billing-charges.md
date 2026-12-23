# Task 0038: Billing charges, approval and supplemental invoices
Issue: #61 (Billing area, part) · Branch: `feat/0038-billing-charges` · Phase: v0.2 · Modules: Vecto Rating
(Accessorial, new), Vecto (Load Accessorial Detail, TMS Settings), `services/`, `api/`
Depends on: 0020 (invoices from loads), 0035 (stop actual arrival and departure), 0037 (Settings).
Parts: **part 1 (this brief): service and tools.** Part 2: the Billing screens, after their boards.

## Goal
Every charge beyond linehaul and fuel is a charge code with its own invoice line. Charges the carrier adds after
delivery wait for approval unless their code allows them, and charges approved after an invoice was submitted go on
a supplemental invoice.

## What exists today (facts)
- `services/billing.py` makes the customer's and the carrier's ERPNext invoice from a delivered load. Every
  accessorial shares one Item (`accessorial_item`); "one open invoice per side per load".
- A load's accessorials are free text (Load Accessorial Detail.accessorial is Data). In Billing and Closed the money
  locks (`guards.money_unlocked`).
- Stops record actual arrival and departure (brief 0035).

## Decisions (maintainer, 2026-12-24)
1. Two PRs: service and tools first, then the screens.
2. Whether a new invoice is saved as a draft or submitted is a setting.
3. The tolerance between the carrier's bill and the approved cost is a setting.
4. Charges follow the usual TMS practice: charge codes on their own Items; planned charges agreed before delivery;
   unplanned ones checked against an automatic approval limit and a receipt, otherwise approved by finance; a
   supplemental invoice for charges approved after a submitted invoice; credit notes for reductions.

## In scope
- **Accessorial** (charge code), module **Vecto Rating**, with a starting set on install, each on its own Item.
- **Load Accessorial Detail**: Link to the code; receipt; planned; approval with who and why; the invoice of each side.
  Patch: existing names become codes, existing charges planned and approved.
- `services/charges.py`: codes, add, approve, reject, the Hours at Stop suggestion, and the Desk rule (new rows are
  classified; approval fields can't be edited).
- `services/billing.py`: a line per charge code, only approved charges, supplemental invoices, an approved charge
  joining a draft invoice, the carrier bill tolerance, draft or submit from TMS Settings.
- TMS Settings: `invoice_submit`, `bill_tolerance_amount`, `bill_tolerance_percent` (section `billing` of the
  settings tools).
- Tools: `vecto.api.charge.search`, `suggest_quantity`, `add`, `approve`, `reject`;
  `vecto.api.invoice.create_supplemental`; `bill_amount` and the setting-driven `submit` on the invoice tools.

## Out of scope (do NOT build)
- The Billing screens and the Load Form's charge list (part 2, after the boards).
- Credit notes: made in ERPNext (Sales or Purchase Invoice → Return) for now.
- Rate confirmations and revised rate confirmations; contract rates per customer or carrier.

## Acceptance criteria
- [ ] A charge added before delivery is planned and approved; one added after is pending unless within its code's
      limit and with its receipt when the code needs one.
- [ ] Pending and rejected charges count in no total, margin or invoice; rejecting needs a reason.
- [ ] Only TMS Finance and TMS Admins approve, and add charges once the load is in Billing.
- [ ] Each charge is an invoice line on its code's Item.
- [ ] An approved charge joins a draft invoice; after a submitted one it goes on a supplemental invoice, which moves
      no status; cancelling an invoice frees its charges.
- [ ] A carrier bill outside both tolerances is refused with the difference.
- [ ] TMS Settings → New Invoices = Submit submits new invoices for users who may submit.
- [ ] Every write previews first and is idempotent; a Website User can't read charge codes.

## Tests to write
- `vecto/tests/test_charges.py`: the criteria above, the Hours at Stop suggestion, Percent of Linehaul, the patch.
- `vecto/tests/test_billing.py`: existing invoices with charge codes.
- Tool contract test: the charge tools and `create_supplemental` over MCP.
