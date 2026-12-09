---
source: NOTES-architecture-hexagonal--the-hexagon
timestamp: '2026-12-08T18:55:05.101988+00:00'
title: The Hexagon
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant with the docs page's diagrams
**Superseded by:** docs/reference/code/hexagonal_architecture.md (Hexagonal Architecture Overview and Details diagrams)

---

## The Hexagon

```text
DRIVING ADAPTERS -> CORE DOMAIN -> DRIVEN ADAPTERS

CLI / MCP / HTTP inbox      Case, Participant, CaseActor       Activity store
AS2 parser + extractor      domain events, semantics            Delivery queue
                                                          ->    Outbound HTTP
```

