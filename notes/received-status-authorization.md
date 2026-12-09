---
title: "Received-Side Status Authorization: One Gate"
status: active
kind: guidance
description: >
  How a CASE_MANAGER turns an inbound status claim into case state: the
  one-move-one-mover pipeline (ADR-0108), the adoption gate whose
  authorization also covers the embargo teardown (ADR-0210), whole
  accept or reject of a received status (ADR-0107), CaseStatus emission
  authority, the evidence a non-owner's claim needs to be adopted, and the
  evidence lift that does not wait on adoption.
related_specs:
  - specs/behavior-tree-node-design.yaml
  - specs/received-status-handling.yaml
  - specs/case-ledger-processing.yaml
  - specs/behavior-tree-integration.yaml
  - specs/cs-behavior.yaml
  - specs/embargo-policy.yaml
  - specs/em-behavior.yaml
  - specs/sync-ledger-replication.yaml
  - specs/protocol-asks.yaml
  - specs/case-management.yaml
related_notes:
  - notes/embargo-lifecycle.md
  - notes/bt-integration.md
  - notes/call-out-configuration.md
  - notes/message-type-reference.md
  - notes/bt-pitfalls.md
  - notes/case-communication-model.md
  - notes/case-joining.md
  - notes/protocol-asks.md
  - notes/case-state-model.md
relevant_packages:
  - vultron/core/behaviors/status
  - vultron/core/behaviors/report
  - vultron/core/behaviors/sync
  - vultron/core/use_cases/received
---

# Received-Side Status Authorization: One Gate

The tree shapes are in the module docstrings of
`vultron/core/behaviors/status/add_participant_status_tree.py` and
`add_case_status_tree.py`; this note keeps the rules that are easy to break.

## One move, one mover: the pipeline is the authority (ADR-0108)

A participant-state move arrives in two layers: the **act** (an activity such as
`Accept(Offer(VulnerabilityReport))`, `Join(VulnerabilityCase)` or
`Accept(Invite(EmbargoEvent))`) and the **declaration**
(`Add(ParticipantStatus)` / `Add(CaseStatus)`). Both are expected, and neither is
"the" authoritative form (RSH-08-002). Authority is a property of the pipeline:

- **Only the CASE_MANAGER turns an announcement into case state.** It applies the
  state machine's acceptance rule to the *sender's* declaration, whichever
  message carried it (RSH-06-006, RSH-08-001). A participant declares in
  `Add(ParticipantStatus)`; `Add(CaseStatus)` is the CASE_MANAGER's own
  (RSH-04-005). Every other participant applies the ledger (PCR-03-001,
  RSH-08-003).
- **One RM acceptance rule, from one place.** The activity-typed RM handlers and
  `CheckParticipantStatusAcceptableNode` share `classify_rm_declaration`
  (`core/states/rm.py`), composed by `report/rm_declaration_tree.py`. Tests on
  both paths run one table, `test/support/rm_declaration.py`. Do not give a new
  RM handler its own adjacency check.
- **Received-side state writes are CASE_MANAGER-gated** (`manager_effects`); a
  replica stores the activity and converges on the `Add(CaseLedgerEntry)`
  fan-out. `test/architecture/test_received_tree_state_writes_are_gated.py`
  enforces it, and every committed semantic type must be replayed
  (`test/architecture/test_ledger_semantic_types_are_replayed.py`).
- **Add the replay node before gating the effect.** Gating a state-writing
  effect whose semantic type no replica replays blinds every replica (RSH-08-004
  before RSH-08-003).
- **The one exception** is a signatory whose ledger stream is paused: the
  CASE_MANAGER's `Announce(<the Update>)` of the end or of a shorter revision is
  its only channel (ADR-0212), so it applies its own teardown
  (through the one apply function, ADR-0124) or revision (through
  `EmbargoLifecycle`), gated on `AwaitsEmbargoEndingNoticeNode` (CM-31-010).

## One authorization gate (ADR-0210)

A CASE_MANAGER receiving `Add(ParticipantStatus)` answers one question, behind
one seam: **adoption** — `StatusAdoptionGate`: is the sender's claimed
`CaseStatus` canonical for the case? A Fallback whose first child,
`SenderIsCaseOwnerNode`, is a hard bypass: the CASE_OWNER's updates are
authoritative by definition, so asking them to approve their own update would
be circular.

**Adoption authorizes the teardown (ADR-0210).** An adopted P, X or A value
ends an active embargo in the same act, with no second gate: asking the Case
Owner again about a value it already authorized, or reported itself, is
circular, and a refusal would leave P, X or A beside an active embargo, which
CSB-18-002 to CSB-18-004 forbid. Do not add an authorization step between
adoption and teardown. A policy that must delay a teardown decides at
adoption, by not adopting yet. The teardown runs inside `TeardownOrSkip`, a
`FailureIsSuccess` that logs each absorbed failure at WARNING, so a teardown
that fails for another reason still leaves the tree `SUCCESS` and is never
silent; the CSB-18 diagnostic also reports an embargo it leaves in force.

On the adoption path the gate, the canonical write and the teardown run in one
tree, in order, with no inbox round-trip (RSH-01-003, RSH-01-004).
`add_case_status_tree` runs none of them: it is admitted only at a participant
replica, from the CASE_MANAGER, and writes nothing on receipt (RSH-04-005,
RSH-08-003).

**The evidence lift does not wait on adoption (CM-34-013).** After the
adoption, adopted or withheld, the tree adds each evidence reference of the
status's bases that the case lacks as a case reference. Reason: a basis is an
observation recorded as received (RSH-09-016), so the lift sits outside
`AdoptStatus` (the maintainer on PR #7141, 2026-12-08).

**Assert a P/X/A report against `case.current_status`, not the sender's
record.** Teardown reads the report itself, so checks on the sender's record
pass even when the adoption commit adopts nothing (#4956).

**The adoption seam is a call-out that requires Case Owner approval by
default** (RSH-07-001, ADR-0076). A permissive backend
(`STATUS_AUTHORIZATION_PERMISSIVE` in
`vultron/core/behaviors/call_out/bundles/status_authorization.py`) MAY be
configured for trusted or demo deployments, but MUST be explicit (RSH-07-003)
and MUST NOT be used to route around a gate that is refusing (RSH-07-005).

**A claim without verified evidence is declined ahead of the adoption
call-out (RSH-07-009, RSH-07-010).** The non-owner child of the gate is a
Sequence: `PublicStateClaimsSupported` (evidence present), the
`VerifyPublicStateEvidence` Evaluator call-out (evidence verified), then
`CaseOwnerApprovesStatusUpdate`. A status that newly raises P, X or A with no
basis linking evidence is not adopted under any bundle, the permissive one
included; do not move the presence rule into a backend, or a deployment that
swaps the backend would lose it. The verification is the bundle's
`verify_public_state_evidence_factory`, asked only about a status that newly
raises P, X or A; its default in every core bundle answers verified, and a
deployment injects its real check there. Reason: the
maintainer on #6932, "Build the refusal now", on #7195, and on #7212, "make
sure the verifier is an evaluator callout shape"; a declined claim is still
recorded (RSH-07-009).

**Do not complete `RequireCaseOwnerApprovalNode`.** It is a deny-always stub
because an Evaluator asked "is this approved?" at the moment approval is first
needed can only ever answer *no*. RSH-07-004 (ADR-0080) replaces it with a
conversation-state routing subtree that reads authorization from the ledger and
asks the owner when none is recorded; see [protocol-asks.md](protocol-asks.md).
Tracked by #2885.

**Threat monitoring is event-driven.** A sentinel actor (or any informed
participant) posts `Add(ParticipantStatus)` carrying the P/X/A change; the
CASE_MANAGER's received tree decides whether to adopt it. The simulation
`MonitorThreats` nodes are fuzzer stubs for the sentinel's internal logic and
are not wired into the received pipeline (see
`docs/developer/reference/bt-fuzzer/rm-threat.md`).

## Whole accept or reject (RSH-09, ADR-0107)

`CheckParticipantStatusAcceptableNode` accepts a received `ParticipantStatus` as
sent or refuses all of it; `CheckCaseStatusAcceptableNode` does the same for
`CaseStatus`, at the participant replica that is its only receiver
(RSH-04-005, RSH-09-005). Rules:

- **Never record a status nobody sent.** No guard rewrites the received status
  and no node patches the ledger snapshot: the ledger records what was asserted
  and every replica copies it (RSH-09-001, CLP-07-013, CM-23-016).
- **An omitted dimension is absent, not refused.** A status with no `vf`, `d`
  or `caseStatus` is recorded without them; filling them from the receiver's
  own state would record a value the sender never sent (ADR-0075). Judge each
  dimension against its most recent recorded value, not the latest status's,
  or an omission resets the baseline and a later regression passes
  (`RecordedBaseline`, RSH-09-003). `rm` is never omitted: a status without
  `rmState` states `START`.
- **Report every reason.** The refusal notice names each refused dimension and
  why, so the sender fixes the update in one round trip (RSH-09-002,
  EH-07-001).
- **The guards are read-only and run before the commit** (CLP-10-006,
  CLP-10-009). A refused regression still owes the RSH-06-004 note: the guard
  publishes the anomaly before it fails, and the note runs as a
  `refusal_effects` (CLP-10-041).
- **`em` is never judged from a participant status.** EM is derived from the
  embargo register; a received `CaseStatus` whose EM differs from
  `case.em_state` is refused (RSH-09-005, ADR-0212).
- **Emit, receive and replica-apply share one entailment evaluator**,
  `composite_state_violations()` in
  `vultron/core/states/composite_state_invariants.py`, evaluated on the status
  as received (RSH-09-004). No path calls an individual `violation_*` function.
- **RM↔VF and RM↔D are sound, not complete.** `RM_STATES_CONSISTENT_WITH_FIX`
  approximates "passed `RM.ACCEPTED`" with the states reachable from it, so a
  peer that accepts and reports a ready fix in one message is accepted.
  Tightening it needs RM history (ISSUE-3015).

## Embargo teardown on P, X or A

`ThreatTerminationBranchNode` fires `terminate_embargo_bt` when the canonical
`CaseStatus` carries CS.P, CS.X or CS.A (RSH-03-001 to RSH-03-003; CS.A is this
codebase's rule, RSH-03-007). It does no sender check: authorization happened
at adoption (ADR-0210).

- **Only the CASE_MANAGER runs the teardown.** The branch is built only by
  `add_participant_status_tree`, under its CASE_MANAGER gate
  (`test/architecture/test_teardown_branch_sites.py`); a replica learns the
  teardown from the committed entries and never asks for one (RSH-03-004). Do not
  add a teardown to a tree a replica runs, or the out-of-order ask of #4149
  returns.
- **Judge the PXA↔EM entailment per act, not per entry** (CSB-18-002 to
  CSB-18-004, ADR-0210). The adopting act writes its case status snapshot
  before the teardown (RSH-01-004), so that one entry carries the value beside
  the active embargo; the act's last entry must not.
- **A failed teardown leaves the PXA↔EM entailment violated** (CSB-18-002 to
  CSB-18-004). On the authorized path the teardown ends the embargo and no
  violation remains; the check is a safety net (ADR-0210).
  `PxaEmInvariantDiagnosticNode` detects it after the cascade in
  `add_participant_status_tree`, at the CASE_MANAGER only, and commits a note as
  its own `add_note_to_case` entry, so a lagging replica never reports the gap
  (RSH-06-004, #4829).

## CaseStatus emission authority (RSH-04)

- **Only the CASE_MANAGER emits `Add(CaseStatus)`.** Other participants embed a
  suggested `CaseStatus` in `Add(ParticipantStatus)` and let the gate decide
  (RSH-04-001, RSH-04-007).
- **Refuse `Add(CaseStatus)` from anyone else, and at the CASE_MANAGER.**
  `add_case_status_tree` has no adoption gate, so admitting it from a
  participant skips the Case Owner's approval (RSH-04-005, RSH-07-001). The
  CASE_MANAGER still moves the case status: by its embargo trees and by adopting
  any participant's `Add(ParticipantStatus)`, its own included.
- **Every CASE_MANAGER-side EM or P/X/A mutation is followed by a canonical
  `CaseStatus` ledger write** through `EmitCaseStatusUpdateNode` (RSH-04-002,
  RSH-04-003); without it every replica stays stale. Wire it after any new EM
  lifecycle node.
- **Adoption passes the report to the snapshot.** On the participant path the
  case has not moved when `EmitCaseStatusUpdateNode` runs, so a bare snapshot
  re-commits the old P/X/A. Pass `reported_status_id`; the node adds every
  P/X/A latch the report sets and clears none (`adopted_pxa`, RSH-01-005, #4956).
- **A snapshot that changes nothing is not written.** The node compares EM and
  P/X/A with the last committed `CaseStatus` entry, not `case.current_status`,
  which already carries the register's EM stamp, so comparing with it would miss
  every EM change (RSH-04-004, CLP-07-013, #5123).
- **Write directly, never through the inbox.** The CASE_MANAGER records its own
  state change by an inner commit, not by sending `Add(CaseStatus)` to itself
  (RSH-04-006, ADR-0108). The inbox gates exist for *external* suggestions.
