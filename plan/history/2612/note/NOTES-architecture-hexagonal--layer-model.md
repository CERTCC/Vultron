---
source: NOTES-architecture-hexagonal--layer-model
timestamp: '2026-12-08T18:55:04.671647+00:00'
title: Layer Model
type: note
---

**Archived:** 2026-12-08
**Reason:** promoted to docs
**Superseded by:** docs/reference/code/hexagonal_architecture.md § The wire format; ARCH-02-001, ARCH-03-001, ARCH-04-003, OX-12-001

---

## Layer Model

### Inbound pipeline

```text
AS2 JSON (wire)
  -> AS2 parser (structural validity)
  -> semantic extractor (AS2 pattern -> domain intent)
  -> handler dispatch
  -> domain logic (no AS2 awareness)
```

### Outbound pipeline

```text
domain logic
  -> AS2 serializer
  -> AS2 JSON (wire)
  -> outbound transport adapter
```

`MessageSemantics` is a domain enum. AS2-to-domain coupling happens only in the
semantic extractor.

