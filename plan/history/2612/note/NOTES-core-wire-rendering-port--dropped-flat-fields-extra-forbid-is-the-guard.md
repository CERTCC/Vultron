---
source: NOTES-core-wire-rendering-port--dropped-flat-fields-extra-forbid-is-the-guard
timestamp: '2026-12-08T18:57:24.839451+00:00'
title: 'Dropped flat fields: `extra="forbid"` is the guard'
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — every statement is in a spec
**Superseded by:** SDO-03-003, SDO-03-008, SDO-03-009, ARCH-12-003, ARCH-25-005; notes/wire-core-boundary.md § extra=forbid Is the Boundary Contract

---

## Dropped flat fields: `extra="forbid"` is the guard

`ParticipantStatus` and `CaseStatus` carry no flat-field shim
(`_migrate_flat_fields`, SDO-03-003). The flat keys (`rmState`,
`emConsentState`, …) are the AS2 spelling of each dimension field (ARCH-25-005),
accepted through `AliasChoices` as several spellings of one declared field.

A key matching no field must raise, never be dropped: under Pydantic's default
`extra="ignore"` a lost `rmState` silently resets `rm.state` to `RM.START`, a
whole RM ladder lost with no error (#2232). `CoreObject`'s `extra="forbid"`
(ARCH-12-003) is the guarantee SDO-03-008 requires. Do not add a per-class
`model_validator(mode="before")` reject-guard for those keys; SDO-03-009 forbids
it.
