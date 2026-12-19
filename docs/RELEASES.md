# Releases

## Plan
| When | Release | Meaning |
|---|---|---|
| 2026-12-17 | **v0.1.0 Public Preview** | First tagged release. Try it, give feedback; not for production freight yet. |
| 2026-12-19 | v0.1.1 | Three fixes ([notes](releases/v0.1.1.md)). |
| Jan–Mar 2027 | 0.x releases | Adoption, development, continuous improvement, knowledge base and community. |
| When mature | **v1.0.0 Stable** | Decided by demonstrated maturity (real users, upgrade path proven), not a date. |

v0.1.0 contents: the M0 foundation and the load screens (canvas boards 01–14), then as much of the broker flow as
landed before the release (DECISION_LOG 2026-12-15): New Load, Tender and Dispatch,
demo data, invoices from loads, Carriers and Customers, Home and Search. Only merged, tested work is described
as available.

## Versioning
[Semantic Versioning](https://semver.org/). Before 1.0.0, a minor version (0.**x**.0) may contain breaking changes;
each is listed under **Breaking** in the changelog with migration steps. From v0.1.0 on, every schema or data
change that existing sites need ships with a patch (AGENTS.md §4).

## How a release is cut
1. A release PR into `develop` sets `__version__` and moves `CHANGELOG.md` → *Unreleased* under the version with the
   date. Work merged after it and before the tag goes under that version too. `develop` is green.
2. Bring `develop` into `main` with a release branch: one commit on top of `main` with exactly the files of `develop`.
   A direct `develop` → `main` PR fails the Attribution check, which reads every commit in the PR and finds three old
   messages (#116–#118). It would also conflict, because squash merges give the two branches different histories.
   ```bash
   git fetch origin
   git branch release/vX.Y.Z "$(git commit-tree 'origin/develop^{tree}' -p origin/main -m 'Release vX.Y.Z')"
   git push -u origin release/vX.Y.Z
   ```
   Open the PR into `main`. Wait for the checks **and the review comments**; fixes go to `develop` first, then into a
   new release branch. The maintainer squash-merges it. `git diff origin/main origin/develop` must then be empty.
3. Tag `vX.Y.Z` on `main`.
4. GitHub release notes, drafted in [`releases/`](releases/): highlights, **Breaking** changes with migration steps, upgrade command
   (`bench update` / `bench --site <site> migrate`), known limitations.
5. Update [`HANDOVER.md`](HANDOVER.md) and statuses in [`FEATURE_REGISTRY.md`](FEATURE_REGISTRY.md) (Tested → Released).

## Rules
- Never describe planned functionality as available, in release notes, the README or anywhere else.
- Every release states the supported Frappe/ERPNext versions (v16, minimum 16.54).

## First 90 days (January–March 2027)
Run adoption, development, feedback-driven improvement and community/knowledge work in parallel, not as sequential gates. Knowledge repository work is currently on hold. Track preview feedback and upgrade reliability; do not promise stable release dates. See [product strategy](PRODUCT_STRATEGY.md).
