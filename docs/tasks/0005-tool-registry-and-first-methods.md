# Task 0005: Tool registry and first Vecto methods
Issue: #7 · Branch: `feat/0005-tool-registry` · Phase: M0 · Module: Vecto + Agent
Depends on: 0003 merged (lifecycle service and `vecto.api.load.transition`).

> Supersedes the issue text that mentions `frappe-mcp` and a Vecto endpoint: ADR-0007 replaced both with
> Frappe's built-in `/api/v2/mcp`.

## Goal
One decorator turns a thin function in `vecto/api/` into a Vecto tool: whitelisted for REST and Frappe's
`/api/v2/mcp` (`call_method`), registered for the in-app chat as a named tool, audited in a Vecto Tool
Call row, with errors as `{code, message, hint}`. The first read methods let an agent find and inspect loads.

## In scope
- `vecto/mcp/registry.py`: `@vecto_tool`, the in-process registry (`get_tools`, `call_tool`), source
  detection, error mapping, audit.
- `vecto/exceptions.py`: `VectoError`.
- DocType **Vecto Tool Call** (new module **Agent**, `vecto/agent/`).
- `vecto.api.load.search` and `vecto.api.load.get` (new) over new service functions.
- Re-decorate `vecto.api.load.allowed_transitions` and `vecto.api.load.transition` with `@vecto_tool`.
- Contract tests, including one call per tool through `/api/v2/mcp`.
- Tool catalog rows in `docs/MCP_AND_CHAT.md`.

## Out of scope (do NOT build)
- The chat agent, LLM providers, sessions (M1 chat epic). The registry only exposes `get_tools` / `call_tool`.
- Agent Instructions default text, bypass tests for other insert-only DocTypes (brief 0007).
- A general idempotency key store (brief 0006). `transition` keeps its Load Status Log replay.
- New write methods. `get`/`search` don't return money beyond the totals listed below.
- Retention or pruning of Vecto Tool Call rows.

## Design

### `vecto/exceptions.py`
```python
class VectoError(frappe.ValidationError):
    def __init__(self, code: str, message: str, hint: str | None = None): ...
    def as_dict(self) -> dict  # {code, message, hint}
```
`services/status.LifecycleError` becomes a subclass of `VectoError` (no behaviour change).

### `@vecto_tool` (`vecto/mcp/registry.py`)
```python
def vecto_tool(*, read_only: bool, destructive: bool = False, idempotent: bool = False,
               name: str | None = None): ...
```
- **Whitelist** the wrapper (not the inner function) with `frappe.whitelist(methods=["GET"])` when
  `read_only`, else `methods=["POST"]`. Frappe's MCP looks the wrapper up by its module attribute, so the
  wrapper must be what `vecto.api.<noun>.<verb>` resolves to.
- **Name:** `vecto.api.<noun>.<verb>` ↔ chat name `vecto_<noun>_<verb>` (override with `name`).
- **Schema** from type hints + the Google-style docstring `Args:` → JSON Schema; description = docstring
  summary. Registration fails at import if the first docstring line doesn't start with `READ:` or `WRITE:`,
  or if `read_only` and `WRITE:` disagree.
- **Source:** `chat` inside `call_tool`; `mcp` when `frappe.local.request.path` is `/api/v2/mcp`; else `api`.
  Exposed as `registry.current_source()` so adapters pass it to services (e.g. Load Status Log `source`:
  `chat` → `Assistant`, `mcp` → `MCP`, `api` → `API`).
- **Errors:** `VectoError` → return `{"ok": False, "errors": [e.as_dict()]}` for write tools, raise a
  `frappe.ValidationError` whose message is `"<code>: <message>"` for read tools. `frappe.PermissionError`
  and `frappe.DoesNotExistError` pass through unchanged. Never return a stack trace.
- **Audit:** one Vecto Tool Call per call, success or error.
  - Frappe runs GET-only methods read-only and **rolls back** their writes; failed writes roll back too.
    So the audit row is written **outside the request transaction**: `frappe.enqueue(..., queue="short",
    enqueue_after_commit=False)` with the row values. Tests run the job inline.
  - Args are redacted (keys matching `password|secret|token|api_key|authorization`, case-insensitive →
    `"***"`) and truncated to 10 KB.

### Registry API (for the chat epic)
```python
def get_tools() -> list[dict]
    # [{name, method, description, input_schema, annotations: {readOnlyHint, destructiveHint, idempotentHint}}]
def call_tool(name: str, args: dict) -> Any
    # runs the same wrapper in-process with source "chat"; permission checks are the user's own
```

### Vecto Tool Call (module Agent, autoname `hash`, `track_changes`)
| Field | Type | Notes |
|---|---|---|
| tool | Data | chat name, e.g. `vecto_load_search`; indexed |
| method | Data | dotted path |
| source | Select | `chat\nmcp\napi` |
| user | Link User | the caller; indexed |
| status | Select | `Success\nError` |
| error_code | Data | from `VectoError` or the exception class |
| dry_run | Check | from the args, when present |
| idempotency_key | Data | from the args, when present |
| duration_ms | Int | |
| args | JSON | redacted, truncated |
| result_summary | Small Text | first 500 chars of the JSON result, or the error message |

**Insert-only:** no role has write, delete, submit or amend. System Manager and TMS Admin read all;
every other user reads only rows where `user` is themselves (`permission_query_conditions` + `has_permission`).
Rows are inserted by the audit job only.

### Services (`vecto/services/load_query.py`)
```python
def search_loads(*, query=None, status_category=None, shipper=None, carrier=None,
                 pickup_from=None, pickup_to=None, limit=20, cursor=None) -> dict
    # frappe.get_list on Load Order (user's permissions); status_category maps to Load Status names via
    # category, never names in code. Returns {items: [...], next_cursor, has_more}.
def get_load(name: str) -> dict
    # frappe.has_permission read; one summary dict (below).
```
- `query` matches name, `po_number`, shipper, origin and destination (LIKE, parameterised by `get_list`).
- `limit` 1–50 (default 20). `cursor` is opaque (base64 of the last `(modified, name)`); order `modified desc, name desc`.
- Search item: `name, status, status_category, shipper, origin, destination, pickup_date, delivery_date,
  assigned_carrier, url`.
- Get: the search fields plus `load_type, commodity, weight, pieces, po_number, stops [{sequence, stop_type,
  location, scheduled_datetime, actual_datetime}], total_sell, total_buy, margin, currency, docstatus,
  recent_status_log [last 5: {timestamp, status, source, updated_by}], allowed_transitions`.
  `url` = `frappe.utils.get_url_to_form("Load Order", name)`. Currency is the company default currency.

### Methods (`vecto/api/load.py`)
| Method | Chat tool | R/W | Notes |
|---|---|---|---|
| `vecto.api.load.search` | `vecto_load_search` | R | args as the service; `status_category` is an enum of the fixed categories |
| `vecto.api.load.get` | `vecto_load_get` | R | `load` |
| `vecto.api.load.allowed_transitions` | `vecto_load_allowed_transitions` | R | now `@vecto_tool(read_only=True)` |
| `vecto.api.load.transition` | `vecto_load_transition` | W | `@vecto_tool(read_only=False, idempotent=True)`; passes the registry source to the service |

### Module
Add `Agent` to `modules.txt` and create `vecto/agent/` (with `doctype/`).

## Acceptance criteria
- [ ] Each method is callable over REST (`/api/method/...`, GET for reads, POST for writes) and through
      `/api/v2/mcp` `call_method`; `search_methods` with "vecto.api" lists all four.
- [ ] A read call through `/api/v2/mcp` leaves an audit row even though the call is rolled back.
- [ ] A failed write leaves an audit row with `status=Error` and the error code.
- [ ] `get_tools()` returns all four with schema and annotations; `call_tool` audits with `source=chat`.
- [ ] A user without read on a load gets a permission error from `get`; `search` returns only loads they can read.
- [ ] `search` never returns more than 50 rows; paging with `next_cursor` returns each load once.
- [ ] Args with a `password`/`token` key are stored as `***`.
- [ ] A non-admin can't read another user's Vecto Tool Call rows; nobody can edit or delete one (Desk, REST, `/api/v2/mcp`).
- [ ] A method without a `READ:`/`WRITE:` docstring fails to register (import-time error in a test module).

## Tests to write
- `vecto/mcp/test_registry.py`: wrapper is whitelisted with the right HTTP method; schema snapshot for each
  tool; source detection (chat / mcp / api); error mapping for read and write tools; redaction; docstring check.
- `vecto/agent/doctype/vecto_tool_call/test_vecto_tool_call.py`: insert-only and row-level read permissions.
- `vecto/tests/test_load_query.py`: filters, category filter (renamed status still matches), permission
  scoping, limit cap, cursor paging, `get` shape and permission denial.
- `vecto/tests/test_mcp_contract.py` (uses `frappe.mcp.test_utils.McpTestCase`): `search_methods`, one
  `call_method` per tool, read-call audit survives rollback, `transition` dry run vs commit with a key.

## Notes for the implementer
- `frappe.mcp.tools.methods.request_method` shows the GET/rollback behaviour; `McpTestCase.request` shows
  how to call `/api/v2/mcp` in a test (it commits; clean up what you create).
- Keep the wrapper signature identical to the inner function (`functools.wraps`) so `get_method_schema`
  shows the real arguments and docstring.
- Diff budget: < 400 lines excluding DocType JSON. If over, split: (1) registry + Tool Call + re-decorated
  existing methods, (2) `search`/`get` + their tests.

## Open questions (Anupam)
- Audit via an RQ job means a row can lag a second behind the call and is lost if Redis is down. Acceptable,
  or write synchronously on a second database connection instead?
- Should Desk calls (the Change Status button) be recorded as `api`, or get their own `desk` source?
