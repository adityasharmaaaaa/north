# 0026 — GitHub: a read-only token, polled, issues that drive tasks

**Status:** accepted (Phase 6, P6.3)

## Context
Phase 6 decision 2: GitHub connects with a fine-grained personal access token, read-only,
and nothing is written to GitHub. The point is to see real coding activity next to the
project it belongs to, and to stop keeping assigned issues in two places by hand.

## Decision
- **A token, not an App.** A GitHub App needs a public webhook endpoint and an installation
  per account; one person running this locally gains nothing from that. The token is checked
  against `GET /user` on connect, stored Fernet-encrypted (as Google's), and never returned.
- **Polling, hourly, with ETags.** For each linked repo the job reads:
  - your commits (`author=` you) since the last sync, minus a day of overlap;
  - pull requests, keeping yours;
  - issues assigned to you (GitHub's issue list also returns PRs; those are skipped).
  Every list sends `If-None-Match`, so an unchanged repo costs three 304s and no rate limit.
  Lists follow `Link: next` for up to five pages.
- **One mirror table.** `github_items` holds commits, PRs and issues (unique per repo, kind
  and sha or number). It's a mirror, so GitHub stays the source; its only link back is
  `task_id`.
- **Issues drive their task.** "Make a task" creates a normal task (`#7 Title`, the issue URL
  in its description, the repo's project). When a later poll sees the issue closed, the
  task is completed; reopened, it goes back to todo. Both run as actor `system` and are
  activity-logged. The reverse never happens: completing the task doesn't close the issue.
- **Failures are recorded, not raised.** A 401 marks the integration `revoked` and the job
  skips it until a new token is saved. An exhausted rate limit marks it `error` and the next
  hourly run retries. (The Google sync works the same way, so a rollback can't hide the
  state.)
- **Where it shows:** a project's "Code" tab (commits per week, open PRs, open assigned
  issues with "Make a task", recent commits) and Settings › Integrations (token, repo ↔
  project links).

## Consequences
- Activity is at most an hour old (or "Sync now").
- Repos owned by organisations need the token to be granted to that organisation.
- Unlinking a repo forgets its mirrored items; tasks made from its issues stay as ordinary
  tasks.
