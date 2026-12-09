---
source: NOTES-affected-products--order
timestamp: '2026-12-08T18:57:51.212834+00:00'
title: Order (affected-products)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — product and statuses built (#6780, #6781 closed)
**Superseded by:** notes/case-products.md; CM-36, CM-37

---

## Order

- **Product first, statuses second, the rest after.** A status names a product
  and a vulnerability item, so it needs both to exist. The report backfill and the
  fix-readiness check each read statuses, and they can be built in parallel.
