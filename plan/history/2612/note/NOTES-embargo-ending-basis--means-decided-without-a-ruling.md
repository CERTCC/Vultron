---
source: NOTES-embargo-ending-basis--means-decided-without-a-ruling
timestamp: '2026-12-08T18:59:26.545551+00:00'
title: Means Decided Without a Ruling — outlive-goal interval bullets (embargo-ending-basis)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — outlive goal #6899 closed
**Superseded by:** CEH-04-019, CEH-08-001, CEH-08-003; the case-event-intervals note, itself archived as
`NOTES-case-event-intervals--whole-note.md`

---

- **The allowance starts at the first status reporting the signal**, by its
  commit stamp, and ends at the embargo's exit, on the CASE_MANAGER's clock, which
  does not decrease (CLP-14-003). Reason: a true record that a message arrived
  ("I received this status") is ledgered on receipt and not held back; any delay
  sits in its consequences (adoption into the case, then the teardown), which is
  what the allowance measures.
- **The outlive goal measures its own interval.** It runs from the entry above
  to the embargo's exit, so it does not call the case event interval query,
  whose ends are events of the history: the case-level P, X or A is stamped at
  adoption (CEH-03-012). It shares that query's clock rule and its open and
  cut-off forms, and the 24-hour allowance stays a limit of this goal, not of
  the query (`notes/case-event-intervals.md`).
