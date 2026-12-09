---
source: NOTES-event-driven-control-flow--not-every-wait-is-a-defect
timestamp: '2026-12-08T18:58:37.993410+00:00'
title: Not every wait is a defect
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — EDF-06-006, EDF-06-007, EDF-06-013; the "no completion record" fact stays in the trimmed section
**Superseded by:** EDF-06-006/007/013

---

### Not every wait is a defect

Liveness probes, protocol deadlines such as embargo expiry, and transport retry
backoff are irreducibly temporal: name them as temporal at the call site so
nobody "fixes" them into meaningless causal gates (EDF-06-006). Processing a
delivery leaves no completion record, so a "processed" gate is always inferred
from a downstream effect. When a precondition has no observable predicate, record
the gap instead of adding a `sleep` (EDF-06-007).
