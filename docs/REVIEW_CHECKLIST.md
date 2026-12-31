# PR review checklist

Used for every architecture review before Anupam merges. Run it in a **fresh** session — never in the
session that wrote the code. On GitHub, post review *comments* only: never submit an "Approve" or
"Request changes" state and never request reviewers (AGENTS.md §1).

## Blocking (apply in order; stop at the first blocking failure)
- [ ] Matches the task brief scope; no unrequested features or refactors.
- [ ] Business logic only in `services/`; whitelisted methods, `@vecto_tool` functions and controllers are thin.
- [ ] Permissions enforced in services; no unexplained `ignore_permissions`.
- [ ] Load status changes only through the lifecycle service; illegal transitions rejected.
- [ ] No hard-coded status names or configurable vocabulary; rules use status categories (ADR-0006).
- [ ] Money, time zone and UOM rules from AGENTS.md followed.
- [ ] Write methods support `dry_run` (default True) and `idempotency_key`; reads whitelisted for GET only (a read that takes a secret: POST with `secret_args=True`).
- [ ] Guards hold through Frappe's `/api/v2/mcp` generic tools (ADR-0007 §6).
- [ ] No MCP endpoint, transport or `frappe-mcp` dependency added (ADR-0007).
- [ ] No secrets, no raw string SQL, no N+1 queries in list endpoints.
- [ ] Tests exist and cover the failure paths, not only the happy path.
- [ ] Patches present for schema/data changes.
- [ ] No agent attribution trailers in commits or PR body; commit author is a human.

## Common misses (blocking when they apply)
Kinds of finding that came back on several PRs. The full rules are in `.claude/rules/10-frappe-backend.md` and
`30-frontend.md`.
- [ ] A late response, a live refresh or a switch of record, role or scope can't overwrite edits or save to the wrong target.
- [ ] Writes send all values on create, keep rows the screen doesn't show, and keep the defaults of never-saved Single fields.
- [ ] Shared stores and dependent views refresh after a write; watchers key on identities, not counts.
- [ ] Read services check permission; Website Users are refused.
- [ ] Rules the service applies also hold on a direct save (Desk, REST, generic MCP tools), with a `doc.save()` test.
- [ ] Fields only the service sets (links, numbers) can't be written by a direct save, though they are `read_only`.
- [ ] A DocType that Vecto's actions change has a plain-save allow-list per status category (as Freight Bill does), not
  a guard per field.
- [ ] What a lock protects (a balance, a duplicate check) is read with `for_update` after taking it, not from the snapshot.
- [ ] Locking reads go by primary key only (no `for_update` search on a non-unique field: gap locks deadlock unrelated
  requests); a batch takes its locks first, in one order; "only one per load" is a unique key, not a check.
- [ ] Edge data handled: ties, midnight and overnight, equal open and close, missing first values, rounding, currency, caps,
  and a load with totals entered by hand (`rate_override`) and no lines.
- [ ] Datetimes sent to the SPA carry their offset, or the SPA reads them in the system time zone, not the browser's.
- [ ] Renames and new settings come with patches for saved filters and old records.
- [ ] A fix found in review has a test that fails without it.

## Non-blocking (comment, don't hold the PR)
- Naming, readability; docstrings on tools (they are what agents read through `get_method_schema`).
- UI consistency with the design rules in `docs/MCP_AND_CHAT.md`.
- Opportunities to delete code.

## Output format
- Verdict: `READY TO MERGE` / `CHANGES NEEDED` / `NEEDS DECISION` (escalate to Anupam).
- Findings: file:line — problem — concrete fix. Most severe first.
- A short "Fix prompt" block Anupam can paste into the Claude Code session on the PR branch.
