# Task 0004: CI and repo guardrails
Issue: #3 · Branch: `feat/0004-ci` · Phase: M0 · Module: — (devops)
Depends on: nothing. Can run in parallel with every other M0 brief.

## Goal
Every PR into `develop` or `main` is checked automatically: lint, format, a fresh install with migrate,
the full test suite, and the authorship rules in AGENTS.md §1. A red check blocks the merge.

## In scope
- `.github/workflows/ci.yml`: lint + server tests + fresh-site migrate.
- `.github/workflows/attribution.yml`: authorship and trailer check.
- `.github/scripts/check_attribution.py` (or a small shell script) used by that workflow.
- `pyproject.toml`: `requires-python = ">=3.14,<3.15"`, ruff `target-version = "py314"`, Frappe pin
  comment `frappe >=16.54.0,<17` (bench installs it; the pin documents the floor, ADR-0007).
- README "Development" section: how to run the same checks locally.

## Out of scope (do NOT build)
- Branch protection, squash-only and default-branch settings: repo settings, done by Anupam in GitHub.
  List the required check names in the PR description so they can be selected.
- Claude GitHub review workflow (needs a secret and a decision; separate brief).
- Frontend lint/tests: `frontend/` doesn't exist yet. Brief 0008 adds its own job.
- Release workflow, version bumps, Docker images (#69).

## Design
### `ci.yml`
- Triggers: `pull_request` to `develop` and `main`; `push` to `develop`. `concurrency` cancels older runs on the same ref.
- Job **lint** (no bench): Python 3.14; `ruff check vecto` and `ruff format --check vecto`; `pre-commit run --all-files`
  limited to the hooks that don't need Node (or install Node 24 and run all).
- Job **tests** (needs lint):
  - Services: MariaDB 11.8 and Redis (versions as in Frappe v16's own CI; check `apps/frappe/.github/workflows/_base-server-tests.yml`).
  - Python 3.14, Node 24. Cache pip and yarn.
  - `bench init --frappe-branch version-16 --skip-assets`, `bench get-app erpnext --branch version-16`,
    `bench get-app vecto $GITHUB_WORKSPACE`.
  - Fresh site `test_site` with `allow_tests`; `bench --site test_site install-app erpnext vecto`.
  - `bench --site test_site migrate` (proves patches and `after_migrate` run on an installed site).
  - `bench --site test_site run-tests --app vecto` (fail on any error).
  - Timeout 45 min.
- Pin Frappe/ERPNext to the `version-16` branches, not tags; note in the README that CI tracks the
  latest v16 so breakage shows up early.

### `attribution.yml`
- Trigger: `pull_request` (opened, synchronize, edited, reopened) to `develop` and `main`.
- Fail when **any** of these hold:
  1. A commit in the PR has an author or committer email/name matching a bot or agent
     (`[bot]`, `noreply@anthropic.com`, `claude`, `cursor`, `copilot`, `devin`…: list kept in the script).
  2. A commit message contains a trailer `Co-authored-by:`, `Reviewed-by:`, `Made-with:`, `Generated-by:`
     (case-insensitive), or the text `Generated with` + a tool name.
  3. The PR title or body contains any of the above.
- Exceptions: none. Dependabot is not enabled; if it is later, the allow-list is a separate decision.
- Output: one line per violation (commit SHA or "PR body") and the rule it broke.
- Read-only token (`permissions: contents: read, pull-requests: read`).

## Acceptance criteria
- [ ] A PR with a ruff error fails **lint**; a format-only diff fails **lint**.
- [ ] A PR whose new test fails, fails **tests**; a passing PR goes green in under 45 min.
- [ ] A broken patch or `after_migrate` error fails **tests** at the migrate step.
- [ ] A commit with `Co-authored-by:` (any case) fails **attribution**, and so does the same text in the PR body.
- [ ] A commit authored by `x[bot]` fails **attribution**.
- [ ] A clean PR from a human author passes all three checks.

## Tests to write
- Unit tests for the attribution script with fixture commit messages and PR bodies (pytest, run in the lint job;
  they don't need bench).
- Prove the workflows by opening the PR itself: it must go green. Paste the run links in the PR.

## Notes for the implementer
- Start from Frappe's `bench new-app` CI template and Frappe's `_base-server-tests.yml`; keep only what we need.
- Local Node is 18 on some dev machines; Frappe v16 needs Node ≥ 24. Mention it in the README.
- No secrets are needed for any job here.
