---
source: NOTES-architecture-hexagonal--design-constraints-and-invariants
timestamp: '2026-12-08T18:55:06.373301+00:00'
title: Design Constraints and Invariants
type: note
---

**Archived:** 2026-12-08
**Reason:** item 1 superseded (wire models are no longer projections); items 2-4 redundant; items 5-6 stale migration-era guidance
**Superseded by:** 1: ARCH-25-001, ADR-0211; 2: ADR-0032, ARCH-15-002, AGENTS.md Fail-fast and Collection defaults; 3: ADR-0005; 4: ARCH-04-003, ARCH-20-001; 5-6: the BT migration and dispatcher replacement are complete

---

## Design Constraints and Invariants

1. **Core >= Wire**: core models are authoritative and wire models are
   projections, so every field represented on the wire is representable in
   core.
2. **Fail-fast models**: required domain invariants validated at construction.
   Core helpers raise a descriptive exception rather than returning `None` on
   failure (ADR-0032). Collection-typed fields default to the empty collection
   (`[]`, `{}`, `set()`); `None` is reserved for fields where absence is
   semantically distinct from empty.
3. **ActivityStreams alignment** for protocol-exposed objects.
4. **Adapter/core boundary**: adapters own transport/wire construction.
5. **Non-breaking BT migration**: stage layer cleanup and behavior changes in
   separate changes.
6. **Dispatcher port preservation**: keep the dispatcher port until a validated
   replacement exists.
