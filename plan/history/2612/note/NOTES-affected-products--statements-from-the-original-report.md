---
source: NOTES-affected-products--statements-from-the-original-report
timestamp: '2026-12-08T18:57:52.629935+00:00'
title: Statements From the Original Report (affected-products)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6783 closed; code in vultron/core/services/report_statements.py, report_case_inputs.py
**Superseded by:** notes/case-products.md (lasting rules); CSAF-02-008..013

---

## Statements From the Original Report

Built (#6783; CSAF-02-008 to CSAF-02-013). What later work needs from it:

- **One conversion, keyed on the CSAF `product_id`.** The reader holds each full
  product name below a vendor branch (`ReportClaims.products`) and each
  vulnerability's statements by product (`VulnerabilityClaims.product_statuses`).
  Both paths below convert them through `vultron/core/services/report_case_inputs.py`
  and build them with `vultron/core/services/report_statements.py`, so a new kind
  of report statement is a field there, not a second conversion.
- **At case creation, the Case Owner's own `name`.** When the Case Owner holds
  `VENDOR`, `caseInputs.ownerProducts` and each item's `reporterStatuses` carry
  the products below the vendor branch equal to its `name`, and the CASE_MANAGER
  builds them on the Case Owner's record as it creates it, authored by the
  reporter. `caseInputs` stays all or nothing (CP-01-024): none stated, none
  given, even when the document names some.
- **At invitation, the vendor names the operator gives.** The invite route reads
  the original report again at the edge (`csaf_vendor_names`), the trigger
  carries the result as the Invite's `reportStatements`, and the CASE_MANAGER
  asks `report_statement_refusals` before the stub Invite seats the record with
  them, reading them from the `/report_statements` act key. The CASE_MANAGER
  reads no CSAF; an Invite with none gives none.
- **A record is born with them.** The record that adds a participant carries its
  products and statuses, so the ledger entry and every replica hold them with no
  separate write. A re-invite keeps the record as it is (CM-11-015).
- **Matching a name is `same_party_name`.** Case and edge spaces are ignored and
  nothing else is guessed (`vultron/core/models/report_claims.py`).
