---
source: NOTES-architecture-adapters--driven-ports-for-outbound-activity-construction
timestamp: '2026-12-08T18:57:15.191103+00:00'
title: Driven Ports for Outbound Activity Construction (intro, Baton-pass pattern,
  BT-based flows)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant
**Superseded by:** ARCH-20-001, ARCH-04-003, ARCH-04-004, ARCH-04-005, BT-06-001

---

## Driven Ports for Outbound Activity Construction

Core must not construct wire-layer types directly. Outbound activity creation is
owned by driven ports in `core/ports/` and adapter implementations in
`adapters/driven/`.

### Baton-pass pattern

Core passes domain data at the port boundary. Adapter owns:

1. Domain -> wire conversion,
2. persistence of activity object,
3. outbox enqueueing,
4. returned activity identifiers/response payloads.

### BT-based flows

Received use cases hand events to behavior trees, BT nodes make the branching
decisions, and BT leaves call driven ports for outbound actions.
