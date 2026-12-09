---
title: Selective Disclosure and Redaction (Design Direction)
status: draft
kind: plan
tracks:
  - "#3258"
  - "#5090"
  - "#6257"
  - "#2567"
description: >
  Design direction for referencing objects without inlining them, and for
  previews beyond the case's, which reuse the preview-only redaction marker
  (ADR-0193) and the field-by-field profile (ADR-0217). The delivered case
  preview, its profile and the loose forms are in notes/stub-objects.md.
related_specs:
  - specs/message-validation.yaml (AKM-03-001, MV-10-002, MV-12)
  - specs/actor-knowledge-model.yaml (AKM-05-006, AKM-05-007)
  - specs/case-management.yaml (CM-09-001, CM-17-005, CM-17-010, CM-17-013, CM-17-025)
related_notes:
  - notes/stub-objects.md
  - notes/wire-core-boundary.md
  - notes/protocol-asks.md
  - notes/as2-vocabulary-alignment.md
relevant_packages:
  - vultron/wire/as2
  - vultron/core/models
---

# Selective Disclosure and Redaction (Design Direction)

In this codebase outbound initiating activities carry full inline typed objects
(AKM-03-003, a prototype shortcut; the protocol allows either form, AKM-03-001).
That raises two concerns this plan addresses, beyond the one sanctioned
`VulnerabilityCase` stub ([stub-objects.md](stub-objects.md)):

1. **Verbosity**: inlining a full case or report in every activity that
   references it may become a performance problem.
2. **Privacy**: an actor may want to convey an object's identity and type without
   its contents.

## Dereferencing a URI Reference (#3258)

In AS2 the idiomatic way to reference an object you are not inlining is a URI or
a `Link`, which the receiver dereferences. Vultron resolves only a few references:
a participant fetches a case object from the CASE_MANAGER's case-scoped read
(AKM-05-006) when an activity cannot be classified without it, and the other
cases AKM-05-007 lists. A `Link` is never resolved, so a sender must still inline
the full object or accept an opaque reference. This is a prototype limitation,
not a production property, so dict-shaped partial objects must not become the
workaround.

## What a Redaction Is, and Is Not (ADR-0193)

A redaction is a `Redacted` marker inside a preview: a value the sender has and
withholds from this recipient. Its wire form and the receiver's reading are
MV-12-001 to MV-12-006; the marker type is `vultron/core/models/redacted.py`.
The case stub is the first preview (ADR-0205); wider previews (report, reserved
vul record, draft advisory) are #6257.

- **Previews only.** Withholding one field of an otherwise full object is not
  supported: the shared, hash-chained ledger would hide it from the whole case
  anyway (MV-12-002).
- **Not anonymity.** Hiding a participant's identity (#2562) gives the others a
  working stand-in, an alias a Coordinator relays through, held in the shared
  case for good. A redaction is a visible gap, usually lifted on admission, and
  a redacted identity cannot be addressed.
- **The case preview is the invitee's redacted view.** An invitee sees the case
  only through the preview the stub Invite carries, under the real case ID
  (CM-09-001); no separate redacted case type exists. Hiding the case's identity
  from invitees is an open idea (#6981), so nothing here is built or tested for it.

## A Preview Is Cut by a Profile (ADR-0217)

The case preview is cut from the case field by field: the protocol sets an
envelope, the operations each field permits, and this codebase picks one per
field in a static profile, so the cut makes no choice per invitation. The
case's profile, its loose forms and the receiver's envelope check are built;
their rules are in [stub-objects.md](stub-objects.md), and the field table is
in `docs/reference/case_model_fields.md` § `CasePreview`.

A wider preview (report, reserved vul record, draft advisory, #6257) takes the
same shape: a hand-written loose type of its object, a profile naming every
field, and an envelope check where its receiver recognizes it by position. A
later profile may share a loose type, which is why the check is not in the
type.
