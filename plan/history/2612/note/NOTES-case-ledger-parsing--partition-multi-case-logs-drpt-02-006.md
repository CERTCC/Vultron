---
source: NOTES-case-ledger-parsing--partition-multi-case-logs-drpt-02-006
timestamp: '2026-12-08T19:00:37.086430+00:00'
title: Partition Multi-Case Logs (DRPT-02-006)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — DRPT-02-006's statement and rationale say the same
**Superseded by:** DRPT-02-006

---

## Partition Multi-Case Logs (DRPT-02-006)

`log_index` restarts at 0 per case, and actor directory names (`reporter`,
`vendor`) recur across demos. So group by `case_id` first, order by
`(case_id, log_index)`, and compute replica-presence per case. A merged timeline
interleaves `0, 0, 1, 1, …` and collapses same-named actors into one column.
