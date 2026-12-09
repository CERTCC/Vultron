---
source: NOTES-status-dimension-objects--transitions-return-a-new-object
timestamp: '2026-12-08T18:57:44.495008+00:00'
title: Transitions Return a New Object
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — SDO-02-001 and SDO-02-003; the one untraced tip (prefer the dimension methods) moved to the note's introduction
**Superseded by:** SDO-02-001, SDO-02-003; notes/status-dimension-objects.md introduction

---

## Transitions Return a New Object

`transition(trigger)` validates the trigger and returns a **new** dimension
object; callers replace the field with `model_copy(update=...)` rather than
mutating it. This matches the append-only status history: a status record is
never mutated, a new one is appended. Prefer the dimension methods
(`rm.is_validated()`) over the free-standing `is_*()` helpers in
`vultron/core/states/`.
