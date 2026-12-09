---
source: NOTES-architecture-adapters--outbound-delivery-invariants
timestamp: '2026-12-08T18:57:14.208496+00:00'
title: Outbound Delivery Invariants
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant: each invariant is a written requirement
**Superseded by:** 1: ARCH-20-001, ARCH-04-005; 2: VM-08-012; 3: CM-10-007 (ADR-0213); 4: ARCH-19-001; 5: ARCH-19-006, ARCH-08-001

---

## Outbound Delivery Invariants

1. Core emits domain events, not wire objects.
2. Event<->activity mapping is deterministic and non-enriching.
3. Recipients are domain-derived, not infra-injected.
4. Emission, transport delivery, and recipient acceptance are distinct stages.
5. Transport validation and semantic validation happen at different boundaries.

