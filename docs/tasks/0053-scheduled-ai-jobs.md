# Task 0053: Scheduled AI jobs
Issue: FEATURE_REGISTRY F-021 (Vecto AI chat: later boards) · Phase: v0.2 · Modules: Vecto AI (jobs and runs),
`services/`, `api/`, `frontend/`
Depends on: 0025 (Home › Needs Attention), 0048 (AI Audit Log), 0049 (chat core: the answer loop, tools, preview
cards), 0050 (models, usage), 0052 (report answers), ADR-0003 (preview, then confirm with one key), ADR-0006
(configurable vocabulary), ADR-0007 (MCP and tools), ADR-0008 (IDs and numbers).
Boards: `vecto-ai` 135 (Settings · Scheduled AI Jobs, light). The job items in Home › Needs Attention have no board
of their own: they use the Needs Attention list's rows (board 135's note: "changes wait in Home › Needs Attention
until someone confirms").
Two PRs: `feat/0053-ai-jobs-backend`, then `feat/0053-ai-jobs-screens`.

## Goal
A TMS Admin sets up a job: a question for Vecto AI, a schedule, the person it runs as, a model and who gets the
results. It runs on its own, reads with that person's permissions, flags records and drafts changes. Nothing is
written until someone who received it confirms the draft, as themselves.

## What exists today (facts)
- Chat answers run in a background job as the person who asked (`services/chat.py`, `run` and `Answer`), with the
  company's models, the tool registry, limits (Max Tool Calls, Max Tokens per Answer) and the consent switch.
- Write tools in chat are dry runs only; the preview card's Confirm runs the same tool as the person, with the
  preview's key (brief 0049).
- Home › Needs Attention (`load_overview.attention`, `LoadAttention.vue`) is worked out from loads and carriers
  each time; it stores no items.
- Usage is kept per answer in Vecto AI Usage (brief 0050), with `key_kind` Company or Personal.
- The scheduler runs Vecto's tasks from `hooks.py` (hourly, daily, and a 5-minute cron for exception rules).
- Open question Q14 asks who runs scheduled jobs; this brief answers it (decision 1).

## Decisions (maintainer, 2027-01-02)
1. **A job runs as a chosen person, never more.** Each job names a user (board 135's Runs As shows their role). It
   runs with exactly that person's permissions. No service user and no new role. Answers Q14.
2. **Results are stored items in Needs Attention.** A run keeps its answer and its items (flags and drafts) as
   Vecto AI Job Run records. Needs Attention shows them to the job's recipients next to its computed items. Older
   runs stay on the job's page.
3. **Confirm runs as the person confirming.** A draft's Confirm runs the same tool as that person, never as the
   job's person.
4. **Schedules are set choices, in site time:** every 15 or 30 minutes, every hour, daily at a time, weekdays at a
   time, or weekly on a day at a time. One scheduler entry every 5 minutes starts the jobs that are due. A job that
   is still running isn't started again; runs missed while the site was down run once, not once per missed time.
5. **Read, flag, and draft changes.** A job may use read tools, a new tool that adds a record to Needs Attention
   with a note, and write tools as dry runs only: each preview is kept as a draft. Confirm previews again as the
   confirming person with today's data, then saves with one key. The job itself never writes a business record.
6. **Company budget, capped per run.** Jobs use company models only, never personal keys. Their usage shows in AI
   Usage as Scheduled Job and doesn't count against the run-as person's daily limit. Each run has the chat's Max
   Tool Calls and Max Tokens per Answer; a new setting, Max Job Runs per Day (default 200), caps all jobs together.
7. **Recipients are roles, limited by record access.** People holding one of the job's roles see its runs and
   items. An item about a record shows only to people who may read that record. The run's answer text shows only
   to people who may read every record it used; others see only the items they may read.
8. **Lost access: skip and tell admins.** If the person is disabled, loses every role the job needs, or may no
   longer use the model, the run is recorded as Skipped with the reason. The job stays on. TMS Admins get one
   notification per job until someone fixes it.
9. **Runs are kept 90 days.** A daily task deletes runs older than 90 days with their items, unless an item is still
   open. The AI Audit Log keeps every tool call as today.
10. **Two PRs:** backend, then screens.

## Proposals (for the maintainer's OK)
### Backend (PR 1)
- **Vecto AI Job** (module Vecto AI, UUIDv7, `track_changes`, a configurable number such as `AIJ-00001`,
  ADR-0008):
  - `title` (Job), `prompt` (What It Asks Vecto AI, up to 4,000 characters);
  - `schedule` (Select: Every 15 Minutes, Every 30 Minutes, Hourly, Daily, Weekdays, Weekly), `at_time`
    (Time, for Daily, Weekdays and Weekly), `weekday` (Select, for Weekly);
  - `run_as` (Link User), `model` (Link Vecto AI Model: a company model the person may use and that can call
    tools);
  - `recipients` (Table MultiSelect of roles, its own child table as Suggested Actions do, not Has Role);
  - `active` (Check), `next_run` and `last_run` (Datetime, service-owned), `running` (the run in progress, if
    any), `alerted` (Check: the admin notification for lost access was sent).
  - Only TMS Admins and System Managers create, change or delete jobs. Permission to read: those, and the job's
    recipients.
- **Vecto AI Job Run** (UUIDv7, not numbered): `job`, `started`, `finished`, `status` (fixed protocol states, not
  configurable vocabulary: Running, Done, Failed, Skipped; a DECISION_LOG row says why), `reason` (for Skipped and
  Failed), `answer` (text), `parts` (JSON: tool steps and report parts, as chat messages keep them), `model`,
  `input_tokens`, `output_tokens`, and the records it read (`used`, JSON of doctype and name, for decision 7).
  Child table **Vecto AI Job Item**: `kind` (Flag or Draft), `doctype`, `record`, `note` (for a flag), `tool`,
  `args` and `preview` (for a draft), `state` (Open, Confirmed, Dismissed), `settled_by`, `settled_at`.
  Service-owned: a plain Desk or REST save can't change them.
- **Running a job** (`services/ai_jobs.py`):
  - `vecto.tasks.run_ai_jobs` every 5 minutes: for each active job whose `next_run` is due and that isn't
    running, check the person (decision 8) and Max Job Runs per Day, then enqueue one run and set `next_run` to the
    next time after now (decision 4).
  - The run reuses the chat's answer loop (`Answer`) as the job's person: same tools, limits, consent and audit
    (source `job`), with a job-only system prompt ("you run on a schedule; nobody is watching; flag records and
    draft changes, never claim to have changed anything"). Shared code moves into a helper both use, not a copy.
  - Write tools run as dry runs only; each ok preview becomes a Draft item. A commit attempt is refused in code,
    not only by the prompt.
  - Usage goes to Vecto AI Usage with `key_kind` Job and the job's number (decision 6).
- **Tools** (`vecto/api/ai_jobs.py`, catalog rows in `docs/MCP_AND_CHAT.md`):
  - `vecto.api.ai_jobs.flag` (WRITE, offered only inside a job run): adds a Flag item about a record the person may
    read, with a note. Codes: NOT_PERMITTED, INVALID_VALUE, NOT_IN_JOB.
  - `vecto.api.ai_jobs.search` and `get` (READ): jobs with their last run; a job's runs (cursor paging).
  - `vecto.api.ai_jobs.save` and `delete` (WRITE, TMS Admin): add, change, pause or remove a job, with a preview
    that names the person, the model, the recipients and the next run. Codes: NOT_PERMITTED, INVALID_VALUE,
    MODEL_NOT_ALLOWED (the person may not use it, or it can't call tools), NO_ROLES.
  - `vecto.api.ai_jobs.run_now` (WRITE, TMS Admin): starts one run now, outside the schedule (board 135's Run
    Now). RUNNING if one is already running.
  - `vecto.api.ai_jobs.items` (READ): the open items the person may see (decision 7), for Needs Attention.
  - `vecto.api.ai_jobs.confirm` (WRITE): a recipient confirms a Draft. Its dry run calls the draft's tool as them
    with the draft's args and returns that new preview; the commit runs the tool with the preview's key and marks
    the item Confirmed. Codes: NOT_PERMITTED, ALREADY_SETTLED, and the tool's own errors.
  - `vecto.api.ai_jobs.dismiss` (WRITE): a recipient dismisses a Flag or Draft.
- **Settings:** Max Job Runs per Day (TMS Settings, Vecto AI section). AI Usage and My AI Usage show job usage as
  Scheduled Job (the admin page only; a job's usage isn't the person's).
- **The daily clean-up** of runs older than 90 days (decision 9), and the admin notification for skipped runs
  (decision 8).

### Screens (PR 2)
- **Settings › Scheduled AI Jobs** (board 135): the intro line, Add Job, the list (Job, Schedule, Runs As, Model,
  Last Run with its outcome, Next, Active switch with a preview), and the side panel: What It Asks Vecto AI,
  Schedule, Runs As, Model, Send Results To, Last Run with its tool steps and answer, "Jobs run with the person's
  permissions. Any change stops at a preview in Needs Attention.", Run Now and Edit. Add and Edit in a dialog with
  a preview. Loading, empty and error states. The sidebar item shows for TMS Admins and System Managers.
- **Home › Needs Attention:** job items next to the computed ones: a flag shows its record, the job's note and
  Dismiss; a draft shows what it would change and Confirm (which previews again as the person) and Dismiss. A link
  to the run's answer when the person may read it.

## Out of scope (do NOT build)
- Jobs that write without a person's Confirm.
- Personal keys for jobs, or jobs made by people who aren't TMS Admins.
- Cron expressions, time zones per job, or calendars of holidays.
- Sending results by email or chat message (board 135's Send Results To is Needs Attention only here).
- A Vecto Agent service user or role (PHASE_SPEC Known Gaps stays as is).

## Acceptance criteria
- [ ] A TMS Admin adds "Insurance expiring soon", daily at 06:00, running as an Ops Manager user, results to Ops
  Managers; at 06:00 site time it runs once and flags the carriers whose insurance expires within 14 days.
- [ ] The run reads only what its person may read; a Dispatcher-only job can't see Finance records.
- [ ] A draft change is saved only when a recipient confirms it, as that recipient, after a fresh preview; the job
  never commits a write.
- [ ] A flag about a record a recipient can't read doesn't show to them.
- [ ] A disabled person or a model they may no longer use makes the run Skipped, with one admin notification.
- [ ] A job still running isn't started again; a site down for a day runs each missed job once.
- [ ] Job usage shows as Scheduled Job in AI Usage and doesn't count against the person's daily limit.
- [ ] Only TMS Admins and System Managers change jobs, through Vecto, Desk or REST.

## Tests to write
- `vecto/tests/test_ai_jobs.py`: next-run times for each schedule across midnight, weekends and daylight-saving
  days in site time; a missed run runs once; no second run while one runs; Max Job Runs per Day; lost access
  (disabled, no role, model not allowed) skips and notifies once; a run as its person (User Permissions limit
  it); flags and drafts become items; a commit in a job is refused; confirm previews again as the confirmer and
  commits with one key; ALREADY_SETTLED; dismiss; recipients and record access; the 90-day clean-up keeps open
  items; usage as Job; a Website User; contract tests for every tool.
- `vecto/tests/test_chat.py`: the chat still answers the same after the shared loop is moved.
- Frontend: the jobs page (list, side panel, add, edit, pause, Run Now, empty, error) and the job items in Needs
  Attention (flag, draft with Confirm, dismiss).

## Notes for the implementer
- Reuse the chat's `Answer` loop, its limits and consent; move what both need into one place instead of copying.
- Site time through Frappe's own helpers; tests fix the clock.
- Catalog rows in `docs/MCP_AND_CHAT.md`; FEATURE_REGISTRY, CHANGELOG, DECISION_LOG (run statuses are fixed
  states; Q14's answer), OPEN_QUESTIONS (Q14 closed), HANDOVER.
- AGENTS.md's module table (Vecto AI's DocTypes) is the maintainer's to update.

## Open questions
- None at approval (maintainer, 2027-01-02: decisions and proposals approved).
