---
source: NOTES-sync-ledger-replication--open-questions
timestamp: '2026-12-08T19:04:19.862163+00:00'
title: Open Questions
type: note
---

**Archived:** 2026-12-08
**Reason:** mis-homed — an undecided design question inside a guidance note; moved to a new Idea issue (filed by the learn run's orchestrator)
**Superseded by:** the new Idea issue: how the CASE_MANAGER answers a split ledger position (SYNC-18-005, SYNC-17-005)

---

### Open Questions

- **How the CASE_MANAGER answers a split position.** SYNC-18-005 admits the act
  and re-seeds the sender. Two alternatives stay open: log only, waiting for the
  participant's own divergence fault (SYNC-16-001), or refuse the act, as
  CM-11-012 refuses a full-case reply naming an entry the ledger lacks. Refusing
  makes the stamp a gate after all; revisit when a split is seen outside a test.
  The `Read` answer to a split differs today (SYNC-17-005: WARNING, nothing sent);
  decide both together.
