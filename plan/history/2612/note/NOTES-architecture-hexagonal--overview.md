---
source: NOTES-architecture-hexagonal--overview
timestamp: '2026-12-08T18:55:03.772121+00:00'
title: Overview
type: note
---

**Archived:** 2026-12-08
**Reason:** promoted to docs
**Superseded by:** docs/reference/code/hexagonal_architecture.md § The wire format; ARCH-25-001, ADR-0211

---

## Overview

Vultron follows **Hexagonal Architecture** (Ports and Adapters). The core
domain logic is isolated from external systems. External systems interact with
core only through ports, implemented by adapters.

Vultron also has an explicit **wire format layer**. ActivityStreams 2.0 is a
wire format with close semantic overlap to the domain, but it is still outside
the domain boundary.

