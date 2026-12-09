---
source: NOTES-act-instant--follow-ons
timestamp: '2026-12-08T18:53:51.938841+00:00'
title: 'act-instant: Follow-ons and the CS-13 restate rule'
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — epic #5676 closed; the note became `kind: guidance`. The CS-13 restate
rule is done (CS-13-004 names `deadline_from(at, delta)`); the drift-limit follow-on is fully
described by its own open issue #5848.
**Superseded by:** CS-13-002, CS-13-004; issue #5848

---

- **A CS-13 rule is restated with the change that meets it.** CS-13-004 and
  CS-13-008 name the current clock helpers; each is rewritten in the PR whose test
  verifies the new form, not before, as CS-13-002 was with the port (#5757).

## Follow-ons

- **Drift limit** (#5848, after the call-out budget #3423): an act whose
  stopwatch time since it took the lock exceeds a budget aborts before it
  commits and reruns, so a long call-out cannot leave a stale instant.
