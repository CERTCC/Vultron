---
source: NOTES-architecture-hexagonal--rules-1-10
timestamp: '2026-12-08T18:55:05.925020+00:00'
title: Rules 1-10
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant: each rule is a written requirement
**Superseded by:** ARCH-01-001 (rules 1, 2), ARCH-02-001 (3), ARCH-03-001 (4), ARCH-01-002 (5), ARCH-04-001 (6), ARCH-05-002 (7), ARCH-06-001 (8), vultron/core/ports/AGENTS.md port-boundary-type and O(1) driving-port bullets with ADR-0110 (9), ARCH-08-002, ARCH-15-002, ADR-0032 (10)

---

## Rules 1-10

1. Core has no wire-format imports.
2. Core has no framework imports.
3. `MessageSemantics` is defined in core.
4. Semantic extractor is the only AS2-to-domain mapping point.
5. Core functions accept/return domain types.
6. Driven adapters are injected via ports.
7. Connectors translate at the boundary only.
8. Wire layer is replaceable as a unit.
9. Port interfaces must not use wire-layer or adapter-layer models as boundary
    type hints. A core-owned domain model (`VultronEvent`, `TriggerRequest`,
    `UseCaseResult`) is the correct boundary type even though it is a Pydantic
    `BaseModel`; the rule targets the layer a type belongs to, not the library
    it is built with. Driving ports are O(1) in the behaviors behind them: one
    `dispatch()`/`trigger()` method over a registry, never one method per verb
    (ADR-0110).
10. Edge adapters promote loose wire objects to strict core types before
    calling core functions. Core helpers raise a descriptive exception on
    failure; they never return `None` as a failure signal. See ADR-0032.

