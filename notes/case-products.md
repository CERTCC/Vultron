---
title: "Products and Product Statuses: Implementation Rules"
status: active
kind: guidance
description: >
  Rules for changing how this codebase holds a vendor's products and the
  authored product statuses about them (ADR-0220): the one read of each, where a
  new offered kind or admission check goes, report statements, and what the
  CSAF projection takes from the records. The protocol rules are CM-36, CM-37,
  CSAF-02-008 to CSAF-02-016 and CSAF-06; open fix-readiness work is the plan in
  notes/affected-products.md.
related_specs:
  - specs/case-management.yaml
  - specs/csaf-report-content.yaml
  - specs/received-status-handling.yaml
related_notes:
  - notes/affected-products.md
  - notes/csaf-report-content.md
  - notes/csaf-projection.md
relevant_packages:
  - vultron.core.models
  - vultron.core.services
  - vultron.core.behaviors
  - vultron.adapters
  - vultron.wire.csaf
---

# Products and Product Statuses: Implementation Rules

A vendor's participant record holds its products and every participant's
statements about them, as authored product statuses (ADR-0220). The normative
rules are CM-36 (products), CM-37 (product statuses), CSAF-02-008 to
CSAF-02-016 (statements from the original report) and CSAF-06 (the projection);
this note holds the code-level rules they do not carry.

## Read Each Through Its One Read

- **Read a held product through `vultron/core/services/case_products.py`.** A
  product sits inline on its vendor's participant record, never as a stored
  object of its own, so `dl.read(product_id)` finds nothing; `held_product` and
  `product_holder` are the one read (CM-36-001).
- **Read an author's statuses through the record.**
  `CaseParticipant.product_status_history(author, product, item)` is one
  author's history for a pair, oldest first, its last the current one
  (CM-37-002).

## Extend by Rows, Not Copies

- **A new kind of offered content is a row, not a tree.** It is a row in
  `CASE_CONTENT_OFFER_KINDS`, its declines are rows of `OFFER_CHECKS`
  (`vultron/core/services/content_offer_admission.py`), and its merge is an
  `UpdatePolicy` (`vultron/core/services/record_update.py`), so the offer tree
  and the list merge stay one copy (CS-22-001).
- **One admission check for a status.** `product_status_refusals`
  (`vultron/core/services/case_product_statuses.py`) is every reason the
  CASE_MANAGER refuses a status, and the trigger asks it too (RSH-09). A new
  check for a status is a line there.
- **A trigger asks `combination_refusal` for a combined product's rules**, the
  same rules admission applies, never a copy of them (CM-36-004, RSH-09).
- **A product's identifiers are valid by type.** `ProductHelper` and
  `ProductBranch` (`vultron/core/models/product.py`) hold the PURL and VERS
  checks of `vultron/core/models/package_identifiers.py`. Every model that holds
  a product's content uses them, so a new one does too; each edge decides what
  an invalid identifier does (CM-36-008, ADR-0032).
- **An `Update(Product)` restates the name.** CSAF requires a full product
  name's `name`, so the product class does too; an update carries the held name
  when it changes none (CM-36-007).
- **The status lists are CSAF's own fields.** `product_status` is checked
  against the generated `ProductStatus` model's fields, the 6.1.6 groups are
  `CONTRADICTING_STATUS_GROUPS`, and remediations and flags are the generated
  `Remediation` and `Flag` (CM-37-004, CM-37-005). Do not add a translation.

## Statements From the Original Report

- **One conversion, keyed on the CSAF `product_id`.** Both paths, case creation
  and invitation, convert the reader's claims through
  `vultron/core/services/report_case_inputs.py` and build them with
  `vultron/core/services/report_statements.py`, so a new kind of report
  statement is a field there, not a second conversion (CSAF-02-009,
  CSAF-02-010).
- **The CASE_MANAGER reads no CSAF.** The invite route reads the original report
  at the edge (`csaf_vendor_names`) and the trigger carries the result as
  `reportStatements`; the CASE_MANAGER asks `report_statement_refusals`
  (CSAF-02-011).
- **A record is born with its statements.** The entry that adds a participant
  carries its products and statuses, so a replica copies them with the record
  and no `attach_product_status` write follows (CSAF-02-013).
- **Matching a vendor name is `same_party_name`**
  (`vultron/core/models/report_claims.py`): case and edge spaces are ignored and
  nothing else is guessed.

## The CSAF Projection

These are the product-side rules. How the projection port stays
format-neutral, and where a format's own choices live, is in
`notes/csaf-projection.md`; a rule stated there is not repeated here.

- **Whose statements a cut shows is a profile attribute.**
  `ProjectionProfile.statement_authors` says it, so a new profile states it, as
  it states its TLP label; the cut takes the projecting actor's id
  (`ProjectionCut.of(..., projector=)`) (CSAF-06-014).
- **A projection renders the products on the vendors' records, never a
  reporter's product tree.** A reporter's claim reaches a record only as a
  status the reporter authored (CSAF-06-015).
- **The models admit what CSAF's mandatory tests refuse, and the renderer
  applies the tests.** `vultron/wire/csaf/conformance.py` holds them; the
  renderer leaves a failing product or helper field out and makes a failing
  statement a note (CSAF-06-015, CSAF-06-016). The PURL and VERS checks are the
  exception: they live in the product's validated types at the edge
  (CM-36-008). Moving a test into the model is a CM-36 or CM-37 change.
- **The category is chosen over the rendered content** through
  `vultron/wire/csaf/profiles.py`, and the renderer refuses a category the
  content does not meet (CSAF-06-004).
