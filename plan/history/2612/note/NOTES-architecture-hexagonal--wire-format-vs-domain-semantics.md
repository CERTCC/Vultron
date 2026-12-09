---
source: NOTES-architecture-hexagonal--wire-format-vs-domain-semantics
timestamp: '2026-12-08T18:55:04.244802+00:00'
title: Wire Format vs Domain Semantics
type: note
---

**Archived:** 2026-12-08
**Reason:** promoted to docs; redundant
**Superseded by:** docs/reference/code/hexagonal_architecture.md § The wire format; ARCH-06-001, ADR-0005

---

## Wire Format vs Domain Semantics

AS2 was selected because it maps cleanly to Vultron semantics. That does not
make AS2 a domain dependency.

Why the boundary matters:

1. Wire formats can change; domain logic should not.
2. Parsing/shape validation are wire concerns, not domain concerns.

