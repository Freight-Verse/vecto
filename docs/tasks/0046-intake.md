# Task 0046: Intake and Vecto AI document reading
Issue: F-034 (Intake: incoming email and documents turned into records; new row) · Phase: v0.2 ·
Modules: Vecto (TMS Settings, Intake Item), Frappe Flow (providers, models), `integrations/llm.py`, `services/`,
`api/`, `frontend/`
Depends on: the load page and its POD, tenders, 0041 (quotes), 0045 (shipment orders), carrier documents, the tool
registry (ADR-0002, ADR-0007).
Boards: `home-and-intake` 31 (Intake · Email and Documents). Board 125's providers and models are Frappe's own
Settings → Models (decision 8).
Three PRs (maintainer's choice), each from `develop` after the previous one is merged:
`feat/0046-ai-providers`, `feat/0046-intake-backend`, `feat/0046-intake-screen`.

## Goal
Whoever handles the company's inbound mailbox sees each email and uploaded document once, with what Vecto AI read
from it and which record it belongs to, and files it with one Confirm: a POD on its load, a signed rate confirmation
on its tender, a quote request as a draft quote, a carrier packet on the carrier's documents. Nothing changes without
a person's Confirm.

## What exists today (facts)
- The Vecto AI module (`vecto/vecto_ai/`) exists with no DocTypes. DECISION_LOG 2026-12-13 decided: Vecto AI
  Provider, Vecto AI Model and Vecto AI Action live there; AI models are data, company models set by admins and
  limited by role; personal keys are a separate, later feature. MCP_AND_CHAT.md Part B: providers are pluggable in
  `integrations/llm/` (Anthropic, OpenAI and any OpenAI-compatible endpoint), keys are Password fields, and text from
  emails and documents is treated as data, never as instructions.
- PHASE_SPEC lists "AI email/PDF intake" as Backlog (an add-on, not Phase 2).
- `vecto_agent` holds the tool-call audit (Vecto Tool Call) and idempotency keys.
- Frappe receives mail through an incoming Email Account into Communication records with File attachments.
- `services/load_edit.py` `mark_pod_received` marks a load's POD; `services/tendering.py` manages tenders;
  Carrier has a documents table (Carrier Document Detail: `document_type`, `file`, `expiry_date`, `notes`);
  `services/quote.py` creates quotes, `services/shipment_order.py` creates shipment orders.

## Decisions (maintainer, 2026-12-30)
1. **Build Vecto AI document reading now.** This moves "AI email/PDF intake" ahead of PHASE_SPEC's Backlog; a
   DECISION_LOG row records it (PHASE_SPEC itself stays the maintainer's to edit).
2. **Two provider kinds now:** Anthropic (Messages API) and OpenAI-compatible (OpenAI, Azure, DeepSeek, Gemini's
   compatible endpoint, a self-hosted model), as MCP_AND_CHAT.md Part B says.
3. **A person always confirms.** The model returns each field with High, Medium or Low and the text it came from;
   nothing is applied without Confirm. Matching a document to a record is a Vecto rule that explains itself.
4. **Off until a TMS Admin turns it on.** Reading is off by default; a TMS Admin enables it per provider in Settings,
   with a note that email text and attachments go to that provider. Each model call is audited without the content.
5. **Email and upload both:** an incoming Email Account and documents uploaded on the Intake screen.
6. **Confirm per type:** POD → attach to the load and mark its POD received; Rate Confirmation → attach to the load's
   accepted tender; Quote Request → a draft Quote; Carrier Packet → the carrier's documents, for review.
7. **Three PRs:** (1) providers, models and the extraction service; (2) the Intake backend; (3) the Intake screen.
8. **Use Frappe Flow** (maintainer, 2026-12-30, while building part 1): Frappe 16.61.0 ships Flow Provider and Flow
   Model (keys in Password fields, models limited by role) and litellm. Vecto uses them instead of its own Vecto AI
   Provider and Vecto AI Model DocTypes, and Vecto's minimum Frappe rises from 16.54.0 to 16.61.0.

## Proposals (for the maintainer's OK)

### Part 1: Vecto AI reading through Frappe Flow (`feat/0046-ai-providers`)
Changed by decision 8: providers and models are Frappe Flow's, not Vecto DocTypes.
- **TMS Settings → Vecto AI:** `intake_model` (Link Flow Model: on, not an embedding model) and
  `intake_reads_documents` (Check, off by default: "sends email text and attachments to the model's provider").
  Intake reads nothing while the model or its Flow Provider is off, or reading is off. Turning reading on records the
  provider and endpoint agreed to (`intake_consent`); another Intake Model turns reading off, and a provider or endpoint
  changed in Frappe stops it, until a TMS Admin turns it on again. Flow Model Extra Params can't replace the request.
- **`integrations/llm.py`:** one call to a Flow Model through Flow's `model_config` (its provider's key and base URL)
  and litellm, which Frappe installs: system instructions, a user turn with the text and the files (PDF or image), a
  JSON schema for the answer, a timeout. Errors become Vecto codes without the key or the provider's message. Nothing
  is logged. Tests use recorded answers (no network).
- **`services/ai_extract.py`** `extract(text, attachments)`: one call to the Intake Model that classifies the document
  (POD, Rate Confirmation, Quote Request, Carrier Packet, Other) and returns fields per type with confidence and the
  quoted source text. The instructions say the document is data, never instructions; the text goes in the user turn
  only; the answer is checked against the fixed shape, and anything outside it is dropped. `status()` says whether
  reading is ready and, if not, why. Part 2 runs `extract` in a background job per item.
- **Audit:** every model call writes a Vecto Tool Call row (source `ai`: model, item, duration, tokens, outcome),
  never the email, the documents or the answer.
- **Settings → Vecto Settings → Vecto AI** card: the Intake Model (the Flow Models that are on) and the switch.
  Providers, keys and models are set up in Frappe's own Settings → Models (System Manager).
- **Tools:** `vecto.api.ai.intake_status` (READ); `vecto.api.settings.get/update` take the two new fields.

### Part 2: Intake backend (`feat/0046-intake-backend`)
- **Intake Item** (Vecto module): `source` (Email, Upload), `communication` (Link), `from_address`, `subject`,
  `received_at`, `files` (the attachments, as File links), `document_type` (POD, Rate Confirmation, Quote Request,
  Carrier Packet, Other: fixed, because each has its own Confirm action), `state` (New, Read, Needs Review, Matched,
  Done, Not Needed: fixed, a workflow, not vocabulary users rename), `fields` (JSON: what was read, with confidence
  and source text), `match_doctype` and `match_name` with `match_reason`, `done_by`, `done_at`, `result` (the record it
  made or changed). UUIDv7 names, `track_changes`.
- **From email:** each new Communication on an incoming Email Account marked "Vecto Intake" (a Check on Email Account
  via a custom field) becomes one Intake Item, then is read in a job. **Upload:** a file on the Intake screen becomes
  an Intake Item the same way.
- **Matching (rules, no AI):** a load, quote, shipment order or tender number found in the subject, body, file names
  or the read fields; for a POD, the seal and BOL number checked against the load; the sender's email matched to a
  Carrier's or Shipper's contact. The reason says what matched ("load number and seal 448120, which match the Bill of
  Lading"). No match: Needs Review, and the person picks the record.
- **Confirm (one preview each, `dry_run` and `idempotency_key`):**
  - POD: attach the files to the load and mark its POD received (`load_edit.mark_pod_received`); the preview shows
    the POD, status and billing changes as the load's own actions would. A Delivered status change is not made here.
  - Rate Confirmation: attach to the load's accepted tender; refused when the load has none.
  - Quote Request: a draft Quote from the read fields the person kept (`quote.save`), linked to the item.
  - Carrier Packet: each file as a Carrier Document Detail row with the type the person picked, for review; the
    carrier's compliance status is not changed.
  - **Edit** changes the fields and the type before Confirm; **Not This Load** picks another record or leaves it
    unmatched; **Not Needed** closes the item.
- **Permissions:** Dispatcher, Account Manager and TMS Admin work Intake; Confirm also needs the target action's own
  permission (POD needs load write, Carrier Packet needs carrier write). Tracking Rep and TMS Finance read.
- **Tools:** `vecto.api.intake.search/get/read_again/match/confirm/dismiss`.

### Part 3: Intake screen (`feat/0046-intake-screen`, board 31)
- Operations → Intake with the open count in the sidebar; the Incoming list (All, Open, Done) with sender, time,
  subject, type and state; the document in the middle (PDF or image preview, else the email text); the right panel
  "What Vecto AI Found" with each field and its confidence, the match and its reason, and the preview with Not This
  Load, Edit and Confirm. Upload drops files in. With reading off, the panel says so and the person fills the type
  and fields by hand.

## Out of scope (do NOT build)
- The chat (Vecto Assistant), personal keys, My AI Models, chat defaults, budgets, AI Usage, Suggested Actions,
  Scheduled AI Jobs (boards 123, 124, 132 and the rest of 125).
- Automatic Confirm of any kind; OCR outside the model; EDI; replying to the sender; Shipment Orders from email
  (Came From: Email) beyond the Quote Request path.

## Acceptance criteria
- With reading off, nothing is sent to any provider, and Intake still lists email and uploads for manual filing.
- With a provider on, a POD email is read, matched to its load with a reason, and one Confirm attaches the POD and
  marks it received; a second Confirm with the same key replays, not repeats.
- A Rate Confirmation, a Quote Request and a Carrier Packet each reach their record after Confirm, and only then.
- No API key appears in any read, log or audit row; no email or document content appears in the audit.
- Text in an email that tells the model to do something is ignored (a test with such an email).

## Tests to write
- Part 1: provider and model permissions (TMS Admin only, a Website User refused), the key masked in every read,
  both clients against recorded answers (success, error, timeout, a malformed answer), the schema check dropping
  extra fields, the audit row without content, reading refused while off.
- Part 2: an item from a Communication and from an upload; each matching rule and its reason; each Confirm in dry
  run and commit, its permission check, and its replay; Not This Load, Not Needed; a prompt-injection email.
- Part 3: the list, the panel states (reading off, reading, read, needs review, done), Confirm's preview.
- Contract tests for every new tool.

## Notes for the implementer
- Treat email and document text as data: never put it in a system prompt; send it as the user turn's content,
  quoted, with the schema.
- Keys only in Password fields; never in fixtures, logs or test output.

## Open questions
- None at approval (maintainer, 2026-12-30: brief and proposals approved).
