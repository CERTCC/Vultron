---
source: NOTES-participant-case-replica--unknown-case-context-queue-never-apply-pcr-06
timestamp: '2026-12-08T18:59:07.933208+00:00'
title: 'Unknown Case Context: Queue, Never Apply (PCR-06)'
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant and drifted — PCR-06 states every rule; the note's 'request a snapshot' contradicted PCR-06-002 (the participant does not ask) and its 'keyed by actor and case ID' contradicted PCR-06-004 (the actor's own store, keyed by case ID)
**Superseded by:** PCR-06-001 to PCR-06-006; vultron/core/models/pending_case_inbox.py

---

## Unknown Case Context: Queue, Never Apply (PCR-06)

An activity whose `context` matches no local replica MUST NOT be discarded and
MUST NOT update local state; queue it, request a snapshot, and replay it once
the replica is seeded. The queue MUST be keyed by both receiving actor and case
ID (`vultron/core/models/pending_case_inbox.py`, PCR-06-004): a global queue
replays one co-located actor's activities against another's replica.
