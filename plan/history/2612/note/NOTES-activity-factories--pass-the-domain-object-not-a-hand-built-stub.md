---
source: NOTES-activity-factories--pass-the-domain-object-not-a-hand-built-stub
timestamp: '2026-12-08T18:58:39.496438+00:00'
title: Pass the Domain Object, Not a Hand-Built Stub
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant
**Superseded by:** AF-01-005, AF-01-006, AF-01-007

---

## Pass the Domain Object, Not a Hand-Built Stub

When a factory parameter is a domain entity whose fields decide how the wire
object is enriched, pass the complete domain object and let the factory derive
the enrichment; never pre-build a partial stub in the adapter. A hand-built
stub silently omits fields the object would have supplied: an adapter-built
case stub once carried only the embargo URI, dropping the terms CM-17-002
requires. Rules: AF-01-005 to AF-01-007.
