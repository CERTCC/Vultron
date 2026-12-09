---
source: NOTES-flaky-tests--ci-demo-integration-jobs-rows
timestamp: '2026-12-08T18:54:03.559437+00:00'
title: 'Flaky CI job rows for closed #6148 and #4424'
type: note
---

**Archived:** 2026-12-08
**Reason:** closed linked item — the note's own rule ("A closed issue evicts its
entry") fires; #6148 and #4424 are both CLOSED.
**Superseded by:** GitHub issues #6148 and #4424 (closed).

---

| Job name | Issue | Last blocked |
|---|---|---|
| `Tests (pytest) rest` — a worker segfaults when the per-test store disposal closes a SQLite connection the sender-sequence hold timer is reading through | #6148 | 2026-11-09 |
| `rcvv-embargo Demo Integration` — `Vendor2 received the full-case Invite` gate times out while Vendor2's replica replays the backfill | #4424 | 2026-10-12 |
| `rcvv-embargo Invariant Harness` | #4424 | 2026-10-12 |
