---
source: NOTES-lifecycle-staged-types--a-milestone-earns-a-type-only-if-it-changes-the-guaranteed-fields
timestamp: '2026-12-08T19:01:11.769843+00:00'
title: A Milestone Earns a Type Only If It Changes the Guaranteed Fields
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant
**Superseded by:** LST-01-001, LST-01-002, LST-02-001 to LST-02-004, LST-03-001, LST-04-001; ADR-0033

---

## A Milestone Earns a Type Only If It Changes the Guaranteed Fields

> A lifecycle milestone earns a distinct staged **type** only when it changes the
> set of guaranteed (required, non-None) fields. A milestone that only changes
> *which actions are permitted* belongs in the transition model and precondition
> specs, not the type hierarchy (LST-01-001).

Without this rule types proliferate (P/X/A alone would imply 2³ combinations).
Applied to the three state-bearing classes:

| Class | Milestone | Result |
|---|---|---|
| `VulnerabilityCase` | case exists (participants, reports, seeded status) | `Case` type |
| `VulnerabilityCase` | embargo active (`active_embargo` non-None) | `EmbargoedCase` type |
| `VulnerabilityCase` | public / exploit / attacks | precondition + guard, never `PublicCase` (LST-01-002) |
| `ParticipantStatus` | RM ratchets, vfd progress | state groups and predicates (`RM_VALIDATED`, `is_rm_at_least()`) |
| `CaseStatus` | EM / pxa changes | state groups and predicates |

Plus the pre-case boundary `IncomingReport`. RM state is per-participant, so
"the case is valid" is undefined and earns no case type.
