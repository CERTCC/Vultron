---
source: NOTES-affected-products--the-product-status
timestamp: '2026-12-08T18:57:52.153122+00:00'
title: The Product Status (affected-products)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6781 closed; code in vultron/core/models/product_status.py, vultron/core/services/case_product_statuses.py
**Superseded by:** notes/case-products.md (lasting rules); CM-37

---

## The Product Status

The product status, its declaration and its ledger entry are built (CM-37,
`vultron/core/models/product_status.py`). What the later work needs from them:

- **Read an author's statuses through the record.** A status sits inline on its
  vendor's participant record, every author's in one list, oldest first;
  `CaseParticipant.product_status_history(author, product, item)` is one author's
  history for a pair, its last the current one (CM-37-002). Fix readiness (#6782)
  reads the vendor's own; a projection (#6785) reads the authors its profile shows.
- **The lists are CSAF's field names.** `product_status` names the CSAF status
  lists, checked against the generated `ProductStatus` model's fields, and the
  6.1.6 groups are `CONTRADICTING_STATUS_GROUPS`; remediations and flags are the
  generated `Remediation` and `Flag` with no `product_ids` or `group_ids`
  (CM-37-004, CM-37-005). A projection adds the product's token, nothing else.
- **One admission check.** `product_status_refusals`
  (`vultron/core/services/case_product_statuses.py`) is every reason the
  CASE_MANAGER refuses a status; the trigger asks it too (RSH-09). A new check
  for a status, such as one that reads fix readiness, is a line there.
- **Report statements arrive on the record they belong to.** A status from the
  original report is on the record when it is seated, authored by the reporter,
  so the entry that adds the record carries it and a replica copies it with the
  record; no `attach_product_status` write follows.
