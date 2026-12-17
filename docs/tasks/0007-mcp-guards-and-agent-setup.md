# Task 0007: Built-in MCP guards and agent setup
Issue: — (M0, "Built-in MCP guards and agent setup" in `docs/GITHUB_PLAN.md`) · Branch: `feat/0007-mcp-guards` · Phase: M0 · Module: Vecto + Agent
Depends on: 0006 and the naming change (ADR-0008) merged.

## Goal
No path into the site can break Vecto's rules: Desk, REST and Frappe's generic `/api/v2/mcp` tools
(`create_document`, `update_document`, `delete_document`) hit the same guards (ADR-0007 §6). Agents get the
default Agent Instructions, and an admin can connect Claude or another client in minutes.

## In scope
- Default **Agent Instructions** set on install and migrate when empty (ADR-0007 §7).
- Guards, enforced in controllers (they protect every path):
  1. `Load Order.status` changes only through the lifecycle (exists since 0003; add bypass tests).
  2. **Load Status Log is append-only**: existing rows can't be edited, reordered or removed; new rows only
     from the lifecycle (`flags.via_lifecycle`). Today `update_document` can replace the child table on a
     draft load.
  3. **Document numbers are fixed** after insert: `load_number`, `tender_number`, `trip_number`
     (`set_only_once`, plus a controller check). `read_only` alone doesn't stop the API.
  4. **Load money locks at Billing**: once a load's category is Billing or Closed, `sell_rate`, `buy_rate`,
     `fsc_sell`, `fsc_buy`, `rate_override` and the `accessorials` table can't change → `MONEY_LOCKED`.
     (Billing services will get a flag when they exist; none yet.)
  5. **Insert-only audit tables**: Vecto Tool Call and Vecto Idempotency Key (exist; add bypass tests).
- One bypass test per guard **through `/api/v2/mcp`** (`McpTestCase`), plus the Desk/REST path where different.
- `docs/CONNECT_AI_CLIENT.md`: enable MCP, OAuth (dynamic client registration) and API key/secret, Claude
  Desktop and Claude Code config, what the agent can and can't do, link from README.

## Out of scope (do NOT build)
- Guards for DocTypes that don't exist yet (Tracking Event, Compliance Snapshot/Event, EDI Message): each
  comes with its own guard and test when built.
- Field-level permissions per role, rate limits, per-user MCP quotas.
- Changing Frappe's MCP server or adding tools (ADR-0007).

## Design
### Agent Instructions
- Text: the "Agent Instructions (default text)" block in `docs/MCP_AND_CHAT.md`, kept in
  `vecto/mcp/instructions.py` as `DEFAULT_AGENT_INSTRUCTIONS`.
- `install.after_install` / `after_migrate`: if `System Settings.agent_instructions` is empty, set it.
  Never overwrite a non-empty value.

### Guards
| Guard | Where | Error |
|---|---|---|
| Status via lifecycle | `LoadOrder.guard_status` (exists) | `USE_LIFECYCLE` |
| Status log append-only | `LoadOrder.validate` / `before_update_after_submit`: compare `status_log` with the saved rows; only appended rows allowed, and only with `flags.via_lifecycle` | `STATUS_LOG_APPEND_ONLY` |
| Numbers fixed | `set_only_once` on the three number fields; controller check for the API path | `NUMBER_FIXED` |
| Money lock | `LoadOrder.validate` / `before_update_after_submit`: if the saved status's category is Billing or Closed and a money field or the accessorials table changed | `MONEY_LOCKED` |
| Insert-only audit | existing controllers and permission hooks | `PermissionError` |
Errors raise `VectoError` subclasses (`frappe.ValidationError`), so Desk shows them and MCP returns them as tool errors.

### Docs
`docs/CONNECT_AI_CLIENT.md`: steps with screenshots-free text; the `claude mcp add --transport http …`
command and the Claude Desktop JSON snippet; OAuth vs API key; that every call runs as that user with their
permissions; that writes preview first and need confirmation; where to see the audit (Vecto Tool Call).

## Acceptance criteria
- [ ] Fresh install: Agent Instructions holds the default text. Migrate keeps an admin's own text.
- [ ] Through `/api/v2/mcp`: `update_document` on `Load Order.status` → rejected; on `status_log` (edit,
      remove, add a row) → rejected; on `load_number` → rejected; on money fields of a Billing load → rejected.
- [ ] Through `/api/v2/mcp`: `create_document`, `update_document`, `delete_document` on Vecto Tool Call and
      Vecto Idempotency Key → rejected.
- [ ] The lifecycle still writes status and status log; Draft/Planning loads still accept money edits.
- [ ] `docs/CONNECT_AI_CLIENT.md` exists and is linked from the README.

## Tests to write
- `vecto/tests/test_guards.py`: each guard via document save (Desk path) and `frappe.client.set_value` (REST path).
- `vecto/tests/test_mcp_guards.py` (`McpTestCase`): each acceptance bullet through `/api/v2/mcp`.
- `vecto/tests/test_install.py`: Agent Instructions set when empty, kept when not.

## Notes for the implementer
- `frappe.api.v2.update_doc` calls `doc.update(data)` then `save()`: child tables in `data` replace the
  existing rows, and `read_only` isn't enforced server-side. Guards must compare against `get_doc_before_save()`.
- MCP tests commit; clean up loads, keys and users in `tearDown` (see `test_mcp_contract.py`).
- Diff budget < 400 lines excluding JSON; if over, split guards (1) and docs + instructions (2).

## Open questions (Anupam)
- Money lock categories: Billing and Closed only, or also Cancelled loads?
- Should a TMS Admin be able to unlock money on a Billing load (with a reason in the log), or only through
  a future billing correction flow?
