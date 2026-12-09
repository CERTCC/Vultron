---
source: NOTES-csaf-case-inputs-on-proposal--who-computes-what
timestamp: '2026-12-08T19:00:31.743900+00:00'
title: Who Computes What (csaf-case-inputs-on-proposal)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered and redundant — case_proposal_from_report (vultron/core/services/report_case_proposal.py) and proposed_case_inputs_from_claims (report_case_inputs.py) exist; #5130 closed
**Superseded by:** CP-01-022..029, CSAF-03-001, CSAF-03-003, EP-04-003, EP-04-016, ADR-0184

---

## Who Computes What

- **The receiver converts once, and the owner may edit.** One core function takes
  the stored claims reading, the report and the Offer, and returns a core
  `CaseProposal` whose `caseInputs` are filled by
  `proposed_case_inputs_from_claims`, the half of the mapping that judges no date.
  The receiver may change that proposal before the adapter renders it. Core builds
  no wire object (ARCH-01-001); `as_CaseProposal` is the core `CaseProposal`
  (ARCH-25-003), and `caseInputs` is its `ProposedCaseInputs`.
- **The receiver passes dates along unjudged.** `caseInputs` carries the earliest
  `vulnerabilities[].disclosure_date` as the document states it, and no P. Whether
  the date has passed is decided when the case is built, which can be well after
  the receiver's receipt when delivery retries.
- **The earliest date is enough.** It is the Reporter's proposed end when the
  Offer proposes none (CSAF-03-001). If it has passed at creation, the case is
  also public (CSAF-03-003), and the end is one that has passed (below).
- **The proposal's `caseInputs` is all or nothing.** Present, it speaks for every
  input and the CASE_MANAGER reads no document; absent, the CASE_MANAGER maps the
  Offer's document as before. Per-field fallback would refill a list the owner
  emptied, and cannot tell an unset X or A from one the owner cleared.
- **The Reporter's proposal stays the Reporter's.** It is the Offer's
  `proposedEmbargo`, else the converted disclosure date. The owner's side is its
  actor default on its profile, unchanged: the shorter one becomes active, the
  longer becomes a pending revision (EP-04-003, EP-04-016).
