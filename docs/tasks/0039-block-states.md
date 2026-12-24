# Task 0039: Block states: updated, couldn't load, report problem, not installed, no access
Issue: none yet (F-028 Composable UI) · Branch: `feat/0039-block-states` · Phase: v0.2 · Modules: SPA
(`frontend/src/components/space/`), `services/`, `api/ui.py`
Depends on: 0023 (registry and Space), 0024 (bindings), 0025 (Home cards), 0031 (realtime).
Boards: 213, 213a, 213b, 214, 214a, 215, 215a, 216, 217, 217a, 218 (`mockups/shell`).

## Goal
A block that can't show says why in words a dispatcher understands, and the rest of the page keeps working. After a
deploy, people are told to reload instead of seeing an error; when something really breaks, they can try again or
report it to their own admins in one step.

## What exists today (facts)
- `BlockHost.vue` shows one placeholder for every problem: a failed import of the block's code, a render error and a
  component missing from the registry all read "Component unavailable". `no_access`, `needs_update` and
  `needs_context` come from the server (`ui_spaces.space_for_user`).
- A failed dynamic import after a deploy (old page, new files) is the most common cause today.
- Component IDs start with their app's name (manifest schema), so a missing component names its app.
- Boot carries `vecto_version`; the built page `vecto/www/vecto.html` names the entry file with a content hash.

## Decisions (maintainer, 2026-12-24)
1. Report Problem saves a Frappe **Error Log** on the site and sends an **in-app notification** to TMS Admins and
   System Managers. Nothing leaves the site; no record data is sent (board 215).
2. "Vecto was updated" shows when a block's code file fails to load, **and** when the SPA's build differs from the
   server's (checked on focus, on realtime reconnect and every few minutes). Several blocks needing the new version
   show one bar at the top of the workspace (213b) instead of boxes.

## In scope
- **One block-state component** (`components/space/BlockState.vue`) for every state, in two sizes: page (213–217a)
  and card (218, Home). Layout: icon tile, title naming the block, one line, actions, folded Technical Details.
  - **Vecto Was Updated** (213): info tone, `role="status"`, Reload Page. With unsaved edits on the page (213a), a
    warning line names them ("Load L-00042 has 2 unsaved fields"); Reload stays available.
  - **New version bar** (213b): one bar under the top bar, Reload; each affected block then reads "<Block> shows
    after reload".
  - **Something Went Wrong** (214, 214a): "<Block> couldn't load", danger tone, `role="alert"`, Try Again (primary),
    Report Problem, Copy Details (icon button). Technical Details: component, component version, app version and
    build, page and path, time (system time zone), error, attempts.
  - **Repeated failure** (216): after two failed tries the line reads "Still not working. Report it so an admin can
    look." and Report Problem becomes primary.
  - **Not Installed** (217): neutral, "<Block> isn't installed", names the app from the component ID; no Try Again.
  - **No Access** (217a): neutral, names the user's role(s) and says to ask a TMS Admin; no Try Again.
  - Raw error text appears only inside Technical Details.
- **Report Problem dialog** (215, 215a): the details above, read-only, plus an optional "What were you doing?";
  Send Report; the toast gives the Error Log reference.
- **Unsaved changes registry**: a small composable pages use to say they hold unsaved edits (label and count);
  wired for the Load form and Settings · Vecto Settings first.
- **Build check**: the server's build ID (the entry file hash from `vecto.html`) in boot and from a read; the SPA
  compares it with its own.
- Service `services/ui_reports.py`: `report_problem(details, note)` and `build_id()`.
- Methods in `vecto/api/ui.py`: `report_problem` (POST) and `build` (GET). Whitelisted for the SPA only, **not**
  `@vecto_tool`: a crash report isn't a business action for MCP or chat.

## Out of scope (do NOT build)
- Sending reports outside the site (email, GitHub issues, a vendor service).
- Error states inside a block's own data (each screen keeps its ErrorState for failed reads).
- Automatic retries, offline mode, a service worker.
- `beforeunload` prompts for unsaved edits.

## Design
- **Service** `services/ui_reports.py`:
  - `report_problem(details: dict, note: str | None) -> {reference}`: System Users only (Website Users refused).
    Takes only the known technical keys (component, component_version, app_version, build, page, path, time, error,
    attempts); each value trimmed (error 4,000 characters, note 1,000); anything else dropped. Saves an Error Log
    (`frappe.log_error`, title "Vecto block: <component>") and notifies enabled users with TMS Admin or System
    Manager (Notification Log, the details in the body so an admin without Error Log access can read them).
    Rate-limited per user (Frappe `rate_limit`, e.g. 10 an hour).
  - `build_id() -> str`: the entry file hash from `vecto/www/vecto.html`, cached per process.
- **API** `vecto/api/ui.py`: `report_problem(details, note)` POST; `build()` GET → `{build}`. Boot adds `build`.
- **SPA**:
  - `components/space/BlockState.vue` (presentational, the states above); `BlockHost.vue` maps its causes to them:
    import failure → updated; render error → couldn't load (attempts counted, Try Again re-mounts); registry
    `unavailable` → not installed; `no_access` → no access; `needs_update` → updated.
  - `src/build.ts`: the page's own build ID, the check and a `stale` flag; `App`/workspace shows the bar when stale or
    when two or more blocks report updated.
  - `src/unsaved.ts`: `useUnsaved(label, count)` and `unsavedSummary()`.
  - `ReportProblemDialog.vue`.
- **Patches:** none.

## Acceptance criteria
- [ ] Given a block whose code file fails to load, when the page shows it, then it reads "Vecto was updated" with
      Reload Page, not an error.
- [ ] Given the server's build differs from the page's, then one bar asks to reload and blocks needing new code say
      they show after reload.
- [ ] Given unsaved edits on the Load form, the updated state names them before Reload.
- [ ] Given a render error, Try Again re-mounts the block; after two failures Report Problem is primary.
- [ ] Report Problem saves an Error Log with only the technical details and the note, notifies TMS Admins and
      System Managers, and the toast shows the reference.
- [ ] A Website User or Guest can't report; reports past the rate limit are refused.
- [ ] A missing component names its app; a block the role can't see says so; neither offers Try Again.
- [ ] Home cards show the same states at card size (218).

## Tests to write
- `vecto/tests/test_ui_reports.py`: report saved with only allowed keys, values trimmed, notifications to TMS Admin
  and System Manager users only, Website User refused, rate limit, build ID read from the page.
- Frontend: `blockState.test.ts` (each state's text, tone, actions and roles), `BlockHost` cause → state mapping,
  attempts and the primary switch, `build.test.ts` (stale detection), `unsaved.test.ts`,
  `reportProblemDialog.test.ts` (sends only the details shown).

## Notes for the implementer
- Keep the state names as data (`BlockState` union), not copy in several components.
- Times in Technical Details are in the system time zone with their offset (AGENTS §4, the #258 finding).
- Copy Details copies the same text the report sends.

## Open questions
- Error Log is readable by System Managers only by default. Should TMS Admins get read access to Error Log
  (a role permission set on install), or is the notification body enough?
