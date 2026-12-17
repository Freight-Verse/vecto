# Connect an AI client to Vecto

Vecto doesn't run its own MCP server. Frappe v16 serves one at `https://<your-site>/api/v2/mcp`, and every
Vecto action is reachable through it (ADR-0007). This guide connects Claude Desktop, Claude Code or any
MCP client that supports Streamable HTTP.

## 1. Turn MCP on (site admin)

1. **System Settings → AI Agents → Enable MCP.**
2. Check **Agent Instructions** on the same page. Vecto fills it on install with guidance for agents (use
   `vecto.api` methods, preview before writing, never edit load status directly). Edit it if you want; Vecto
   never overwrites your text.

Only Desk users can connect. Portal users (customers, carriers) have no MCP access.

## 2. Choose how the client signs in

| Method | When | Setup |
|---|---|---|
| **OAuth** (recommended) | People connecting their own client | **OAuth Settings → enable Dynamic Client Registration**. The client opens a browser window; the user signs in and approves. |
| **API key and secret** | Scripts, CI, a shared service user | **User → API Access → Generate Keys** for the user the agent should act as. Send `Authorization: token <api_key>:<api_secret>`. |

Either way, **the agent acts as that user**: it sees and changes only what that user's roles allow.
Give automation its own user with the narrowest roles it needs (the `Vecto Agent` role is planned).

## 3. Add the server to your client

**Claude Code**
```bash
# OAuth: Claude Code opens the sign-in page on first use
claude mcp add --transport http vecto https://<your-site>/api/v2/mcp

# API key and secret
claude mcp add --transport http vecto https://<your-site>/api/v2/mcp \
  --header "Authorization: token <api_key>:<api_secret>"
```
Use `--scope local` (the default) so the server and any key stay out of shared project config.

**Claude Desktop:** Settings → Connectors → **Add custom connector**, paste
`https://<your-site>/api/v2/mcp`, then sign in when asked.

**Other clients:** point them at the same URL with Streamable HTTP and either OAuth or the
`Authorization` header above.

## 4. Check it works

Ask the agent: *"Find Vecto methods for loads."* It should call `search_methods` and list
`vecto.api.load.search`, `vecto.api.load.get`, `vecto.api.load.allowed_transitions` and
`vecto.api.load.transition`. Then: *"Show loads in transit."*

## What agents can and can't do

- **Reads** (`search`, `get`, `allowed_transitions`) run read-only; nothing they do is saved.
- **Writes** (`transition`, and every write method that follows) return a **preview** first. The agent should
  show it to you and commit only after you confirm, with an idempotency key; retrying the same key never
  acts twice.
- **Guards hold on every path**, including Frappe's generic `create_document` / `update_document` /
  `delete_document` tools:
  - load status changes only through the lifecycle;
  - the status log is append-only;
  - load, tender and trip numbers can't change once set;
  - rates and accessorials lock once a load reaches Billing;
  - audit and idempotency records can't be created, edited or deleted by hand.
- **Every Vecto call is audited** in **Vecto Tool Call**: tool, user, source (`mcp`, `chat`, `api`), result,
  duration, redacted arguments. Users see their own calls; System Manager and TMS Admin see all.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `404` or "MCP is disabled" | **Enable MCP** is off in System Settings. |
| `401` / `403` | Wrong key or secret, the user has no Desk access, or OAuth isn't approved. |
| "API discovery cache is being generated" | First `search_methods` call after a deploy; retry in a few seconds. |
| A write returns `IDEMPOTENCY_KEY_REQUIRED` | The agent tried to commit without a key; it should resend with `dry_run=false` and a new key. |
| A change returns `USE_LIFECYCLE`, `MONEY_LOCKED` or `STATUS_LOG_APPEND_ONLY` | A guard stopped a direct edit. Use the Vecto method (e.g. `vecto.api.load.transition`) instead. |
