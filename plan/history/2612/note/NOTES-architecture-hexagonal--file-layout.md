---
source: NOTES-architecture-hexagonal--file-layout
timestamp: '2026-12-08T18:55:05.530690+00:00'
title: File Layout
type: note
---

**Archived:** 2026-12-08
**Reason:** promoted to docs; redundant
**Superseded by:** docs/reference/code/hexagonal_architecture.md § The wire format (package table); ARCH-01-001

---

## File Layout

- `vultron/core/`: domain models, use cases, ports, errors.
- `vultron/wire/as2/`: AS2 vocabulary, parser, extractor, serializer.
- `vultron/adapters/`: driving, driven, connectors.

Core has no FastAPI, wire, or transport imports. The wire and adapter halves are
enforced by `test/architecture/test_core_no_wire_imports.py` and
`test/architecture/test_core_no_adapter_imports.py`.

