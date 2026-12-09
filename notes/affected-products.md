---
title: "Fix Readiness Reads Product Statuses: Implementation Plan"
status: draft
kind: plan
tracks:
  - "#6782"   # fix readiness agrees with product statuses
  - "#5413"   # epic: fix states per role
description: >
  How fix readiness comes to agree with a vendor's own product statuses
  (ADR-0220, #6782): the VF agreement check at both ends, the deployer gate's
  product-level fix, the table of decision points that read fix readiness, and
  the requirement text the implementation adds. The built products, statuses,
  report statements and projection are guidance in notes/case-products.md.
related_specs:
  - specs/case-management.yaml
  - specs/csaf-report-content.yaml
  - specs/cs-behavior.yaml
  - specs/received-status-handling.yaml
  - specs/participant-role-management.yaml
  - specs/em-behavior.yaml
  - specs/vultron-protocol-spec.yaml
related_notes:
  - notes/case-products.md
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

# Fix Readiness Reads Product Statuses: Implementation Plan

A vendor's participant record holds its products, and every participant's
statements about them, as authored product statuses (ADR-0220). The products,
statuses, report statements and CSAF projection are built; how to read and
extend them is `notes/case-products.md`. What remains is fix readiness agreeing
with the vendor's own statuses (#6782).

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
