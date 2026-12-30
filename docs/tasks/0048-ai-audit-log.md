# Task 0048: AI Audit Log
Issue: new row in FEATURE_REGISTRY (AI Audit Log: every tool call, its preview and confirm) · Phase: v0.2 ·
Modules: Vecto Agent (Vecto Tool Call), `vecto/mcp/registry.py`, `services/`, `api/`, `frontend/`
Depends on: 0005 (tool registry and audit), ADR-0003 (preview, then confirm with one key), ADR-0007 (MCP), ADR-0008
(numbers).
Boards: `vecto-ai` 94 (AI Audit Log), 95 (AI Audit Entry · Preview Then Confirm). Sidebar: Admin → AI Audit Log.
Two PRs: `feat/0048-audit-backend`, then `feat/0048-audit-screens`.

## Goal
An admin sees every call any person or AI client made to a Vecto tool: who, from where, what it touched, whether it
was a read, a preview or a confirmed change, what changed, and how the preview led to the confirm. Everyone else
sees their own calls.

## What exists today (facts)
- Vecto Tool Call (module Vecto Agent, insert-only, UUID): `tool`, `method`, `source` (chat, mcp, api, ai), `user`,
  `status` (Success, Error), `error_code`, `dry_run`, `idempotency_key`, `replayed`, `duration_ms`, `args` (JSON,
  secrets masked, private fields withheld, at most 10 KB), `result_summary` (text, cut to a summary). Written by
  `registry._audit` through the `short` queue.
- Permissions: System Manager, TMS Admin and **Desk User** read. Any desk user can read every call's arguments in
  Desk and REST today.
- The shared write flow (`frontend/src/writeFlow.ts`) makes the idempotency key at preview but sends it only with
  the confirm, so a preview and its confirm can't be matched. A dry run with a key just runs (registry `_call`).
- Numbers come from database sequences and TMS Number Format (`services/numbering.py`).
- Vecto AI chat isn't built: no Agent Session, model or chat message exists to show.

## Decisions (maintainer, 2026-12-30)
1. **Who sees:** TMS Admins and System Managers see every call. Every other user sees only their own calls, in the
   page and in Desk and REST (a permission query and `has_permission` on `user`). Desk User keeps read, limited to
   their own rows.
2. **Preview → confirm:** the shared write flow sends the same idempotency key with the preview too; the audit
   links calls by (user, tool, key). MCP clients that preview without a key show the commit alone.
3. **Stored per call:** the record it touched (DocType, ID and number), What Changed (the preview's field changes in
   full, private fields withheld as now) and an audit number (A-00001…, a TMS Number Format, ADR-0008).
4. **No IP addresses.** Frappe's Access Log and Activity Log keep sign-ins. Agent Session, model and the chat
   message stay an empty slot on board 95 until chat exists.

## Proposals (for the maintainer's OK)
- **Mode** (fixed, worked out from the row, not stored vocabulary; it follows the protocol, like EDI states):
  Read (a read-only tool), Preview (a write with `dry_run`), Confirmed (a commit that succeeded; a replay shows
  "Confirmed · replayed"), Denied (`NOT_PERMITTED` or a PermissionError), Error (anything else that failed). Board
  94's Cancelled needs the chat's confirm card; it comes with chat.
- **Source labels:** chat → In-app chat, mcp → MCP, ai → Vecto AI, api → App or API. The SPA sends an
  `X-Vecto-Source: app` header so its calls show as **App** (board 94's "Form"), kept apart from other REST callers
  (**API**). New select option `app`.
- **Fields added to Vecto Tool Call:** `audit_number` (Data, unique), `record_doctype` (Link DocType),
  `record_name` (Dynamic Link), `record_title` (Data: the number shown, L-00042), `changes` (JSON: the preview's
  changes). The registry fills them in the audit job: the record from the result's preview (its first change's
  DocType and name), else from a tool's declared record argument (`@vecto_tool(record=("Load Order", "load"))`);
  the title from that DocType's number field. A read that lists many records (search) has no record; the Record
  column shows "12 loads" from the result's count when the tool reports one.
- **Patch:** numbers existing rows in creation order, in batches; their record and changes stay empty.
- **Services** (`services/tool_audit.py`): `search(view, query, tool, user, source, mode, date_from, date_to,
  sort, cursor, limit)` on the shared list contract; `get(ref)` with args, result summary, changes, record and the
  chain (other calls with the same user, tool and key, in time order). Reads only; no writes (the log can't be
  edited or deleted, by anyone).
- **Tools:** `vecto.api.tool_audit.search` and `.get` (R). The catalog gets two rows.
- **Screens (PR 2):** Admin → AI Audit Log (board 94: views All Calls, Changes (Confirmed), Denied and Errors; columns
  Audit ID, Time, Mode, Tool, Record, Who, Source, Result, Time Taken; search, filters, sort, group, Export Log as
  CSV of the selection or the view) and an entry (board 95: Tool, Who, Source, Outcome; What Changed; Arguments and
  Result as formatted JSON; Preview, Then Confirm timeline; Record card; the note that entries can't be edited or
  deleted). Conversation Context is a slot that says chat isn't set up.
- **Sidebar:** Admin → AI Audit Log for anyone who can read Vecto Tool Call (everyone sees their own).

## Out of scope (do NOT build)
- Retention or deleting old calls (board 95: "an admin setting, not decided yet").
- Cancelled mode, Agent Session, model and chat context (come with Vecto AI chat).
- IP addresses.
- Editing or deleting audit rows.

## Acceptance criteria
- [ ] A Dispatcher sees only their own calls in the page, Desk and REST; a TMS Admin sees all.
- [ ] A preview and its confirm from the SPA share a key and show as one chain on the entry.
- [ ] A confirmed change shows its record (number, link) and What Changed with Before and After.
- [ ] Every new call gets the next audit number; existing rows are numbered by the patch.
- [ ] Denied and Error calls show as such, with the error code as the Result.
- [ ] Private fields (EDI raw X12) and secrets stay withheld everywhere, What Changed included.

## Tests to write
- `vecto/tests/test_tool_audit.py`: visibility per role (own vs all, Website User refused), modes, record and
  changes captured for a write, chain by key, search filters, paging and sort, the patch on old rows, private and
  secret fields withheld in `changes`.
- `vecto/mcp/test_registry.py`: the new fields are filled; a dry run with a key is still not replayed.
- Tool contract tests for `search` and `get`.
- Frontend (PR 2): module tests for columns, modes, chain and JSON display; the write flow sends the key on preview.

## Notes for the implementer
- The row's `user` is taken from the request before the job is queued, not from the job's session; the record's
  number is looked up in the job, as the system user, so a caller's limited rights can't leave it empty.
- `record_title`: read the number field per DocType from `numbering` (or the DocType's title field); never show a
  UUID.
- Keep the 10 KB cap for `args`; cap `changes` the same way.

## Open questions
- None at approval (maintainer, 2026-12-30): the proposals above are approved.
