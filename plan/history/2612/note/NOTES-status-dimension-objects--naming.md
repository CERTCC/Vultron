---
source: NOTES-status-dimension-objects--naming
timestamp: '2026-12-08T18:57:43.417254+00:00'
title: Naming
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — SDO-01-003 states the names, the NamedTuple-collision reason and that consent is not a dimension
**Superseded by:** SDO-01-003

---

## Naming

Dimension objects take the `*Dimension` suffix (`EmDimension`, `PxaDimension`,
`RmDimension`, `VfDimension`, `DDimension`) so they do not collide with the
`VfdState` / `PxaState` NamedTuples in `vultron/core/states/cs/states.py`. There is no
consent dimension: participant embargo consent is per-embargo rows on
`CaseParticipant` (ADR-0212).
