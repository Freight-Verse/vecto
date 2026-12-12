# Task 0006: Write-tool framework (idempotency store and previews)
Issue: #8 · Branch: `feat/0006-write-tools` · Phase: M0 · Module: Agent
Depends on: 0005 merged (`@vecto_tool` registry).

## Goal
Every Vecto write tool behaves the same way on every path (ADR-0003): it previews by default, commits only
with an idempotency key, and a retry with the same key returns the first result instead of acting twice.
The rules live once, in the registry and one service, not in each tool.

## In scope
- `vecto/services/idempotency.py`: a per-user idempotency key store with replay and conflict detection.
- DocType **Vecto Idempotency Key** (module Agent) and a daily cleanup job.
- `@vecto_tool(read_only=False)` enforces the write contract: `dry_run` (default true) and
  `idempotency_key` parameters, key required to commit, commits run through the store.
- REST: the `Idempotency-Key` header is accepted when the argument is absent (API_STANDARDS rule 5).
- `vecto/services/preview.py`: one preview shape for dry runs.
- `vecto.api.load.transition` moves onto the framework (its hand-written key check is removed).

## Out of scope (do NOT build)
- New write tools (tender, dispatch, invoice… come with their M1 epics).
- The chat confirmation card UI (chat epic) and the background-agent auto-commit allow-list (ADR-0003; no
  background agents exist yet).
- Changing `load_lifecycle.transition`'s own Load Status Log replay; it stays for service-level callers.

## Design

### Vecto Idempotency Key (module Agent, autoname `hash`, `track_changes`)
| Field | Type | Notes |
|---|---|---|
| user | Link User | required; indexed |
| scope | Data | tool method, e.g. `vecto.api.load.transition`; required |
| key | Data | the caller's key; required |
| payload_hash | Data | sha256 of the canonical JSON args, without `dry_run` and `idempotency_key` |
| response | JSON | the committed result returned to the first caller |
| expires_at | Datetime | creation + retention; indexed |

- Unique index on (`user`, `scope`, `key`).
- No role can create, write or delete through Desk/REST/MCP; System Manager and TMS Admin can read.
  Rows are written by the service only.
- Retention: new TMS Settings field `idempotency_retention_hours` (Int, default 24). Daily scheduler job
  deletes rows past `expires_at` (these are not audit rows; Vecto Tool Call keeps the audit).

### `vecto/services/idempotency.py`
```python
def run_once(scope: str, key: str, payload: dict, fn: Callable[[], dict]) -> dict:
    """Run fn once per (user, scope, key).

    First call: run fn; if it returns ok (no `errors`), store the response and return it.
    Same key + same payload: return the stored response with `replayed: True`, without calling fn.
    Same key + different payload: return an IDEMPOTENCY_CONFLICT error, without calling fn.
    fn raising, or returning ok: false: nothing is stored, so the caller can fix the input and retry.
    """
```
- Store in the same transaction as fn's writes, so a rolled-back commit leaves no key behind.
- Two concurrent first calls: the loser's insert hits the unique index; it rolls back to a savepoint,
  re-reads the winner's row and replays it (or conflicts).
- Keys longer than 140 characters → `IDEMPOTENCY_KEY_INVALID`.

### Registry: write contract in `@vecto_tool(read_only=False)`
- **At registration:** the function must have `dry_run: bool | str = True` and `idempotency_key: str | None
  = None`, else `TypeError` (import-time error, like the docstring rule).
- **Per call:**
  1. `dry_run` true (the default) → call the function as is (it must not write).
  2. `dry_run` false, no `idempotency_key` argument → use the `Idempotency-Key` request header if present;
     still none → `{ok: false, errors: [IDEMPOTENCY_KEY_REQUIRED]}` without calling the function.
  3. Otherwise → `idempotency.run_once(spec.method, key, args, call)`.
- The audit row records `replayed` (new Check on Vecto Tool Call) when the store returns a replay.

### Preview shape (`vecto/services/preview.py`)
```python
def preview(*, changes: list[dict], money: dict | None = None, notifications: list[str] | None = None) -> dict
    # {"changes": [{doctype, name, field, from, to}], "money": {currency, sell_delta, buy_delta,
    #  margin_delta} | None, "notifications": ["who is told what"]}
```
Every write tool's dry-run result includes `preview`; the commit result includes the same `preview`
(what was done). `transition` fills `changes` with the status change; `money` and `notifications` are
empty until billing and notifications exist.

### `vecto.api.load.transition`
- Remove its own `IDEMPOTENCY_KEY_REQUIRED` branch (the registry does it).
- Add `preview` to its result.
- Behaviour visible to callers is otherwise unchanged; the Desk button keeps working.

## Acceptance criteria
- [ ] A write tool without `dry_run=True` default or without `idempotency_key` fails to register.
- [ ] Commit without a key (argument or header) → `IDEMPOTENCY_KEY_REQUIRED`, function not called.
- [ ] `Idempotency-Key` header works over REST when the argument is absent.
- [ ] Same key + same args → first response with `replayed: true`; function called once (REST, MCP, chat).
- [ ] Same key + different args → `IDEMPOTENCY_CONFLICT`; nothing changes.
- [ ] Keys are per user: user B reusing user A's key is a fresh call.
- [ ] A failed commit (error or `ok: false`) stores no key; a corrected retry with the same key works.
- [ ] Two concurrent commits with one key act once (simulated with a forced duplicate insert).
- [ ] Expired keys are deleted by the daily job; unexpired ones are kept.
- [ ] Nobody can create, edit or delete a Vecto Idempotency Key through Desk, REST or `/api/v2/mcp`.
- [ ] `transition` dry run and commit both return `preview.changes` with the status change.

## Tests to write
- `vecto/tests/test_idempotency.py`: first call, replay, conflict, per-user scope, failure stores nothing,
  concurrent insert, key length, cleanup job.
- `vecto/mcp/test_registry.py`: write-contract registration checks; header fallback; key required;
  `replayed` in the audit row.
- `vecto/agent/doctype/vecto_idempotency_key/test_vecto_idempotency_key.py`: permissions.
- `vecto/tests/test_mcp_contract.py`: `transition` commit twice with one key through `/api/v2/mcp` →
  one Load Status Log row, second response `replayed: true`.

## Notes for the implementer
- Canonical JSON for the hash: `json.dumps(args, sort_keys=True, default=str, separators=(",", ":"))`.
- Use `IGNORE_TEST_RECORD_DEPENDENCIES = ["User"]` in the new DocType test module (see 0005).
- Diff budget: < 400 lines excluding DocType JSON. If over, split: (1) store + DocType + cleanup,
  (2) registry contract + preview + transition.

## Open questions (Anupam)
- Retention default: 24 hours? Stripe keeps keys for 24 h; longer helps slow agent retries but grows the table.
- Should `dry_run` calls also be recorded under the key (so a preview and its commit are linked in the
  audit), or is linking through the Vecto Tool Call `idempotency_key` column enough?
