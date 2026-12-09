---
source: NOTES-status-dimension-objects--basemodel-not-coreobject
timestamp: '2026-12-08T18:57:43.958959+00:00'
title: BaseModel, Not CoreObject
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — SDO-01-001 and SDO-01-002 state the rule and its reason
**Superseded by:** SDO-01-001, SDO-01-002

---

## BaseModel, Not CoreObject

Dimension objects are embedded value objects: no `id_`, no `Literal` `type_`, no
provenance fields. They live inside `CaseStatus` / `ParticipantStatus`, which
carry identity. Making them `CoreObject`s would bloat the schema and register
spurious vocabulary entries.
