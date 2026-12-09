---
source: NOTES-architecture-adapters--identity-contract-canonical-uri-must-match
timestamp: '2026-12-08T18:57:16.128389+00:00'
title: 'Identity contract: canonical URI must match'
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant; the canonical_actor_uri() pointer is kept in the parent section's lead
**Superseded by:** ARCH-13-003, ARCH-13-006, DL-07-006

---

### Identity contract: canonical URI must match

The actor URI used to open a store must be the canonical URI — `actor.id_` — not
a short ID or a bare URL path segment (ARCH-13-003). The URI *selects the store*,
so a short id opens a different and empty one. Where a request carries a path
segment, resolve it with `canonical_actor_uri()` before opening anything; that is
what `get_actor_dl` does (and `get_trigger_dl`, the trigger routes' override
seam, delegates to it).
