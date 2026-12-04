---
title: "Affected Products and Product Status: Implementation Plan"
status: draft
kind: plan
tracks:
  - "#6780"   # products on the vendor's record
  - "#6781"   # authored product statuses
  - "#6782"   # fix readiness agrees with product statuses
  - "#6783"   # report statements reach vendors' records
  - "#6788"   # epic: products and product statuses on the vendor's record
  - "#5413"   # epic: fix states per role
  - "#5130"   # epic: Vultron cases and CSAF 2.1
  - "#6936"   # PURL and VERS checks at the edge
description: >
  How this codebase gives a vendor's participant record its products and the
  authored product statuses that participants state about them (ADR-0220): the
  product object and its offer flow, the product status in CSAF's record format,
  statements from the original report, how fix readiness reads product statuses,
  and what the CSAF projection renders. Holds the table of decision points that
  read fix readiness and the requirement text the implementation adds.
related_specs:
  - specs/case-management.yaml
  - specs/csaf-report-content.yaml
  - specs/cs-behavior.yaml
  - specs/received-status-handling.yaml
  - specs/participant-role-management.yaml
  - specs/em-behavior.yaml
  - specs/vultron-protocol-spec.yaml
related_notes:
  - notes/vulnerability-items.md
  - notes/csaf-projection.md
  - notes/csaf-case-inputs-on-proposal.md
  - notes/embargo-terms.md
relevant_packages:
  - vultron.core.models
  - vultron.core.behaviors
  - vultron.core.use_cases
  - vultron.core.services
  - vultron.adapters
  - vultron.wire.as2
  - vultron.wire.csaf
---

# Affected Products and Product Status: Implementation Plan

A vendor's participant record holds its products, and every participant's
statements about them, as authored product statuses (ADR-0220). The product and
its offers are built (CM-36, `vultron/core/models/product.py`), and so are product
statuses (CM-37, `vultron/core/models/product_status.py`), the original
report's statements (CSAF-02-008 to CSAF-02-013), and the CSAF projection of
them (CSAF-06-014 to CSAF-06-018); the rest is not.

## Order

- **Product first, statuses second, the rest after.** A status names a product
  and a vulnerability item, so it needs both to exist. The report backfill and the
  fix-readiness check each read statuses, and they can be built in parallel.

## The Product

The product, its offers and its ledger entries are built (CM-36, ADR-0225).
What the later work needs from them:

- **Read a held product through `vultron/core/services/case_products.py`.** A
  product sits inline on its vendor's participant record, never as a stored
  object of its own, so `dl.read(product_id)` finds nothing; `held_product` and
  `product_holder` are the one read (CM-36-001). A status (#6781) names its
  product by id and checks it there.
- **A projection assigns CSAF's `product_id`.** A product has none of its own:
  the token names a product inside one document. The projection (#6785) maps each
  Vultron id to its token, a combined product's `beginning_product_reference` and
  `subpaths` included, which name Vultron ids (CM-36-003, CM-36-004).
- **Reuse the offer flow by adding rows, not a tree.** A new kind of offered
  content is a row in `CASE_CONTENT_OFFER_KINDS`, its declines are rows of
  `OFFER_CHECKS` (`vultron/core/services/content_offer_admission.py`), and its
  merge is an `UpdatePolicy` (`vultron/core/services/record_update.py`), so the
  offer tree and the list merge stay one copy (CS-22-001).
- **A held combined product never reaches itself through its parts.** The
  model refuses a path naming its own id, and admission declines an update that
  would name it through another combination, so a projection may expand parts
  without a visited set. A trigger asks `combination_refusal` for the same rules
  as admission, never a copy of them (CM-36-004, RSH-09).
- **A product's identifiers are valid by type.** `ProductHelper` and
  `ProductBranch` (`vultron/core/models/product.py`) refuse a PURL that fails
  ECMA-427 or its package type's rules and a VERS that is not in normalised
  canonical form (CSAF 2.1 tests 6.1.13, 6.1.50), with the checks in
  `vultron/core/models/package_identifiers.py`. Every model that holds a
  product's content uses them, so a new one does too; each edge decides what an
  invalid identifier does (CM-36-008, ADR-0032). A vendor's offer is refused
  naming the field. The CSAF reader keeps the product: it leaves out an invalid
  PURL (CSAF-02-014), and holds a non-canonical VERS range rewritten into
  canonical form beside the reporter's text, or as written and marked
  `parsed: false` when it cannot be read (CSAF-02-015, CSAF-02-016;
  `vultron/core/models/reported_version_range.py`). A range is never dropped,
  because the path would then claim every version. The marks are the reader's
  alone: the CASE_MANAGER declines an offer stating one (CM-36-009), and an
  update stating a plain range replaces one.
- **An `Update(Product)` restates the name.** CSAF requires a full product name's
  `name`, so the product class does too; an update carries the held name when it
  changes none, and an equal name changes nothing (CM-36-007).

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

## Fix Readiness Reads Product Statuses

- **Fix readiness stays `vf`, `Vf` or `VF`.** `VF` means every planned fix is ready.
- **Affected means a CSAF affected list.** A product is affected for these checks
  when the vendor's own current status puts it in `known_affected`,
  `first_affected` or `last_affected`.
- **The agreement check runs at both ends.** The vendor's fix-readiness trigger and
  the CASE_MANAGER's received-status acceptance refuse `VF` when the vendor's own
  current statuses hold an affected product with neither a `vendor_fix` nor a
  `no_fix_planned` remediation. The CASE_MANAGER holds both records, so the check is
  local; extend the received-status refusal list (RSH-09-003) rather than adding a
  second path, and name the blocking products in the refusal notice (RSH-09-011).
- **The check runs only when `VF` is declared.** A status admitted after `VF` is
  not refused and does not move fix readiness back (ADR-0220).
- **No roll-up enum.** Partial readiness has no named values: each reader asks its
  own question of the vendor's statements in CSAF terms, where it decides. A
  summary for a person, such as the Case Owner weighing an early embargo end, is a
  tally of each vendor's own current statuses by CSAF status list and remediation
  category; compute it where read and do not store it.
- **The deployer gate also accepts a product-level fix.** CSB-15-004 lets a deployer
  move d→D when some vendor is at `VF`; it also passes when a vendor's own current
  status gives some affected product a `vendor_fix` remediation. Change the
  predicate (`vultron/core/predicates/participants.py`, `some_vendor_at_vf`), not
  the node that calls it.

### Which Reading Each Decision Point Uses

A decision point that reads fix readiness says which reading it uses. Only the
deployer gate changes in this plan; the rest record the reading for whoever next
changes them.

| Decision point | Reads | "Some fixes ready" counts as |
|---|---|---|
| Deployer d→D gate (CSB-15-004) | `VF`, or a vendor's own `vendor_fix` remediation | F |
| Vendor-and-deployer D guard (CSB-17-001; `vultron/core/behaviors/report/nodes/deploy_fix.py`) | its own `VF` | F for its fixed products; D per product is #5140 |
| No new embargo, reject a pending proposal (VP-14-007, CSB-10-001) | case at `VF` | f |
| Prepare to end an embargo (VP-14-008) | case at `VF` | f |
| Extensions for vendors whose fix is not ready yet (VP-14-009, VP-14-014) | vendors not at `VF` | f: a partly fixed vendor's fix is not ready yet |
| Fix-ready embargo end and its quorum (VP-09-007, EMB-13-010, EMB-13-013; `vultron/core/behaviors/embargo/nodes/chosen_cause.py`) | vendors at `VF` | policy: show the Case Owner each vendor's tally of statuses and remediations |
| Develop-fix short-circuit (`vultron/core/behaviors/report/nodes/develop_fix_conditions.py`) | own `VF` | f: work remains |
| Embargo ended on its own terms (`vultron/measure/standing/joint.py`) | every vendor `VF` | f |
| F≺P, F≺X, F≺A desiderata and event history (CEH-04-003) | the vendor's `VF` event | f: the full-F time |
| Embargo terms check (ADR-0230, `notes/embargo-terms.md`) | every vendor `VF` at the decision | f: a partly fixed vendor's fix is not ready yet |
| Action rules (`vultron/core/states/cs_actions.py`) | the CS position | f; a partial-fix pattern is future work |

## The Projection

The CSAF projection renders products and statuses (CSAF-06-004, CSAF-06-014 to
CSAF-06-018; `vultron/wire/csaf/projection_products.py`). What later work needs
from it:

- **Whose statements is a profile attribute.** `ProjectionProfile.statement_authors`
  says whether a cut shows the vendor's and the projecting actor's own statuses or
  every author's, so a new profile states it, as it states its TLP label. The cut
  takes the projecting actor's id (`ProjectionCut.of(..., projector=)`).
- **A projection never copies a reporter's product tree.** It renders the products
  on the vendors' records; a reporter's claim reaches a record only as a status the
  reporter authored (#6783).
- **The models admit what CSAF's mandatory tests refuse.** A product's path may
  stack branch categories or name a version or a vls range badly, its helper may
  repeat a hash algorithm, and a status may hold two VEX flags or contradicting
  remediations; `vultron/wire/csaf/conformance.py` holds those tests, and the
  renderer leaves such a product or helper field out and makes such a statement
  a note. The PURL (6.1.13) and VERS (6.1.50) checks are not among them: they
  live in the product's shared validated types, at the edge, not in the
  renderer, which never receives an invalid value (CM-36-008). A reporter's
  range rewritten into canonical form renders as its canonical name, and a
  product whose path holds one marked unparsed is left out with its statuses,
  so no invalid VERS is rendered and no status is widened (CSAF-06-019).
  Moving a test into the model is a CM-36 or CM-37 change.
- **The category is chosen over the rendered content.** `csaf_category` asks
  `vultron/wire/csaf/profiles.py` which profile the content meets, and the renderer
  refuses a category the content does not meet. A requirement the check cannot show,
  such as a fixed combined product's affected version, counts as unmet.

## Requirement Text the Implementation Adds

Each lands with the code that tests it, citing ADR-0220. The product's own
requirements are CM-36, and the product status's are CM-37.

- MUST_NOT: A vendor participant MUST NOT declare `VF` while its own current product
  statuses hold an affected product with neither a `vendor_fix` nor a
  `no_fix_planned` remediation.
- MUST: The CASE_MANAGER MUST refuse a received `VF` while the vendor's own current
  product statuses hold an affected product with neither a `vendor_fix` nor a
  `no_fix_planned` remediation.
- MUST_NOT: The CASE_MANAGER MUST NOT refuse a product status because its vendor is
  at `VF`.
- MUST: A deployer that does not hold the VENDOR role MUST be permitted d→D when a
  vendor is at `VF` or a vendor's own current product status gives an affected
  product a `vendor_fix` remediation (extends CSB-15-004).

## Not in This Plan

- **Deployment per product and deployer.** D stays per participant; #5140 tracks
  the finer unit.
- **Splitting a case when a new affected product appears after `VF`.** Tracked as
  its own Idea (#6786).
- **Removing a product or withdrawing a status.** No message does either yet; an
  author supersedes its own status with a later one.
- **A third fix-readiness value, or a named roll-up.** Rejected in ADR-0220;
  partial readiness is each reader's own question over the CSAF statuses.
