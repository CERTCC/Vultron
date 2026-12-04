---
title: "Projecting a CSAF Document From a Case (Design Direction)"
status: draft
kind: plan
tracks:
  - "#5130"
  - "#6758"   # epic: CVE record and Vulnerability Note adapters on the same port
description: >
  Design direction for producing a CSAF 2.1 document from a participant's case
  replica (ADR-0219): a call site's profile cuts the case and its ledger into a
  preview, and a CSAF renderer translates only the preview. The profiles, the
  preview's ledger list, the renderer, the format-neutral port and the two call
  sites are built (CSAF-06), the vendors' products and statuses and the
  category selection included; this holds the rules a later format adapter
  follows.
related_specs:
  - specs/csaf-report-content.yaml
  - specs/case-management.yaml (CM-17)
  - specs/message-validation.yaml (MV-12)
  - specs/behavior-tree-integration.yaml (BT-20-004)
related_notes:
  - notes/selective-disclosure.md
  - notes/csaf-report-content.md
  - notes/vulnerability-items.md
  - notes/core-wire-rendering-port.md
  - notes/wire-core-boundary.md
relevant_packages:
  - vultron/core/models
  - vultron/wire/csaf
  - vultron/core/behaviors/report
  - vultron/adapters/driving/fastapi
---

# Projecting a CSAF Document From a Case (Design Direction)

A participant produces a CSAF 2.1 document from its replica in two steps: its call
site's profile cuts the case into a preview, then a renderer translates the
preview into CSAF (ADR-0219). Built: the public and joined profiles
(`vultron/core/models/case_projection_profile.py`), the preview's ledger list and
`CasePreview.for_projection`, the cut and the call site's inputs
(`ProjectionCut`, `ProjectionInputs` in `vultron/core/models/case_projection.py`)
and the CSAF renderer
(`vultron/wire/csaf/projection.py`); `specs/csaf-report-content.yaml` CSAF-06
states their rules. Both call sites project through
`vultron/core/services/case_projection.py` and the port
`vultron/core/ports/case_projection.py`.

## Where the Code Goes

- **A later format is an adapter, not a port.** The projection port takes a
  `ProjectionCut` and `ProjectionInputs`, neither of which names a format. A CVE
  record drafted at the CVE ID assignment call-out and a CERT Vulnerability Note in
  the VINCE publication format (#6759, #6760) are adapters under
  `vultron/adapters/driven/case_projection/`, beside the CSAF one. A port shaped
  for one format would make each later format build a port of its own (CS-22-001).
- **A format's own choices stay in its adapter.** The CSAF adapter takes the
  category from `csaf_category(preview, inputs)`, the one selection both call sites
  reach, so a new category is a change to that function and to
  `vultron/wire/csaf/profiles.py`, never to a call site (CSAF-06-004).
- **A format reads products from the vendor records the cut shows.** The profile
  has already chosen whose statuses those records hold (CSAF-06-014), so an adapter
  only chooses one status per product where its format needs one, as the CSAF
  adapter does (CSAF-06-016).
- **A runner of the publication tree passes the port.** No use case runs the
  tree yet. The one that does gives its `BTBridge` a `case_projection_port`
  (`CsafProjectionAdapter`), because the DETERMINISTIC draft raises
  `VultronWiringError` without one and has no fallback (ADR-0219).
- **No invite-site call site yet.** It waits until Vultron can invite a party that
  does not use Vultron.
