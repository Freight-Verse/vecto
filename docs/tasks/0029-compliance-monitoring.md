# Task 0029: daily FMCSA re-checks and compliance change alerts
Issue: #59 (part of epic #54) · Branch: `feat/0029-compliance-monitoring` · Phase: v0.2 ·
Modules: Vecto Carrier (Compliance Region, Compliance Event, Compliance Run), Vecto (`services/`, `vecto.api.carrier`,
`vecto.api.compliance_region`, `tasks`), UI (`frontend/`)
Depends on: 0027 (FMCSA check), 0028 (compliance gate), 0011 (notifications), ADR-0005 (regional compliance),
[`CARRIER_COMPLIANCE.md`](../integrations/CARRIER_COMPLIANCE.md) "Monitoring".
Canvas: boards 165–175 (vecto-UI-mockup #7; see decision 8).
Parts: 1 server (DocTypes, patch, services, tools, message dates); 2 UI (boards 165–175), after part 1 is merged.

## Goal
Vecto re-checks active carriers against FMCSA every day. When a carrier's standing changes (authority revoked, out of
service, back in service), it records the change and tells the people who need to know, before anyone tenders or
dispatches with that carrier.

## What exists today (facts)
- `compliance_check.check_carrier(carrier, dry_run, force)` asks FMCSA, or reuses a Found check younger than the
  region's `freshness_hours`. It stores a Compliance Snapshot (Found, Not Found or Error) and updates the carrier's
  registry fields. It runs only when someone clicks Check FMCSA, or inline in the 0028 gate.
- `check_summary` already lists each check's `changes` against the Found check before it. Nothing stores those
  changes or tells anyone.
- The compliance state (Compliant, Expiring, Review, Blocked) is computed from the carrier's fields
  (`carrier.compliance_map`). After a check, new tenders and dispatches already follow the new state through the gate.
- Notifications: the SPA's bell lists the user's Notification Log entries (0011). The scheduler has `hourly` and
  `daily` jobs in `hooks.py`.
- The carrier has no owner field. Loads have `dispatcher`.
- From the dev site's network FMCSA refuses every call (Q45). Tests use recorded answers anyway.

## Decisions
Answered on 2026-12-20: 1, 3, 4, 5 and 6 as proposed; 2, 7, 8 and 9 with the changes below. Canvas:
boards 165–175 (vecto-UI-mockup #7): 165–167 history and notifications, 168–175 the region screen (extends 100).
1. **Which carriers are re-checked.**
   - **Decided:** every carrier with status Active and a USDOT or MC, in a region that is enabled with a key. Oldest
     check first, skipping checks younger than `freshness_hours`. A new region field, Daily Check Limit (default
     500), caps the calls per run; the rest wait for the next day.
2. **When it runs.** **Decided:** once a day, on the `daily_long` scheduler event, as a background job. A region
   field, Re-check Daily (Check, default on), turns it off per region. One call at a time, with the region's timeout.
   - **Run Now:** a TMS Admin or System Manager can also start the same run for one region by hand (the region
     screen, decision 8). It is enqueued like the daily run, with the same limit and freshness skip, and only one run
     per region at a time; a second Run Now while one is going says so. The region shows the last run: when, who
     started it (Daily Check or the person), how many carriers were checked, changed and failed, or why it stopped.
3. **What counts as a change** (a Compliance Event).
   - **Decided:** a new DocType, Compliance Event (Vecto Carrier, UUIDv7, read-only to users): carrier, region,
     snapshot, previous snapshot, the fields that changed (`[{field, from, to}]`, the same shape as
     `check_summary`), and the state before and after. One event per Found check that changes any compared
     field, whoever ran the check (daily job, Check FMCSA or the gate), so the carrier's record is complete.
   - Change kinds are fixed codes in code (`STATE_CHANGED`, `OUT_OF_SERVICE`, `BACK_IN_SERVICE`,
     `AUTHORITY_CHANGED`, `ALLOWED_TO_OPERATE_CHANGED`, `SAFETY_RATING_CHANGED`, `INSURANCE_CHANGED`), like error
     codes; they aren't user vocabulary (ADR-0006).
4. **Who is told, and when.**
   - **Decided:** a Notification Log entry when the state gets worse (to Review or Blocked) or recovers (back to
     Compliant), to:
     - every Carrier Manager;
     - the dispatcher of each open load assigned to the carrier (categories Covered, Dispatched, In Transit);
     - whoever sent an open tender to the carrier.
   - Field changes that don't change the state (a new safety rating that is still allowed) are recorded but not
     notified. No email in this brief.
5. **Auto-block** (#59's "optional auto-block per policy").
   - **Decided:** no extra step. The state is already computed from the new answer, so an out-of-service carrier
     is Blocked for new tenders and dispatches at once (0028). The job never changes the carrier's status (Do Not
     Use) and never touches loads already dispatched: the notification asks a person to act. Policies as data stay
     in #55.
6. **Failures.**
   - **Decided:** a carrier whose check fails gets an Error snapshot, as today, and no event; it is tried again the
     next day. When the whole run can't reach FMCSA (the first calls end with `REGISTRY_REJECTED` or
     `REGISTRY_UNAVAILABLE`), the job stops for that region and notifies TMS Admins once that day: "The daily FMCSA
     check couldn't run: …".
7. **Who runs it.** **Decided:** the daily run runs as Administrator, with `checked_by` empty and the source shown as
   "Daily Check". Q14 (a Vecto Agent user) is for AI jobs; this job makes no AI calls. Run Now may be started only by
   a TMS Admin or System Manager; its checks are recorded as run by that person.
8. **UI.** **Decided:**
   - Boards 165–167: the carrier's Check History marks the checks that made an event; the bell shows the
     notifications (the panel becomes 360 px wide for every notification); the carrier's Activity gets one comment
     per event, "Compliance changed: Blocked → Compliant · N people notified".
   - **A region compliance screen in the SPA** (board 100), so TMS users never need Desk for it: the list of
     regions, and for the selected region its settings (enabled, web key, freshness, timeout, can't-operate state,
     require fresh check, re-check daily, daily limit), the carriers affected now, the last run and Run Now. Board
     167's notification opens it. Edits go through a preview, then Confirm (ADR-0003). The web key is write-only: the
     screen shows whether one is set, never the key. Board 100's "Your Rules" table is #55, not this brief.
   - Boards 168–175: Settings · Carrier Compliance in today's SPA (168), unsaved changes (169), the save preview
     (170), replacing the web key (171), Run Now running (172) and already going (173), a stopped run (174), and
     the read-only view for Carrier Managers (175). "When FMCSA Says It Can't Operate" is shown locked (Blocked,
     DECISION_LOG 2026-12-19), not edited here.
   - Region cards come from the Compliance Region records; the boards' "Planned" Canada and Mexico cards aren't
     records and aren't shown until those regions exist (#44).
9. **Tools.** **Decided:** one read tool, `vecto.api.carrier.compliance_events(carrier=None, since=None,
   limit=20, cursor=None)` (`vecto_carrier_compliance_events`), for "what changed with my carriers this week?" in
   chat. The region screen adds `vecto.api.compliance_region.get`, `.update` (write: preview, then Confirm) and
   `.run_now` (write), all limited to TMS Admin and System Manager except `get`, which Carrier Managers can read
   without the key. Both writes take `dry_run` (default true) and an `idempotency_key` (ADR-0003).

## Design
- **Dates in messages** (decided 2026-12-20): every compliance message gives its date in the site's System Settings
  date format (`frappe.utils.formatdate`), not ISO. It is formatted when the message is shown, not stored: the
  Compliance Event keeps the changes, the date and the states, and builds its sentence on read, so a change to System
  Settings applies to old events too. The existing messages from 0022 and 0028 ("Out of service, according to FMCSA
  on …") change the same way in this brief, with their tests. Results keep the ISO `checked_at` for agents. The
  SPA's own dates (`list/format.ts`) don't follow System Settings yet; that is a separate change.
- **DocType** Compliance Event (Vecto Carrier): `carrier` (Link), `region` (Link), `snapshot` and
  `previous_snapshot` (Link Compliance Snapshot), `kinds` (Small Text, codes), `changes` (JSON), `state_before`,
  `state_after` (Data), `notified` (Check). No stored message: it is built on read (see Dates in messages).
  Read for Dispatcher, Carrier Manager, TMS Admin;
  created only by the service. `track_changes` on (AGENTS.md §4), so a later change such as `notified` is in its
  history.
- **Compliance Region:** `recheck_daily` (Check, default 1), `daily_check_limit` (Int, default 500), and read-only
  `web_key_set_on` (Datetime) and `web_key_set_by` (Link User), filled by the service when the key is replaced
  (board 171).
- **DocType** Compliance Run (Vecto Carrier, UUIDv7, `track_changes` on, read-only to users): `region`, `trigger`
  (Daily, Run Now), `started_by`, `started_at`, `finished_at`, `status` (Running, Finished, Stopped), `due`,
  `checked`, `changed`, `failed`, `stop_reason` (error code and message). One Running run per region at a time is
  the lock for Run Now (board 173); a Running run older than a few hours is treated as dead and marked Stopped, so
  a crashed job doesn't block the next one. The screen polls the run while it is Running (board 172) until realtime
  refresh exists (ADR-0010).
- **Patches:** `vecto/patches/v0_2/compliance_monitoring_defaults.py` sets `recheck_daily = 1` and
  `daily_check_limit = 500` on existing Compliance Regions (AGENTS.md §4: v0.1.x sites need a patch). It leaves a
  region alone if someone has already set a value, and running it twice does nothing more.
- **`services/compliance_monitor.py`** (new):
  - `record_changes(carrier, snapshot, previous, state_before, state_after) -> event | None`, called by
    `check_carrier` after it stores a Found snapshot that changed something.
  - `notify(event)`: decision 4.
  - `run_daily()`: decision 1, 2, 6; enqueued by `vecto.tasks.recheck_carriers` from `daily_long`. Idempotent: a
    second run the same day finds every check fresh and makes no call.
  - `run_now(region, *, dry_run=True)`: TMS Admin or System Manager; refuses when the region is off, has no key or
    has a run going; the commit creates the Compliance Run and enqueues it.
  - `region_summary(region)`: settings (never the key: only whether one is set, when and by whom), the last run,
    and the carriers affected now (active with a USDOT or MC, out of date or never checked, blocked by FMCSA, due
    in the next run).
  - `update_region(region, values, *, dry_run=True)`: TMS Admin or System Manager; the preview lists each change and
    its effect (for example how many more carriers become out of date with a shorter freshness window, board 170).
  - `events(carrier=None, since=None, limit, cursor)`: permission-filtered list for the tool and the screen.
- **`services/compliance_check.py`:** after the snapshot, call `record_changes` with the state before and after
  (`compliance_map` is already computed for the preview).
- **Tool** `vecto.api.carrier.compliance_events` (read), catalog row and contract test.
- **UI (part 2):** decision 8, boards 165–175. Route `/settings/compliance` (board 168), for TMS Admin, System Manager
  and Carrier Manager (read-only, board 175).

## Out of scope (do NOT build)
- Policies as data (#55), insurance from open data (#57), other regions (#44).
- Changing a carrier's status or a load automatically.
- Email or SMS alerts; a compliance dashboard.
- A proxy for reaching FMCSA (Q45).

## Acceptance criteria
- [ ] The daily job checks Active carriers with a USDOT or MC whose check is out of date, oldest first, up to the
      limit; carriers with a fresh check, Inactive or Do Not Use carriers, and disabled regions make no call.
- [ ] A check that makes an Active carrier out of service creates one Compliance Event (`OUT_OF_SERVICE`,
      `STATE_CHANGED`, Compliant → Blocked) and notifies Carrier Managers, the dispatcher of its open load and the
      sender of its open tender; a second run makes no event.
- [ ] A check that changes only the safety rating, with the state unchanged, creates an event and notifies no one.
- [ ] Check FMCSA from the carrier page and the gate's check create events the same way.
- [ ] FMCSA refusing the network: the run stops after the first failures and TMS Admins get one notification that
      day.
- [ ] `vecto_carrier_compliance_events` lists only events of carriers the user can read.
- [ ] Run Now by a TMS Admin or System Manager starts one run; a second Run Now while it is going is refused; a
      Dispatcher or Carrier Manager can't start one; a region that is off or has no key can't be run.
- [ ] A run left Running by a crashed job doesn't block the next run.
- [ ] Region update: the preview lists the changes and their effect; the commit is idempotent; the key is never
      returned, only whether it is set and when and by whom it was replaced; Carrier Managers can read, not update.
- [ ] Compliance messages show dates in the System Settings date format, including the 0022 and 0028 messages.
- [ ] The carrier's Activity gets one "Compliance changed … · N people notified" comment per notified event.

## Tests to write
- The patch: an existing region gets both defaults; a second run changes nothing.
- `vecto/tests/test_compliance_monitor.py`: each acceptance row with the recorded FMCSA answers
  (`vecto/tests/fixtures/fmcsa/`); no real network; time frozen.
- `test_compliance_check.py`: an event is made only when a compared field changes.
- `test_compliance_region.py`: region summary, update preview and commit, Run Now, permissions, the stale-run case.
- Tool contract tests for `compliance_events`, `compliance_region.get`, `.update` and `.run_now`.
- Part 2: Vitest for the history marks, the notifications and the region screen (boards 165–175).

## Notes for the implementer
- QCMobile has no change feed, so this is polling (CARRIER_COMPLIANCE.md). Keep the limit and the one-at-a-time calls.
- A daily run that dies mid-way is safe to restart: the carriers it did are fresh.
