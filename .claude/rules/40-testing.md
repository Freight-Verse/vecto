---
paths:
  - "vecto/**/tests/**"
  - "vecto/**/test_*.py"
  - "frontend/**/*.test.ts"
---
# Testing expectations

- Each service function: happy path, permission denied, invalid input, idempotent replay (writes).
- Each MCP tool: schema snapshot, dry-run vs commit, error code shape.
- Load lifecycle: every allowed transition and at least one illegal transition per state.
- Keep tests deterministic: freeze time, no real network (mock integrations/).
- For a fix found in review, add a test that fails without the fix.
- Cover the repeated review findings that apply (rules 10 and 30): a stale response, a live refresh during an edit,
  a create with defaults off, hidden rows kept, never-saved Single fields, ties, a Website User reading.
