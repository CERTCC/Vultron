---
source: NOTES-lifecycle-staged-types--the-stage-is-derived-never-stored
timestamp: '2026-12-08T19:01:12.179277+00:00'
title: The Stage Is Derived, Never Stored
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant; the CORE_VOCABULARY line moved into § Narrow With model_validate at the Edge
**Superseded by:** LST-05-002, LST-05-002b, LST-05-003

---

## The Stage Is Derived, Never Stored

Case data is the single source of truth; the stage is re-derived on demand
(LST-05-002). Do not add a persisted stage discriminator: a staged object must
rehydrate to the base type and re-validate to its staged type without loss
(LST-05-003). Register only the base type in `CORE_VOCABULARY`.
