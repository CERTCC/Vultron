---
source: NOTES-case-advice-goal-by-goal--requirements
timestamp: '2026-12-11T15:51:12.399822+00:00'
title: Requirements
type: note
---

**Archived:** 2026-12-11
**Reason:** redundant — restates the MS-10-016 growth-guard process for the delivered Tasks
**Superseded by:** MS-10-016; notes/spec-authoring-rules.md

---

## Requirements

Each Task adds the `specs/case-shadow.yaml` items for the rules it builds in
the same PR as the code. Each item has `adr: [ADR-0235]` and a `verification:`
that names the test it adds. Spec items written ahead of the code would need
`verification_debt` markers, and the growth guard refuses new ones
(MS-10-016).
