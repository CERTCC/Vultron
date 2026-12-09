---
source: NOTES-demo-ci-invariants--ci-failure-notification-notify-failure-composite-action
timestamp: '2026-12-08T19:00:08.155479+00:00'
title: CI Failure Notification — notify-failure Composite Action (CISEC-05)
type: note
---

**Archived:** 2026-12-08
**Reason:** moved — nothing in it is demo-specific; the dedup, bot-managed label and cancellation-safety rules moved to the note that holds the notify-failure wiring rule, and the wiring summary was already there
**Superseded by:** notes/ci-workflow-authoring.md § "Push-to-main and Scheduled Workflows MUST Wire notify-failure" and § "Cancellation Safety (CISEC-05-006)"; CISEC-05

---

## CI Failure Notification — `notify-failure` Composite Action (CISEC-05)

Every push-to-`main` or scheduled workflow wires `.github/actions/notify-failure`
once with `mode: notify` and once with `mode: close` (ADR-0055), both in one job.
A single-job workflow keys them on `failure()` and `success()`; a workflow with
several jobs runs them in a final `notify` job that `needs:` every other job and
keys on `needs.*.result` (CISEC-05-012, CISEC-05-013).
`test/ci/test_workflow_failure_notification.py` enforces the wiring. The wiring
rule is in [ci-workflow-authoring](ci-workflow-authoring.md).

- **Deduplication.** The action finds an open issue carrying both
  `ci:main-failure` and the workflow-specific label: `notify` comments on it or
  opens one, `close` closes it.
- **The `ci:main-failure` label is bot-managed** (CISEC-05-005). A separate
  `issues: labeled` workflow strips it when a human applies it, so nobody can
  spoof or suppress a failure notification.

### Cancellation Safety (CISEC-05-006)

A run cancelled by the concurrency group is not a failure on that ground alone,
but a genuine failure observed before the cancellation still files
(CISEC-05-014, #3294).

- A step keyed on **`failure()`** is already safe: it is false on cancellation.
- A step keyed on **`needs.*.result`** uses `contains(needs.*.result,
  'failure')` alone (CISEC-05-015). Never add
  `|| contains(needs.*.result, 'cancelled')`, and
  never add `&& !contains(needs.*.result, 'cancelled')`: the exclusion cannot
  tell a laundered failure from a real one, so it suppresses a real failure
  whenever a newer push cancels a sibling job afterwards.
- Close the laundering path at its source instead: skip artifact-consuming jobs
  when their producer was cancelled (see "Separate CI Job Pattern";
  CISEC-05-016).
- **Only the `close` step keeps a cancellation exclusion**, because a superseded
  run must not declare recovery either (CISEC-05-009,
  `test_close_step_does_not_close_on_cancellation`).
