---
source: NOTES-call-out-configuration--two-integration-surfaces-call-in-and-call-out
timestamp: '2026-12-08T18:55:39.343931+00:00'
title: 'Two Integration Surfaces: Call-In and Call-Out'
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — the same two surfaces and the Sentinel-is-call-in rule are stated for readers in the docs page, with BT-18-013.
**Superseded by:** docs/topics/capability_model/index.md § "The two integration surfaces" and § "The Sentinel call-in pattern"; BT-18-013

---

## Two Integration Surfaces: Call-In and Call-Out

External capabilities meet the protocol on one of two surfaces; know which one
you are designing for before choosing a shape.

- **Call-in**: trigger endpoints (`vultron/core/use_cases/triggers/`). The
  external party has already decided; the use case executes the decision.
- **Call-out**: call-out points inside BT nodes. The protocol needs a decision,
  a fact, or content, and asks a capability for it.

All four capability shapes sit on the call-out surface. The Sentinel pattern is
call-in only (it watches, then calls a trigger), so it has no BT node: a
synchronous external query reached by the tick is a Retriever (BT-18-013).
