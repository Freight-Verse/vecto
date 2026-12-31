# Task 0050: Vecto AI models, personal keys and usage
Issue: FEATURE_REGISTRY F-021 (Vecto AI chat: later boards) · Phase: v0.2 · Modules: Vecto AI (models, personal
keys), Vecto (TMS Settings), `vecto/integrations/llm.py`, `services/`, `api/`, `frontend/`
Depends on: 0046 (Flow models, litellm, routes, consent), 0049 (chat core, token counts per answer), ADR-0003
(preview, then confirm with one key), ADR-0004 (frontend), ADR-0007 (MCP and tools).
Boards: `vecto-ai` 123 (choose a model: company models and My Models), 125 (Settings → AI Models, with personal
keys), 128 (daily company tokens used up), 132 (My AI Models), 133 (My AI Usage), 134 (Settings → AI Usage),
179 (Connect Anthropic: tested, choose models), 183 (Connect an OpenAI-compatible URL: couldn't connect),
184 (Connect a provider: preview, then confirm).
Three PRs: `feat/0050-ai-models`, then `feat/0050-personal-keys`, then `feat/0050-ai-usage`.

## Goal
A TMS Admin connects a model provider and chooses who can use which model inside Vecto, without opening Frappe's
own settings. People who are allowed can add their own key and use its models, billed to them. Admins and each
person can see how many tokens Vecto AI used, and a daily limit per person keeps company spending in check.

## What exists today (facts)
- Models and keys live in Frappe Flow: **Flow Provider** (`provider`, `enabled`, `api_key` Password, `base_url`;
  write: System Manager only) and **Flow Model** (`title`, `enabled`, `embedding`, `provider`, `model_id`,
  `context_window`, `api_key`, `base_url`, `extra_params`, `roles`; write: System Manager only).
- `integrations/llm.py` calls three routes (`anthropic`, `openai`, `custom_openai`) with the agreed-route check,
  no logging and no caching (brief 0046).
- Chat (brief 0049): a person may use an enabled Flow Model whose roles include one of theirs (no roles = TMS
  Admins only); TMS Settings has Chat Model (the default), Chat Sends Data to the Provider, Max Tool Calls and
  Max Tokens per Answer. Each Vecto AI Message records `input_tokens`, `output_tokens` and `model`;
  `services/chat.tokens_today(user)` sums today's tokens in the site's time zone.
- Settings → Vecto AI exists (Chat Model, data switch, limits). Not Set Up (177) sends a TMS Admin there and links
  to Flow's Settings → Models.

## Decisions (maintainer, 2026-12-31)
1. **Providers: the three Vecto calls today.** Connect Anthropic, OpenAI and an OpenAI-compatible URL (boards
   179, 183, 184). Azure OpenAI, Amazon Bedrock and Google Vertex AI (boards 180–182) come in a later brief: each
   needs its own credentials and security review. Their tiles on the Connect screen are not shown yet.
2. **Models and keys stay in Frappe Flow.** Vecto's screens write Flow Provider and Flow Model; there is no second
   copy of a company key.
3. **Personal keys: a Vecto AI Personal Key DocType.** One record per person and provider, the key in a Password
   field, readable only by its owner (not TMS Admins, not System Managers). A TMS Admin turns personal keys on and
   picks the roles that may add them (board 125). An answer from a personal model uses that key; the AI Audit Log
   and usage mark it Personal.
4. **Limit: daily tokens per person, company keys only.** Settings: Daily Tokens per User. Personal keys don't
   count against it. When it's used up, chat shows board 128 until midnight site time. Usage screens: Settings →
   AI Usage (134) for admins, My AI Usage (133) for each person, from the token counts answers already record.
5. **Three PRs:** models and connecting; personal keys; usage and the limit.

## Proposals (for the maintainer's OK)
- **Who may connect a provider: TMS Admins** (board 179 says so). Flow Provider and Flow Model allow writes only
  to System Managers, so Vecto's service checks the TMS Admin role itself and writes them with
  `ignore_permissions=True`, with a comment and a DECISION_LOG row (no ADR needed: it's the same pattern as other
  Settings writes). System Managers keep Flow's own screen.
- **What Flow Model can't hold goes on a Vecto AI Model row** (module Vecto AI, one per Flow Model, UUIDv7,
  `track_changes`): `flow_model` (Link, unique), `tag` (Best, Balanced, Fast; fixed, translatable: it describes
  the model, not a business's words), `note` ("Shown under the name"), `reads_files` (Check, for a later brief),
  `sort_order`, and `default_for` (Table MultiSelect of roles: the default model for those roles). Who can use a
  model stays Flow Model's `roles`.
- **Connect a provider (179, 183, 184)**, a dialog from Settings → AI Models (Add Provider) and from Not Set Up
  (177):
  - pick Anthropic, OpenAI or OpenAI-Compatible (base URL, which must be https, plus an optional key)
  - **Test Connection** calls the provider's model list with the key (`integrations/llm.py`, a short timeout, no
    logging); it shows Connected with the models found, or board 183's problem (key refused, URL unreachable,
    not an OpenAI-style answer)
  - the models found are listed with Tag and Tools (whether the route can call tools); the admin turns models on
    and picks the default for everyone
  - **Preview Changes** (184) shows: provider, key (Set, hidden), models turned on, default, who can use (TMS
    Admin only until roles are added), what's sent to the provider, and the daily limit; **Connect** saves Flow
    Provider, the Flow Models and their Vecto AI Model rows with one idempotency key
  - The key is never sent back to the browser after saving; screens show `••••••••` and its last four characters.
- **Settings → AI Models (125)**, a new Settings page under "Vecto AI":
  - **Providers** as cards: name, Connected / No Key / Off, active models, the key's last four, Test Connection,
    Fetch Models (adds newly offered models, off), Add Key / Replace Key, Turn Off
  - **Models People Can Choose:** model, provider, model ID, tag, who can use, default for, active, ordered; the
    side form edits display name, tag, note, who can use, and default for, with a preview before saving
  - **Chat Defaults:** the default model (today's Chat Model), "If a Provider Fails" (Show the problem, or Try the
    next active model and say so), "Let people choose a model", Daily Tokens per User, Tool Calls per Answer
  - **Personal Keys** (PR 2): "Let people add their own keys" and the roles that may
- **The model picker (123)** in the composer: Company (models the person's roles allow, with tag and note; models
  they can't use shown greyed with the role they need) and My Models (PR 2). Hidden when "Let people choose a
  model" is off.
- **Personal keys (PR 2), My AI Models (132)** under a new "Personal" group in Settings, for people whose roles
  may add keys:
  - Company Models You Can Use (read only)
  - Your Own Keys: Add Key (provider: Anthropic or OpenAI; Test; the models found, each turned on or off; a model
    the company already gives them is hidden by default), Test, Remove Key (with a preview)
  - What Changes With Your Own Key (fixed text, as on the board)
  - Your Defaults: Start New Chats With; If Your Key Fails (set by the admin: use the company default for that
    message, or show the problem)
  - **Vecto AI Personal Key:** `person` (owner), `provider_kind`, `api_key` (Password), `base_url` (empty for the
    two public routes), `models` (child rows: model ID, title, on), `last_tested`. Owner-only by a permission query
    and `has_permission`; saved only through the service. Removing the key deletes the record.
  - When personal keys are turned off, or a person loses the role, their keys stay but aren't used, and My Models
    disappears from the picker.
- **Usage (PR 3):**
  - Vecto AI Message gets `key_kind` (Company or Personal); the AI Audit Log entry of a chat's tool call shows it.
  - **Settings → AI Usage (134)**, TMS Admins: period (Today, Last 7 Days, Last 30 Days, This Month), All /
    Company / Personal keys, tiles (tokens, answers, people using Vecto AI, personal-key tokens), tokens per day,
    By Model, By Person (company and own-key tokens, most used model), Export CSV.
  - **My AI Usage (133)**, each person: the same for themselves only, with today against the daily limit.
  - **Used up (128):** before calling a company model, the service checks today's company tokens against Daily
    Tokens per User and refuses with `DAILY_LIMIT` (the message names when it resets). The composer shows the
    board's banner: Use My Models (when they have a personal key) and Ask for More (a notification to TMS Admins
    with their name and today's use). An answer already running may finish past the limit; the next one is
    refused.
- **Tools** (thin, in `vecto/api/ai_models.py`, `vecto/api/ai_keys.py`, `vecto/api/ai_usage.py`), all with
  dry_run and idempotency_key for writes:
  - `ai_models.providers` (R, TMS Admin), `ai_models.test_provider` (R, TMS Admin; nothing saved),
    `ai_models.connect` (W), `ai_models.save_model` (W), `ai_models.save_defaults` (W),
    `ai_models.set_provider_key` (W), `ai_models.fetch_models` (W, adds models off)
  - `ai_keys.mine` (R, own), `ai_keys.test` (R, own), `ai_keys.save` (W, own), `ai_keys.remove` (W, own, with a
    preview), `ai_keys.save_defaults` (W, own)
  - `ai_usage.summary` (R: TMS Admin for everyone; anyone for themselves), `ai_usage.ask_for_more` (W)
  - Key and URL arguments are redacted in the AI Audit Log, as other secrets are.
  - These tools are not offered to the chat model.

## Out of scope (do NOT build)
Azure OpenAI, Amazon Bedrock and Google Vertex AI (boards 180–182); files in chat and "Reads Images and PDFs"
beyond storing the flag; suggested actions (122, 126); scheduled AI jobs (135); save as report (185); per-role or
company-wide budgets, money amounts and prices; billing personal-key use; Share on board 129.

## Acceptance criteria
- A TMS Admin connects Anthropic, OpenAI or an OpenAI-compatible URL from Vecto, sees the models found, turns
  some on and picks a default, after a preview; a person who isn't a TMS Admin is refused.
- A key is never returned to the browser or written to a log or the audit; only its last four characters show.
- A bad key or URL shows board 183's problem and saves nothing.
- People see only the models their roles allow; a role's default model is used when they don't pick.
- With personal keys on, a person in an allowed role adds a key, tests it, and chats with its models; nobody else
  can read the key, including TMS Admins and System Managers, in the screens, Desk and REST.
- Company tokens past Daily Tokens per User are refused with `DAILY_LIMIT` until midnight site time; personal-key
  answers aren't counted or refused.
- Settings → AI Usage shows everyone's use to TMS Admins; My AI Usage shows a person only their own.

## Tests to write
- Service: connect (dry run writes nothing; commit writes Flow Provider, Flow Models and Vecto AI Model rows;
  replay), test_provider with a fake provider (ok, key refused, unreachable, not OpenAI-style), refused for other
  roles, the https rule, keys never in results or the audit, save_model and defaults, fetch_models adds models off.
- Personal keys: owner-only reads (another person, a TMS Admin, a System Manager, a Website User refused), the
  role and on/off rules, chat uses the personal key, a key that fails falls back or shows the problem per setting.
- Usage and the limit: sums by period, key kind, model and person in the site's time zone; DAILY_LIMIT before the
  call, at midnight, and not for personal keys; ask_for_more notifies TMS Admins.
- Contract tests for every new tool; `vecto.mcp.test_registry`.
- Frontend: the Connect dialog (test, problem, preview, connect), AI Models page states, the picker groups and
  greyed models, My AI Models, the usage pages, the 128 banner; stale answers dropped.

## Notes for the implementer
- Reuse `integrations/llm.py`'s route check for the model list calls; add a `list_models(route, key, base_url)`
  with a short timeout and no logging.
- Flow Provider and Flow Model writes go only through the service (decision 2 and the first proposal).
- Build screens per `.claude/skills/vecto-ui-component`; Settings pages follow the existing Settings layout.

## Open questions
- None at approval (maintainer, 2026-12-31: decisions and proposals approved).
