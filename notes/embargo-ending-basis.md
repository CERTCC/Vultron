---
title: "How an Embargo Ends: Public-State Basis and Embargo-Ending Measures"
status: draft
kind: plan
tracks:
  - "#6896"   # evidence becomes case references at the Case Owner's choice
  - "#6898"   # breach path preferences
  - "#6900"   # demos publish only after a normal end
  - "#6721"   # epic: the measures judge how each embargo ended
  - "#5678"   # epic of #6900
description: >
  The rest of the plan for ADR-0226, whose status basis, teardown cause and
  outlive goal are built: the Case Owner decides whether a basis's evidence
  becomes case references, the measures record embargo breaches by who made the
  vul public, and the demos publish only after a normal end. Holds each open
  ruling with its reason and the requirement text each part adds.
related_specs:
  - specs/status-dimension-objects.yaml
  - specs/received-status-handling.yaml
  - specs/em-behavior.yaml
  - specs/response-format.yaml
  - specs/case-management.yaml
  - specs/case-event-history.yaml
  - specs/case-shadow.yaml
  - specs/case-ledger-processing.yaml
  - specs/cs-behavior.yaml
  - specs/vultron-protocol-spec.yaml
related_notes:
  - notes/embargo-lifecycle.md
  - notes/case-event-history.md
  - notes/bt-integration.md
related_adrs:
  - docs/adr/0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md
  - docs/adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md
  - docs/adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md
relevant_packages:
  - vultron.core.models
  - vultron.core.behaviors
  - vultron.wire.as2
  - vultron.measure
  - vultron.demo
---

# How an Embargo Ends: Public-State Basis and Embargo-Ending Measures

The measures judge an embargo by what made it end (ADR-0226). A planned
disclosure follows a normal end; a P, X or A that arrives while the embargo is
active is a bad end, and the status that raised it says why. Built
already: the status basis (SDO-03-011 to SDO-03-015, RSH-09-014 to RSH-09-018;
`vultron/core/models/public_state_basis.py`), the teardown's `inReplyTo` to the
status that started it (EMB-13-018), the outlive goal (CEH-04-019, CEH-04-020,
CEH-08; `vultron.measure.preferences`) and its action rules (SHD-05-031,
SHD-05-032). What follows is the rest.

## Rulings and Their Reasons

- **A planned disclosure follows a normal end.** A publication counts as planned
  only at or after the end time, or after an early end on the embargo's own terms
  (fixes ready or deployed). Reason: the Case Owner tracks the case but does not
  dictate others' behavior, so its publication is not planned by fiat; and a
  participant can break an embargo of its own free will and still report that it
  published, so "any participant's publication" would score a breach as planned.
  The CASE_MANAGER runs its end-time check before it judges a received status
  (a clock decision, CLP-10-025), so a publication received at or after the end
  time follows the end on the ledger and needs no tie rule.
- **The basis is structured, with text and evidence beside it.** Reason: a
  measure reads only a value from a fixed list (EMB-13-004 sets the same rule for
  a termination's `summary`), and a status update has room to share evidence for
  whatever state it asserts.
- **Evidence uses the case's reference format** (`CaseReference`, whose link
  carries the CVE data model's reference tags), written by the status's sender.
  Reason: it already matches the needed shape and the case already holds it.
- **Who made it public:** the sender, another participant it names, someone
  outside the case, or unknown. A carries evidence, because attacks are
  observed, not published. Reason: the measures split bad endings by who, so a
  participant's breach is told apart from an outside leak.
- **A basis is an observation, recorded as received.** Each basis supports its
  flag on its own; several for one flag, even from one sender, are kept side by
  side, and their "who" values are implications about cause, not a
  contradiction. The receiver refuses only a basis it cannot read (RSH-09-014,
  RSH-09-017). Reason: "I posted to reddit" and "I saw this on reddit", with
  links, are both true, and either shows the information is public (maintainer,
  PR #7082, 2026-12-08).
- **The Case Manager or Case Owner decides what the observations mean.**
  Choosing between "who" values, such as for breach attribution (#6898), is
  interpretation work and is not done yet. Reason: "it's still up to the Case
  Manager/Case Owner to decide what to do with those observations" (maintainer,
  PR #7082, 2026-12-08).
- **A breach is a path preference, not a desideratum.** Reason: case advice
  already penalizes publishing during an embargo through "the embargo ends on its
  own terms before P", so the new fact adds attribution, which needs no chance
  model.
- **Lifting evidence into the case's references is the Case Owner's choice.** It
  may delegate the choice to the CASE_MANAGER and set "add automatically" as a
  default policy; this codebase implements that default as a project choice. The
  protocol says only that the choice is the Case Owner's.
- **Demos publish only after a normal end.** Reason: a demo that publishes during
  its embargo looks like a rogue publication, which none of them intends.

## Means Decided Without a Ruling

- **A basis is optional.** A raised flag with none reads as unknown, so a peer
  that sends none is not refused (receive liberally, as RSH-09-003 does for an
  omitted dimension).
- **Only the adopting case status carries a basis.** Later snapshots (an EM
  change, a teardown) carry none, and a report that only adds a basis for a flag
  the case already holds commits no case status (RSH-04-009). Reason: a case
  status is not changed after it is appended. An adoption carries every basis
  its report states, so a flag can gain a basis on a later adoption. A measure
  reads a flag's basis from the adopting case statuses in the history, or from
  the received participant statuses, never from the current case status (#6898).
- **The CASE_MANAGER carries the basis as received** on the status it records
  (RSH-09-010). On the case status it adopts from it, "the sender" becomes the
  sender's actor id, so the case status does not read as the CASE_MANAGER's own
  publication.

## Requirement Text the Work Adds

IDs are proposals; each Task takes the next free ID in the named group.

### Lifting evidence (case-management, beside CM-34)

- Whether a basis's evidence references become case references MUST be the Case
  Owner's choice. The Case Owner MAY delegate it to the CASE_MANAGER and MAY set
  adding them automatically as a default policy.
- In this codebase the default policy MUST add them automatically, through the
  reference-offer path (CM-34-003, CM-34-005).

### The measures (case-event-history)

- A public awareness, public exploit or observed attacks event MUST carry the
  bases its status stated, or record that it stated none (beside CEH-04-007).
  Which "who" a measure counts when bases differ is the deferred
  interpretation above; settle it before writing the breach requirements.
- The path preferences MUST count, for each participant, each P or X it made
  public while an embargo was active, by its own basis or another participant's
  naming it; and for the case, its breaches, outside leaks and unknown causes.
