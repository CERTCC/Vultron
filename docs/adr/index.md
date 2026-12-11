---
description: >
  Decision records for the Vultron project.
stakeholder_type: [project-contributor]
---

# Decisions

This section contains decision records for the Vultron project.

## What is an ADR?

An architectural decision record (ADR) is a document that captures an important architectural decision made along with its context and consequences.
We're using the expanded concept of an *Any Decision Record* (ADR) to capture any decision that is important to the project, not just architectural decisions.
We use [Markdown Any Decision Records (MADR)](https://adr.github.io/madr/) to document our architectural decisions.

### When to write an ADR

The primary signal for an ADR is **evaluated alternatives**: if you considered
more than one option and rejected at least one, document the decision. The
record preserves context for future maintainers who might otherwise re-open
a settled question.

Concretely, write an ADR when:

- You adopted a structural or architectural approach over one or more
  alternatives (e.g., hexagonal architecture over layered, SQLModel over
  TinyDB).
- You made a one-time process or tooling decision with lasting project-wide
  impact (e.g., CalVer over SemVer, pinning CI action SHAs).
- A decision will be hard or costly to reverse, so the rationale should be
  preserved explicitly.

**ADR vs. spec**: an ADR records *why* a choice was made; a spec entry records
*what* the system must do going forward. When a significant decision also
generates recurring testable requirements, create both — see
`notes/specs-vs-adrs.md` for the full delineation guidelines and worked
examples.

You do **not** need an ADR for:

- Uncontested conventions with no real alternatives (write a spec entry
  instead).
- Small tactical choices where the rationale is obvious from the code.

If you're unsure, err on the side of writing one — a brief ADR is better than
losing context.

### Revising vs. amending an ADR

An ADR is a historical record.
It answers what we decided and why, given what we knew at the time — a question whose answer cannot go stale, because the past does not change.
It is not a description of the current codebase.

That distinction decides most editing questions.
When an ADR names a function, a module path, or a class that was later renamed or deleted, the decision still stands and the record is still accurate about the decision; only its description of the code has aged.

**A refactor is never responsible for updating an ADR.**
Renaming a symbol or splitting a module does not oblige you to touch any ADR that mentions it.
If a decision has consequences that future code must obey, those belong in a spec requirement or a `notes/` file, which carry an obligation to stay current that an ADR does not.
Record them there and cite the ADR as provenance — see `notes/specs-vs-adrs.md` for the delineation and MS-11-004 and MS-11-010 for the bidirectional citation pattern.
A spec or note MUST NOT resolve its own meaning by pointing into an ADR body; cite the ADR for *why*, and state the rule where the reader already is.
MS-11-007 makes that normative for any numbered part of a body, whether a detail, rule, step, option, part, invariant or section number, and a test fails any such citation under `specs/` or `notes/`.
An ADR citing a numbered part of another ADR is fine — that is history citing history.

**An aged code reference in an ADR body is not a defect.**
Per [ADR-0127](0127-decision-records-leave-routine-agent-context.md), the existing stale paths and symbols across the corpus are not a backlog and no scrub is owed: a reference in a record's context or validation prose is an accurate account of the code as it then stood.
Enforcement is forward-only — a reference newly written into an ADR should resolve on the day it is written.
The `adr-added-reference-check` pre-commit hook and its pull-request twin fail a backticked path or code symbol that an edit adds and that resolves nowhere, and never judge a reference already on the merge base (MS-15-006, MS-15-008, MS-15-009).
A record that deliberately names a removed symbol opts out with `lint_suppress: [phantom_symbol_ref]`, or `[phantom_path_ref]` for a path (MS-15-007).

**How to edit an ADR**: follow the edit tiers in [ADR-0120](0120-adr-lifecycle-epochs-and-edit-tiers.md), which key off the ADR's epoch: how long ago it was last materially changed, and whether a tested spec requirement depends on it yet.
Editorial fixes and appended annotations are allowed at any time and change neither `updated` nor `revision`.
A clarification that does not alter what anything built on the ADR must do is appended as a dated note, rather than written over the original text.
A material change bumps `updated` and `revision`; on an `accepted-provisional` ADR, ask the human whether to edit in place or supersede.
On an `accepted` ADR, a material change to one detail with the chosen option intact is a dated Amendment that quotes the text it replaces.
A change of the chosen option is a new ADR that supersedes the old one; the old one is restored to its original text, marked `superseded`, and moved to `archived/` (MS-14-004).
Never rewrite an accepted ADR under its own number.
The `adr-lifecycle-check` pre-commit hook holds one part of this mechanically: on an ADR that is `accepted`, or was last changed 28 or more days ago, it refuses a changed `## Decision Outcome` or `## Considered Options` section that adds no new dated Amendment heading (MS-14-009).
It also refuses an `updated` bump that carries no `status_override` on an ADR past its first epoch (MS-14-024).
It refuses a `status` moved back, or moved ahead of its epoch, unless the same change adds or changes a `status_override` that names a human's reason (MS-14-012, MS-14-029).
It reads no other section and does not check that an Amendment quotes what it replaces, so the remaining tiers are yours to honour.

**What not to write into an ADR body.**
Implementation detail that drifts independently of the decision costs a future reader — including an agent with a limited context window — attention on claims that were true once and are not checkable now.

- A statement about a completed migration step — "X is deleted", a struck-through progress list, a renaming checklist — is project tracking, not a decision.
  Record it in the issue that does the work.
  Deleting it is an editorial edit wherever it sits outside `## Decision Outcome` and `## Considered Options`.
  Inside either of those, on an `accepted` ADR, the hook above refuses the deletion on its own, so leave it for the next material change or supersession to carry.
- A count, a metric, or a `file.py:line` citation goes stale on the next unrelated edit.
  State the rule and point at where the live answer lives.
  MS-16-001 and MS-16-002 in `specs/meta-specifications.yaml` set out the same principle for specs, notes and AGENTS.md.
  They do not extend to ADR bodies, so no check enforces this advice there: [ADR-0127](0127-decision-records-leave-routine-agent-context.md) decided that a body is read as history, so a dated figure in one stays correct as of its date.
- A description of how the code looked when the decision was made is legitimate context, because it is part of why the decision was needed.
  Write it so it reads as of its time, and annotate anything since removed.
  [ADR-0063](0063-wire-rendering-port-for-core-objects.md) is the house style, noting inline that "that mechanism and that module were **deleted** in #2940".
  A reference marked that way is dead but not misleading.

**On the former guidance in this section.**
Until 2026-10-09 this section asked authors to revise an accepted ADR body in place so that a reader would meet only currently-accurate statements (ISSUE-1777), and discouraged appended amendments for the same reason.
That pursued the goal above — keeping stale detail out of a reader's way — through the only mechanism available while every ADR body was read as routine context: keeping the bodies current.
Keeping implementation detail out of the body in the first place serves the same goal without asking a historical record to change, and without conflicting with the lifecycle rules that ADR-0120 and MS-14-009 now set.
Records revised in place under the former guidance, such as [ADR-0098](0098-demo-scenarios-self-register.md), are left as they are.

### How to write an ADR

For new ADRs, please use [adr-template.md](_adr-template.md) as basis.
More information on MADR is available at <https://adr.github.io/madr/>.
General information about architectural decision records is available at <https://adr.github.io/>.

## Accepted ADRs

- [ADR-0000 Record architecture decisions](0000-record-architecture-decisions.md)
- [ADR-0001 Use Markdown Any Decision Records](0001-use-markdown-any-decision-records.md)
- [ADR-0002 Model Processes with Behavior Trees](0002-model-processes-with-behavior-trees.md)
- [ADR-0003 Build our own Behavior Tree engine in Python](0003-build-custom-python-bt-engine.md) — partially superseded by 0008-use-py-trees-for-handler-bt-integration.md
- [ADR-0004 Use factory methods for common BT node types](0004-use-factory-methods-for-common-bt-node-types.md)
- [ADR-0005 Use ActivityStreams Vocabulary as the basis for Vultron Message Formats](0005-activitystreams-vocabulary-as-vultron-message-format.md)
- [ADR-0006 Vultron Release Versioning](0006-use-calver-for-project-versioning.md)
- [ADR-0007 Introduce a Behavior Dispatcher Between Inbox Handling and Behavior Execution](0007-use-behavior-dispatcher.md)
- [ADR-0008 Use py_trees for Behavior Tree Execution in Handler Integration](0008-use-py-trees-for-handler-bt-integration.md) — partially supersedes 0003-build-custom-python-bt-engine.md
- [ADR-0009 Adopt Hexagonal Architecture (Ports and Adapters) for Vultron](0009-hexagonal-architecture.md)
- [ADR-0010 Standardize Object IDs to URI Form](0010-standardize-object-ids.md)
- [ADR-0011 Remove API v1 and consolidate vocabulary examples into API v2](0011-remove-api-v1.md)
- [ADR-0012 Per-Actor DataLayer Isolation](0012-per-actor-datalayer-isolation.md) — partially superseded by docs/adr/0073-per-actor-storage-isolation.md
- [ADR-0013 Unify RM State Tracking into Persisted VultronParticipantStatus Records](0013-unify-rm-state-tracking.md)
- [ADR-0014 Pin GitHub Actions to Full Commit SHAs with Version Comments](0014-sha-pin-github-actions.md)
- [ADR-0016 Replace TinyDB with SQLModel/SQLite DataLayer Adapter](0016-sqlmodel-sqlite-datalayer.md)
- [ADR-0018 Canonical Case History Convergence on `CaseLogEntry`](0018-canonical-case-history-convergence.md)
- [ADR-0019 Separate the Case Ledger from the Per-Actor Process Log](0019-separate-case-ledger-from-process-log.md)
- [ADR-0020 Move Inbox Orchestration into a Core BT Module with a Typed `process_payload` Seam](0020-inbox-bt-orchestration.md)
- [ADR-0021 CaseActor Inbox Routing as the Sole Path to Canonical Ledger Entries](0021-caseactor-inbox-routing-canonical-ledger.md) — partially superseded by 0109-a-container-emits-only-as-actors-it-hosts.md
- [ADR-0022 Single BT Execution Per Inbox Delivery for Received-Side CaseActor Routing](0022-single-bt-execution-for-received-side-case-actor-routing.md)
- [ADR-0023 Introduce `CaseProposal` for Distributed Case Actor Initialization](0023-case-proposal-protocol.md)
- [ADR-0024 Capability Shape Taxonomy](0024-coordination-agent-taxonomy.md) — partially superseded by docs/adr/0097-capability-layer-four-shapes-and-core-declared-contracts.md
- [ADR-0025 Call-Out Point Abstraction Layer: Factory-Based Injection with Typed Backends](0025-call-out-point-abstraction-layer.md) — partially superseded by 0183-a-call-out-backend-answers-yes-no-or-error-and-the-seam-turns-the-answer-into-tree-behaviour.md
- [ADR-0026 CaseActor-Routed Actor Suggestion and Invitation Flow](0026-caseactor-routed-actor-suggestion.md)
- [ADR-0027 Exploit-Strategy Subtree Collapse: Five Simulator Nodes → EvaluateExploitStrategy](0027-exploit-strategy-bt-collapse.md)
- [ADR-0028 Publication-Intent Subtree Collapse: Bypass Leaves → Intent-Record-Driven Arms](0028-publication-intent-bt-collapse.md)
- [ADR-0029 Notification Loop Collapse: InjectParticipant → suggest-actor-to-case Protocol](0029-notification-loop-suggest-actor.md)
- [ADR-0030 Publish Leaf Expansion: Single Actuator → Draft-Review-Submit Pipeline](0030-publish-leaf-draft-review-submit-pipeline.md)
- [ADR-0031 Introduce `vultron/enums/` as a Bottom-of-Stack Neutral Layer for Cross-Cutting Enumerations](0031-vultron-enums-neutral-layer.md)
- [ADR-0032 Validate at the Edge, Promote to Strict Core Types](0032-validate-at-edge-promote-to-core.md)
- [ADR-0033 Lifecycle-Staged Domain Types Anchored on Guaranteed-Field Changes](0033-lifecycle-staged-case-types.md)
- [ADR-0034 DataLayer Port Returns Core Domain Objects](0034-datalayer-returns-core-objects.md)
- [ADR-0035 Core Activity Representation and Envelope Reconstitution](0035-core-activity-representation-and-envelope-reconstitution.md) — partially superseded by 0149-the-received-archive-is-the-sealed-received-body-read-through-a-read-only-view.md
- [ADR-0036 Per-Machine Dimension Objects for CaseStatus and ParticipantStatus](0036-status-dimension-objects.md)
- [ADR-0037 Buffer Out-of-Order `Announce(CaseLedgerEntry)` Instead of Dropping](0037-buffer-out-of-order-ledger-entries.md)
- [ADR-0038 Replace Six-Kind Spec Taxonomy with Four-Tier Portability Hierarchy](0038-four-tier-specification-taxonomy.md) — partially superseded by 0134-who-must-obey-a-rule-decides-its-spec-kind.md
- [ADR-0039 Resolve Wire Ambiguity Between OFFER\_CASE\_MANAGER\_ROLE and OFFER\_CASE\_OWNERSHIP\_TRANSFER via Dedicated Object Type](0039-offer-case-participant-role-wire-type.md)
- [ADR-0040 Introduce UseCaseResult Envelope; Do Not Introduce UseCaseRequest](0040-use-case-result-envelope.md)
- [ADR-0041 CASE_MANAGER-Authoritative Case Initialization](0041-caseactor-authoritative-case-initialization.md) *(revision 2)* — partially superseded by 0132-the-report-receiver-introduces-the-case-manager-to-the-reporter.md; supersedes 0015-create-case-at-report-receipt.md
- [ADR-0042 Deliver All Inter-Actor Communication over HTTP; Retire the In-Process ASGI Delivery Shortcut](0042-http-only-inter-actor-delivery.md) — partially superseded by 0109-a-container-emits-only-as-actors-it-hosts.md
- [ADR-0043 Use the ADR `status` Field as the Confidence Signal (Extend Its Vocabulary Rather Than Add a New Field)](0043-adr-status-as-confidence-signal.md)
- [ADR-0044 Adopt py_trees Typed Ports for BT Node Blackboard Contracts](0044-py-trees-typed-ports-adoption.md)
- [ADR-0045 Correct Field Assignment on `Create(VulnerabilityCase)` — `context` to Case URI, `inReplyTo` to Accept URI](0045-create-vulnerability-case-field-assignment.md)
- [ADR-0047 Report-to-Others Party Discovery: Sentinel Over Inline BT Loop](0047-report-to-others-sentinel-over-inline-bt.md)
- [ADR-0048 PEC `NO_EMBARGO` Means Absence of Embargo, Not Pre-Consent](0048-pec-no-embargo-is-absence-not-pre-consent.md) — partially superseded by 0122-per-embargo-participant-consent.md, 0212-how-embargo-status-and-participant-consent-are-recorded.md
- [ADR-0049 Core Does Not Model Inbound Protocol Error Message Types; No `create_inbound_error_followup_tree`](0049-core-does-not-model-error-message-types.md)
- [ADR-0050 Leave(VulnerabilityCase) Is the Canonical RM Case Closure Mechanism](0050-leave-vul-case-canonical-rm-closure.md)
- [ADR-0051 CaseActor Has Its Own RM Lifecycle Tracked via CaseParticipant](0051-caseactor-rm-lifecycle.md)
- [ADR-0052 Demo CI Job Structure: Accept Barrier + Concurrency Group Over Job Consolidation](0052-demo-ci-job-structure-barrier-accepted.md)
- [ADR-0053 Route Ownership-Transfer Offer and Accept Through the CaseActor](0053-ownership-transfer-routed-via-caseactor.md) — partially superseded by 0148-an-owner-proposes-an-ownership-transfer-offer-and-the-case-manager-makes-it.md
- [ADR-0054 Retain plan/incoming/learnings/ as a File Queue; Do Not Migrate to GitHub Issues](0054-learnings-queue-as-files-not-issues.md)
- [ADR-0055 CI Failure Alerting via GitHub Issues on Main-Branch and Scheduled Workflows](0055-ci-failure-alerting-via-github-issues.md)
- [ADR-0057 Rename `CVDRole.OTHER` to `CVDRole.OBSERVER` and Define Observer Participant Semantics](0057-observer-participant-role.md)
- [ADR-0058 Gate Demo Scenario Steps on Causal Preconditions, Not Temporal Order](0058-causal-gating-in-demo-scenarios.md)
- [ADR-0059 Buffer Pre-Genesis `Announce(CaseLedgerEntry)` and Drain on Case Seed](0059-buffer-pre-genesis-ledger-entries.md)
- [ADR-0060 Re-express the Legacy Case-State Invariants and Keep the Hypercube as Reference](0060-re-express-legacy-cs-invariants.md)
- [ADR-0063 Render Core Objects to Wire JSON Through a Driven Port; Remove `alias_generator` From All Core-Branch Types](0063-wire-rendering-port-for-core-objects.md) — partially superseded by 0099-one-object-model-as2-is-a-serialization.md, 0211-one-set-of-classes-for-the-domain-model-with-as2-as-its-wire-format.md
- [ADR-0064 Enforce Post-Construction Type Safety on the Core Branch Only, in Three Ratcheted Steps](0064-core-branch-validate-assignment.md)
- [ADR-0065 Carry the Embargo Invite RSVP Deadline on `Invite.end_time`](0065-embargo-invite-rsvp-deadline.md)
- [ADR-0066 Outbox Terminal State: Per-Activity Attempt Counter, 4xx Classification, and Dead-Letter Store](0066-outbox-terminal-state.md)
- [ADR-0067 Accept Non-Adjacent Forward RM Jumps and Notify; Refuse Backward Regressions Non-Silently](0067-rm-nonadj-accept-and-notify.md)
- [ADR-0068 Refuse Misaddressed Activities at the Inbox with a Synchronous 4xx](0068-inbox-refuse-misaddressed-activities.md)
- [ADR-0069 Adopt certcc.github.io/Vultron as the Initial Vultron Vocabulary Namespace Host](0069-vultron-namespace-uri.md) — partially superseded by 0106-versioning-machine-facing-interfaces.md
- [ADR-0071 CVE Eligibility: Reference Baseline over Normative Citation or Implementation-Defined](0071-cna-eligibility-reference-baseline.md)
- [ADR-0072 Use a Dedicated `stories:` Field for Spec-to-Story Traceability (Not `relationships:`)](0072-stories-field-for-spec-to-story-traceability.md)
- [ADR-0073 Give Each Actor Its Own Store; Delete the Unscoped DataLayer](0073-per-actor-storage-isolation.md) — partially superseded by 0109-a-container-emits-only-as-actors-it-hosts.md; partially supersedes 0012-per-actor-datalayer-isolation.md
- [ADR-0074 Treat Wire Activities as Immutable Artifacts; Freeze at Receipt and at Factory Seal](0074-wire-activity-artifact-immutability.md) — partially superseded by 0099-one-object-model-as2-is-a-serialization.md, 0211-one-set-of-classes-for-the-domain-model-with-as2-as-its-wire-format.md
- [ADR-0075 Split Per-Participant VFD Tracking into Separate Vendor-Path and Deployer-Path Sub-Machines](0075-split-vfd-state-machine.md)
- [ADR-0076 Security-Significant Call-Out Gates Default to `RequireCaseOwnerApproval`](0076-security-significant-gates-default-require-case-owner-approval.md)
- [ADR-0077 Scope Ledger Replication Mechanics to a Companion Spec; Single-Hub Fan-Out Is Normative](0077-ledger-replication-companion-spec.md)
- [ADR-0078 Retire `CVDRole.FINDER` — Reporter Is the Protocol-Salient Role](0078-retire-finder-role.md) — partially superseded by 0175-before-1-0-one-protocol-and-storage-version-so-a-former-field-name-is-an-unknown-key.md
- [ADR-0079 CaseLedger Causal Ordering: CaseActor Observation Order Is the Canonical Causal Order](0079-case-ledger-causal-ordering.md)
- [ADR-0080 Asking Permission Is a Protocol Message, Not a Suspended Behavior](0080-protocol-asks-not-suspended-behaviors.md)
- [ADR-0081 Peer Knowledge Lives in the Hosted Actor's Own Store, Not as a Hosted Actor](0081-peer-knowledge-in-hosted-actor-store.md)
- [ADR-0083 The Formal Message Set and the AS2 Wire Vocabulary Are Deliberately Different Shapes; the Mapping Is the Reconciling Artifact](0083-formal-message-set-and-as2-vocabulary-are-different-shapes.md)
- [ADR-0085 Owner-Close Is a Hard Write Boundary; RM.CLOSED Is Terminal and Rejoin Is Unsupported](0085-case-lifecycle-boundaries.md)
- [ADR-0086 Report Every Violation, Reject the Batch — and the Emit/Receive Dispositions Are Postel's Maxim](0086-report-every-violation-reject-the-batch.md)
- [ADR-0087 Case-Resolution Disposition for BT Nodes Is Chosen by Role, Not Re-Decided Per Call Site](0087-case-resolution-disposition-policy.md)
- [ADR-0088 Authority Is the CASE_MANAGER Role; "Case Actor" Names the Prototype Actor That Enacts It, Not the Authority](0088-consolidate-case-authority-determination.md) — partially superseded by 0153-one-role-check-per-message-picks-the-received-path.md
- [ADR-0089 One `ParticipantStatus` Writer, and Pre-Case RM State Belongs to `ReportCaseLink`](0089-one-participant-status-writer.md)
- [ADR-0090 A Blank Required Field Is Absence, and a Recognised Inline Object That Fails Validation Is Refused](0090-blank-is-absent-and-inline-faults-are-refused.md)
- [ADR-0091 Rename PEC `NO_EMBARGO` to `UNBOUND`; Drop `EM.NO_EMBARGO` Alias](0091-rename-pec-no-embargo-to-unbound.md) — partially superseded by 0122-per-embargo-participant-consent.md, 0212-how-embargo-status-and-participant-consent-are-recorded.md
- [ADR-0092 Lint Fragments as Source, and Evaluate Page-Scoped Style Rules on the Rendered Page](0092-lint-fragments-as-source-page-rules-on-rendered-page.md)
- [ADR-0093 `DECLINE` Is Legal from `SIGNATORY` — Consent Withdrawal Is a First-Class PEC Action](0093-signatory-declined-pec-transition.md) — partially superseded by 0122-per-embargo-participant-consent.md, 0212-how-embargo-status-and-participant-consent-are-recorded.md
- [ADR-0095 Received-Side `HandlerResult` Carries a Handler Disposition Across the Dispatcher Boundary](0095-received-side-handler-result.md)
- [ADR-0096 A Protocol Default Embargo Replaces the Pre-Case Phase](0096-protocol-default-embargo.md) *(revision 2)*
- [ADR-0097 The Capability Layer: Four Call-Out Shapes, Core-Declared Typed-Port Contracts, and Sentinel as a Call-In Pattern](0097-capability-layer-four-shapes-and-core-declared-contracts.md) — partially superseded by 0183-a-call-out-backend-answers-yes-no-or-error-and-the-seam-turns-the-answer-into-tree-behaviour.md; partially supersedes 0024-coordination-agent-taxonomy.md
- [ADR-0098 Demo scenarios self-register at import time; every scenario table and the CI matrix become derived artifacts](0098-demo-scenarios-self-register.md)
- [ADR-0100 There Is No Multi-Candidate Embargo Poll; Open Proposals Resolve in Earliest-Expiration Order](0100-no-multi-candidate-embargo-poll.md)
- [ADR-0101 Spec Item Format Is Field Presence, Not a Class Choice; a Bare Item Cannot Be a `BehavioralSpec`](0101-spec-item-format-is-field-presence.md)
- [ADR-0102 Organize reader-facing documentation by stakeholder type and invisible prerequisite level](0102-docs-stakeholder-types-and-invisible-prerequisite-levels.md) — partially superseded by 0136-organize-the-site-top-level-by-subject-and-reader-not-diataxis-type.md
- [ADR-0103 An Object's Time Is Carried, Never Minted by the Receiver](0103-object-time-is-carried-never-minted.md) — partially superseded by 0176-an-act-reads-the-clock-once-at-its-edge.md, 0198-an-object-slot-holds-a-whole-object-a-typed-reference-or-a-uri.md
- [ADR-0104 The Interactive Demo UI Is a React/ReactFlow Operator-Side Ledger Watcher, Fed by a Prototype-Only SSE Stream](0104-interactive-demo-ui-live-ledger-watcher.md)
- [ADR-0105 Two Cases for One Vulnerability Merge by Owner Consent: the Offered Case Freezes and Redirects](0105-case-merge-freeze-and-redirect-by-owner-consent.md)
- [ADR-0106 Version Each Machine-Facing Interface Independently of the Release Tag](0106-versioning-machine-facing-interfaces.md) *(provisional)* — partially supersedes 0069-vultron-namespace-uri.md
- [ADR-0107 A Case Ledger Entry Is a Postmark on the Received Envelope; References Resolve by Dereference](0107-case-ledger-entry-is-a-postmark-on-the-received-envelope.md) — supersedes 0061-per-dimension-partial-accept.md
- [ADR-0108 One Move, One Mover: Case State Flows Through the Case Manager and the Ledger, Whatever Message Carried It](0108-one-move-one-mover-case-state-flows-through-the-case-manager-and-the-ledger.md)
- [ADR-0109 A Container Emits Only as Actors It Hosts; a Participant Asks the CaseActor to Act](0109-a-container-emits-only-as-actors-it-hosts.md) — partially supersedes 0021-caseactor-inbox-routing-canonical-ledger.md, 0042-http-only-inter-actor-delivery.md, 0073-per-actor-storage-isolation.md
- [ADR-0110 The Trigger Driving Port Is One `trigger()` Method over a Verb Registry, Returning a Typed Result Bound to the Request](0110-trigger-dispatcher-port-over-verb-registry.md)
- [ADR-0112 Per-Recipient Ordered Outbox Delivery: One Drain per Actor, One In-Flight Row per Recipient](0112-per-recipient-ordered-outbox-delivery.md)
- [ADR-0113 Embargo Negotiation Relays Through the CASE_MANAGER; the Ledger Carries State but Never Asks](0113-embargo-revision-negotiation-relays-through-the-case-manager.md)
- [ADR-0115 Received Handlers Check the Sender's Entitlement, Declared Once per Use Case and Composed by the Receive-Tree Factory](0115-received-handlers-check-sender-entitlement.md)
- [ADR-0117 The Per-Case Genesis Hash Is Anchored to the Case Owner, Not the CaseActor](0117-genesis-hash-is-anchored-to-the-case-owner.md)
- [ADR-0118 An Expired Invite Is Not a Decline, and a Terminated Embargo Is Not the Start State](0118-pec-expired-and-unbound-exited-states.md) — partially superseded by 0122-per-embargo-participant-consent.md, 0212-how-embargo-status-and-participant-consent-are-recorded.md
- [ADR-0119 The Case Ledger Records Completed Acts](0119-case-ledger-records-completed-acts.md) *(revision 2)*
- [ADR-0120 ADR Lifecycle: Three Epochs and Tiered Edits](0120-adr-lifecycle-epochs-and-edit-tiers.md) *(revision 3)* *(provisional)*
- [ADR-0121 A Joined Participant Judges the Case by Answering a Full-Case Invite; Status Is Self-Declared and Asserted Only for Existing Participants](0121-joined-participant-judges-the-case-by-full-case-invite.md) — supersedes 0070-invited-actor-rm-triage-via-ledger-backfill.md, 0084-participant-assertion-authority.md
- [ADR-0123 An Embargo Invite May Name Its Terms by URI](0123-embargo-invite-may-name-its-terms-by-uri.md)
- [ADR-0124 The Case Is a Projection of Its Ledger: Every Change Is an Entry, and Replicas Copy](0124-case-is-a-projection-of-its-ledger.md) *(revision 4)* *(provisional)*
- [ADR-0125 A Case Splits by Its Owner Proposing a Child Case: the Child Links Its Parent and Inherits the Embargo Terms Only](0125-case-split-child-case-inherits-the-embargo-only.md)
- [ADR-0127 Decision Records Leave Routine Agent Context; Specs and Notes Carry the Current State](0127-decision-records-leave-routine-agent-context.md)
- [ADR-0128 Message Vocabulary Docs Are Projections of the Semantic Registry](0128-message-vocabulary-docs-are-projections-of-the-semantic-registry.md)
- [ADR-0129 A Sender Rule States Every Position on Both Sides, and Is the Source of "Sent By"](0129-a-sender-rule-states-every-position-on-both-sides-and-is-the-source-of-sent-by.md)
- [ADR-0131 Post-Close Traffic Is Dropped, and Only a Late Leave May Be Answered](0131-post-close-traffic-is-dropped-and-only-a-late-leave-may-be-answered.md)
- [ADR-0132 The Report Receiver Introduces the CASE_MANAGER to the Reporter](0132-the-report-receiver-introduces-the-case-manager-to-the-reporter.md) — partially supersedes 0041-caseactor-authoritative-case-initialization.md
- [ADR-0133 The Report Receiver States Its Case Roles on the Case Proposal](0133-the-report-receiver-states-its-case-roles-on-the-case-proposal.md) — partially superseded by 0169-case-roles-split-into-position-authority-and-standing.md
- [ADR-0134 Who Must Obey a Rule Decides Its Spec Kind](0134-who-must-obey-a-rule-decides-its-spec-kind.md) — partially supersedes 0038-four-tier-specification-taxonomy.md
- [ADR-0136 Organize the Site's Top Level by Subject and Reader, Not Diátaxis Type](0136-organize-the-site-top-level-by-subject-and-reader-not-diataxis-type.md) *(revision 2)* — partially supersedes 0102-docs-stakeholder-types-and-invisible-prerequisite-levels.md
- [ADR-0137 Case Records and Notes Are Attached by One Message, Never Created First](0137-case-records-are-attached-by-one-message-never-created-first.md) *(revision 2)* — partially superseded by 0204-the-case-ledger-and-status-histories-are-named-ordered-collections.md
- [ADR-0139 A Fresh Agent Reviews the Branch Before Its First Push](0139-a-fresh-agent-reviews-the-branch-before-its-first-push.md)
- [ADR-0140 A Ledger Entry's Semantic Type Is the Registry Label of Its AS2 Payload](0140-a-ledger-entrys-semantic-type-is-the-registry-label-of-its-as2-payload.md) *(revision 4)* — partially superseded by 0152-a-case-managers-act-shares-the-participants-semantic-type-and-an-observation-is-not-ledgered.md
- [ADR-0141 A Refused Assertion Is Answered With a Reject of the Refused Activity](0141-a-refused-assertion-is-answered-with-a-reject-of-the-refused-activity.md) *(revision 2)* — partially superseded by 0196-a-refusal-notice-is-a-refuse-a-subtype-of-reject.md
- [ADR-0142 A Diverged Replica Is Repaired by a Fresh Case Copy That Names Its Ledger Position](0142-a-diverged-replica-is-repaired-by-a-fresh-case-copy-that-names-its-ledger-position.md) *(revision 2)*
- [ADR-0144 Once a Report Belongs to a Case, Only Its Owner Closes It, by Leave](0144-once-a-report-belongs-to-a-case-only-its-owner-closes-it-by-leave.md)
- [ADR-0145 A Case Is Left Through the Leave-Case Trigger, Whose Actor Runs Its Pre-Close Step First](0145-a-case-is-left-through-the-leave-case-trigger-whose-actor-runs-its-pre-close-step-first.md)
- [ADR-0146 One Atomic Commit per CASE_MANAGER Act](0146-one-atomic-commit-per-case-manager-act.md) *(revision 5)*
- [ADR-0147 The Protocol Specification Renders Its Normative Text from the YAML Requirements](0147-the-protocol-specification-renders-its-normative-text-from-the-yaml-requirements.md)
- [ADR-0148 An Owner Proposes an Ownership-Transfer Offer and the CASE_MANAGER Makes It](0148-an-owner-proposes-an-ownership-transfer-offer-and-the-case-manager-makes-it.md) *(revision 2)* — partially superseded by 0199-an-actor-sends-the-decision-it-makes-and-offers-only-what-another-decides.md; partially supersedes 0053-ownership-transfer-routed-via-caseactor.md
- [ADR-0149 The Received Archive Is the Sealed Received Body, Read Through a Read-Only View Parsed on Load](0149-the-received-archive-is-the-sealed-received-body-read-through-a-read-only-view.md) — partially supersedes 0035-core-activity-representation-and-envelope-reconstitution.md
- [ADR-0150 A Reading-Path Thread Is Staged Data on Its Start Page, Rendered at Both Ends](0150-a-reading-path-thread-is-staged-data-on-its-start-page-rendered-at-both-ends.md) *(revision 2)*
- [ADR-0152 A Case Manager's Act Shares the Participants' Semantic Type, and an Observation Is Not Ledgered](0152-a-case-managers-act-shares-the-participants-semantic-type-and-an-observation-is-not-ledgered.md) — partially supersedes 0140-a-ledger-entrys-semantic-type-is-the-registry-label-of-its-as2-payload.md
- [ADR-0153 One Role Check per Message Picks the Received Path](0153-one-role-check-per-message-picks-the-received-path.md) *(revision 3)* — partially supersedes 0088-consolidate-case-authority-determination.md
- [ADR-0155 A Participant States Its Ledger Position, and the Case Manager Answers a Lag](0155-a-participant-states-its-ledger-position-and-the-case-manager-answers-a-lag.md) — partially superseded by 0204-the-case-ledger-and-status-histories-are-named-ordered-collections.md
- [ADR-0157 A Case's Creation Is One `Create`, Delivered and Ledgered](0157-a-cases-creation-is-one-create-delivered-and-ledgered.md)
- [ADR-0158 The Occasion Is the Specification's Message Unit, and Case Coordination Is Its Own Normative Section](0158-the-occasion-is-the-specifications-message-unit-and-case-coordination-is-its-own-section.md)
- [ADR-0159 An Actor Known Only by URI Travels as an Id-and-Type Reference, and No One Invents a Value They Do Not Know](0159-an-actor-known-only-by-uri-travels-as-an-id-and-type-reference.md) — partially superseded by 0198-an-object-slot-holds-a-whole-object-a-typed-reference-or-a-uri.md
- [ADR-0160 A Requirement That Uses a Term Another Requirement Defines Records `uses_definition`, and a Link No Type Fits Is Not Recorded](0160-a-requirement-that-uses-a-term-another-defines-records-uses-definition.md)
- [ADR-0161 Eventual Consistency Is the Protocol's Ordering Guarantee](0161-eventual-consistency-is-the-protocols-ordering-guarantee.md)
- [ADR-0163 The Case Manager Resends an Unanswered Invite When Its Addressee States a Ledger Position](0163-the-case-manager-resends-an-unanswered-invite-when-its-addressee-states-a-ledger-position.md) *(revision 2)*
- [ADR-0164 Actors Sign Content with Object-Level Proofs from Seeded Keys](0164-actors-sign-content-with-object-level-proofs-from-seeded-keys.md)
- [ADR-0165 A Participant's Act on a Case Names the Case and Never Carries It](0165-a-participants-act-on-a-case-names-the-case-and-never-carries-it.md)
- [ADR-0167 Times Keep Microseconds and Always Serialize Six Fractional Digits](0167-times-keep-microseconds-and-serialize-six-fractional-digits.md)
- [ADR-0168 A Replay from the Start Is Asked Once per Wait and Answered Once per Need](0168-a-replay-from-the-start-is-asked-once-per-wait-and-answered-once-per-need.md)
- [ADR-0169 Case Roles Split Three Ways — Position, Case Authority and Actor Standing — and Every Participant Claims a Position](0169-case-roles-split-into-position-authority-and-standing.md) — partially supersedes 0133-the-report-receiver-states-its-case-roles-on-the-case-proposal.md
- [ADR-0170 The Bootstrap Create Carries Its Case and Nested Objects Inline](0170-the-bootstrap-create-carries-its-case-and-nested-objects-inline.md) *(revision 2)*
- [ADR-0171 Publish the Site on a Weekday Schedule From Tags](0171-publish-the-site-on-a-weekday-schedule-from-tags.md)
- [ADR-0174 CVD Measures Read a Case Ledger Through a Read-Only Event History, Derived by State Comparison](0174-cvd-measures-read-a-case-ledger-through-a-read-only-event-history.md) *(revision 2)* *(provisional)*
- [ADR-0175 Before 1.0, Vultron Supports One Protocol and Storage Version, So a Former Field Name Is an Unknown Key](0175-before-1-0-one-protocol-and-storage-version-so-a-former-field-name-is-an-unknown-key.md) — partially supersedes 0078-retire-finder-role.md, 0099-one-object-model-as2-is-a-serialization.md, 0122-per-embargo-participant-consent.md
- [ADR-0176 An Act Reads the Clock Once, at Its Edge](0176-an-act-reads-the-clock-once-at-its-edge.md) *(revision 4)* *(provisional)* — partially supersedes 0103-object-time-is-carried-never-minted.md
- [ADR-0177 A Requirement a Statement Cites With No Relationship Is Listed in `see_also`, With a Reason](0177-a-cited-requirement-with-no-relationship-is-listed-in-see-also.md)
- [ADR-0181 Wire Artifacts Publish Under the Versioned Namespace, and Type Schemas Are Informative](0181-wire-artifacts-publish-under-the-versioned-namespace-and-type-schemas-are-informative.md)
- [ADR-0182 CVD Measures Take Chance From the Smallest Model That Holds Each Desideratum](0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md) *(revision 4)* *(provisional)* — partially superseded by 0234-every-desideratum-takes-chance-from-the-current-model-the-2021-twelve-included.md
- [ADR-0183 A Call-Out Backend Answers Yes, No or Error, and the Seam Turns the Answer Into Tree Behaviour](0183-a-call-out-backend-answers-yes-no-or-error-and-the-seam-turns-the-answer-into-tree-behaviour.md) — partially supersedes 0025-call-out-point-abstraction-layer.md, 0097-capability-layer-four-shapes-and-core-declared-contracts.md
- [ADR-0184 A CSAF Document Travels as a Report Attachment and Speaks for the Sender Only at the First Report](0184-a-csaf-document-travels-as-a-report-attachment-and-speaks-for-the-sender-only-at-the-first-report.md) *(revision 2)* *(provisional)*
- [ADR-0185 The One Id Minter Draws From an Id Source, Not a Patched uuid4](0185-the-one-id-minter-draws-from-an-id-source-not-a-patched-uuid4.md)
- [ADR-0186 One Participant-Suggestion Port, Narrowed by a Core Projection, Serves Both a Call-Out and a Call-In Caller](0186-one-participant-suggestion-port-narrowed-by-a-core-projection-serves-both-call-out-and-call-in.md) *(revision 2)*
- [ADR-0187 A Case's Vulnerabilities Are CSAF-Shaped Items That Participants Offer and the CASE_MANAGER Admits](0187-a-cases-vulnerabilities-are-csaf-shaped-items-that-participants-offer-and-the-case-manager-admits.md) *(revision 4)* *(provisional)*
- [ADR-0188 Each Released Protocol Specification Draft Is a Frozen Archive on Its Release, Served Beside the Current Draft](0188-each-released-protocol-specification-draft-is-a-frozen-archive-on-its-release.md)
- [ADR-0189 VINCE-Derived Data Stays Out of the Repository Unless It Is Synthetic or Cleared by Case Id](0189-vince-derived-data-stays-out-of-the-repository-unless-synthetic-or-cleared-by-case-id.md) *(revision 3)*
- [ADR-0190 Shadow Mode Is a Standalone, Read-Only Advisor That Translates a Case on Request](0190-shadow-mode-is-a-standalone-read-only-advisor-that-translates-a-case-on-request.md) *(revision 6)*
- [ADR-0191 An Outside System Reaches the Core Through a Read-Only Case Reader Port](0191-an-outside-system-reaches-the-core-through-a-read-only-case-reader-port.md) *(revision 2)*
- [ADR-0192 The Shadow Is a Streamlit Dashboard, Shipped as a Compose Service](0192-the-shadow-is-a-streamlit-dashboard-shipped-as-a-compose-service.md) *(revision 2)*
- [ADR-0193 A Redacted Marker Builds a Preview and Appears Nowhere Else](0193-a-redacted-marker-builds-a-preview-and-appears-nowhere-else.md) *(revision 2)* *(provisional)*
- [ADR-0194 Every Wire Field Has a Typed JSON-LD Term, With One Meaning per Name](0194-every-wire-field-has-a-typed-json-ld-term-with-one-meaning-per-name.md) *(provisional)*
- [ADR-0195 A Received Handler Builds and Runs Its Tree, and the Verdict Is Read From Node Declarations](0195-a-received-handler-builds-and-runs-its-tree-and-the-verdict-is-read-from-node-declarations.md) *(revision 5)* *(provisional)*
- [ADR-0196 A Refusal Notice Is a Refuse, a Subtype of Reject](0196-a-refusal-notice-is-a-refuse-a-subtype-of-reject.md) *(provisional)* — partially supersedes 0141-a-refused-assertion-is-answered-with-a-reject-of-the-refused-activity.md
- [ADR-0197 A Case Reading Reports Its Inferences and What Its Source Cannot Observe](0197-a-case-reading-reports-its-inferences-and-what-its-source-cannot-observe.md) *(revision 2)*
- [ADR-0198 An Object Slot Holds a Whole Object, a Typed Reference or a URI, and a Received Whole Object Carries Its Time](0198-an-object-slot-holds-a-whole-object-a-typed-reference-or-a-uri.md) *(revision 3)* *(provisional)* — partially supersedes 0103-object-time-is-carried-never-minted.md, 0159-an-actor-known-only-by-uri-travels-as-an-id-and-type-reference.md
- [ADR-0199 An Actor Sends the Decision It Makes, and Offers Only What Another Actor Decides](0199-an-actor-sends-the-decision-it-makes-and-offers-only-what-another-decides.md) *(revision 5)* *(provisional)* — partially supersedes 0116-removing-a-participant-withdraws-entitlement-not-membership.md, 0148-an-owner-proposes-an-ownership-transfer-offer-and-the-case-manager-makes-it.md, 0180-the-case-owner-adds-an-embargo-to-the-case-and-answers-a-proposal-by-pointing-at-it.md
- [ADR-0201 An EmbargoEvent Is a Vultron Extension Type and a Subtype of Event](0201-an-embargoevent-is-a-vultron-extension-type-and-a-subtype-of-event.md) *(provisional)*
- [ADR-0204 The Case Ledger and Status Histories Are Named Ordered Collections](0204-the-case-ledger-and-status-histories-are-named-ordered-collections.md) *(revision 2)* *(provisional)* — partially supersedes 0137-case-records-are-attached-by-one-message-never-created-first.md, 0155-a-participant-states-its-ledger-position-and-the-case-manager-answers-a-lag.md
- [ADR-0205 Invites Use AS2's Slots, and the Stub Is the Case's Preview](0205-invites-use-as2s-slots-and-the-stub-is-the-cases-preview.md) *(provisional)* — partially supersedes 0114-joining-a-case-stub-invite-inert-participant.md
- [ADR-0206 Each App Resolves Its Own Configuration](0206-each-app-resolves-its-own-configuration.md) *(provisional)*
- [ADR-0207 A Tree Has a Fixed Shape, and Every Act Runs One](0207-a-tree-has-a-fixed-shape-and-every-act-runs-one.md) *(revision 2)* *(provisional)*
- [ADR-0210 How the Case Manager Accepts a Reported P, X or A Value](0210-how-the-case-manager-accepts-a-reported-p-x-or-a-value.md) *(provisional)* — partially superseded by 0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md; supersedes 0046-received-status-authorization.md, 0166-adopting-p-x-or-a-and-ending-the-embargo-are-one-authorized-step.md
- [ADR-0211 One Set of Classes for the Domain Model, with AS2 as Its Wire Format](0211-one-set-of-classes-for-the-domain-model-with-as2-as-its-wire-format.md) *(provisional)* — supersedes 0099-one-object-model-as2-is-a-serialization.md; partially supersedes 0063-wire-rendering-port-for-core-objects.md, 0074-wire-activity-artifact-immutability.md
- [ADR-0212 How Embargo Status and Participant Consent Are Recorded](0212-how-embargo-status-and-participant-consent-are-recorded.md) *(revision 3)* *(provisional)* — supersedes 0122-per-embargo-participant-consent.md, 0130-em-is-computed-from-the-embargo-register-under-the-em-transition-table.md, 0180-the-case-owner-adds-an-embargo-to-the-case-and-answers-a-proposal-by-pointing-at-it.md, 0202-an-embargo-stores-its-own-status-and-the-register-is-the-cases-ordered-list-of-embargoes.md, 0203-an-embargos-end-is-an-update-of-the-embargo-announced-to-every-signatory.md; partially supersedes 0048-pec-no-embargo-is-absence-not-pre-consent.md, 0091-rename-pec-no-embargo-to-unbound.md, 0093-signatory-declined-pec-transition.md, 0116-removing-a-participant-withdraws-entitlement-not-membership.md, 0118-pec-expired-and-unbound-exited-states.md
- [ADR-0213 How a Participant Joins, Becomes Active and Is Removed](0213-how-a-participant-joins-becomes-active-and-is-removed.md) *(provisional)* — supersedes 0114-joining-a-case-stub-invite-inert-participant.md, 0116-removing-a-participant-withdraws-entitlement-not-membership.md, 0172-an-active-participant-is-not-closed.md
- [ADR-0214 How a Received Message Is Checked, Applied and Kept](0214-how-a-received-message-is-checked-applied-and-kept.md) *(revision 2)* *(provisional)* — supersedes 0111-intake-is-the-first-received-side-stage.md, 0135-compose-received-trees-never-chain-them.md, 0151-a-received-act-commits-its-own-entry-with-its-consequences.md, 0154-a-received-message-is-one-staged-record-archived-only-when-applied.md
- [ADR-0215 A Replica Changes State Only From the Case Manager's Entries, and Consent Is Part of a Participant's Status](0215-a-replica-changes-state-only-from-the-case-managers-entries-and-consent-is-part-of-a-participants-status.md) *(provisional)*
- [ADR-0217 A Case Preview Is Cut From the Case Field by Field, Inside an Envelope the Protocol Sets](0217-a-case-preview-is-cut-from-the-case-field-by-field-inside-an-envelope-the-protocol-sets.md) *(provisional)*
- [ADR-0218 Whether a Case Records Public Credit](0218-whether-a-case-records-public-credit.md) *(provisional)*
- [ADR-0219 A CSAF Projection Is a Case Preview Cut by Its Call Site's Profile, Then Rendered to CSAF](0219-a-csaf-projection-is-a-case-preview-cut-by-its-call-sites-profile-then-rendered-to-csaf.md) *(provisional)*
- [ADR-0220 Affected Products Live on the Vendor's Participant Record as Authored Status Claims, and Fix Readiness Stays Binary](0220-affected-products-live-on-the-vendors-participant-record-as-authored-status-claims-and-fix-readiness-stays-binary.md) *(provisional)*
- [ADR-0221 Local Checks Run on What a Change Touches, and CI Runs Everything](0221-local-checks-run-on-what-a-change-touches-and-ci-runs-everything.md) *(provisional)* — supersedes 0094-ruff-replaces-flake8-isort-black.md, 0209-which-checks-run-locally-which-run-only-in-ci-and-when-to-merge-the-base-branch.md
- [ADR-0222 An Embedded Act or Object Travels Exactly as Its Author Signed It, or by Its Id](0222-an-embedded-act-travels-exactly-as-its-author-sent-it-or-by-its-id.md) *(revision 3)* *(provisional)*
- [ADR-0223 A Behavior Tree Node Catches Only the Errors It Expects, and Every Other Error Escapes the Tree](0223-a-behavior-tree-node-catches-only-the-errors-it-expects-and-every-other-error-escapes-the-tree.md) *(provisional)*
- [ADR-0224 A Received Activity Is Routed and Handled as Its Sender Sent It](0224-a-received-activity-is-routed-and-handled-as-its-sender-sent-it.md) *(revision 3)* *(provisional)*
- [ADR-0226 How an Embargo Ends Is Judged by What Made It End, and a Public-State Claim States Its Basis](0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md) *(revision 7)* *(provisional)* — partially supersedes 0210-how-the-case-manager-accepts-a-reported-p-x-or-a-value.md
- [ADR-0227 A Desideratum "A Before B" Holds Unless B Comes First](0227-a-desideratum-a-before-b-holds-unless-b-comes-first.md) *(provisional)*
- [ADR-0228 Mitigations, Detections and Published Fixes Are Case Facts Read From Tagged Case References](0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md) *(revision 5)* *(provisional)*
- [ADR-0229 A Close Is Judged Against the Closer's Completion Events](0229-a-close-is-judged-against-the-closers-completion-events.md) *(revision 4)* *(provisional)*
- [ADR-0230 An Embargo Proposal and Its Answer Are Judged by Their Terms](0230-an-embargo-proposal-and-its-answer-are-judged-by-their-terms.md) *(revision 3)* *(provisional)*
- [ADR-0232 Every Message Is Point to Point](0232-every-message-is-point-to-point.md) *(provisional)*
- [ADR-0233 Each Model Compiles Its Validation Once, and a Field Typed as It Reuses That Code](0233-each-model-compiles-its-validation-once-and-a-field-typed-as-it-reuses-that-code.md) *(provisional)*
- [ADR-0235 Case Advice Judges Each Option Goal by Goal, by What It Meets, Breaks and Leaves in Play](0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md) *(revision 4)* *(provisional)* — partially superseded by 0240-an-authored-rule-asserts-a-goal-whose-premise-the-chance-model-leaves-out-and-is-not-checked-on-it.md; supersedes 0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md, 0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md
- [ADR-0236 A Public-State Basis States Whether It Was Made Public on Purpose, and a Publisher's Own Deliberate Publication Is Graded as Its Choice](0236-a-public-state-basis-states-whether-it-was-made-public-on-purpose-and-a-publishers-own-deliberate-publication-is-graded-as-its-choice.md) *(provisional)*
- [ADR-0238 The Ontology Is the Map Between Vultron's Protocol and Outside Systems, Generated From the Code Where the Code Defines It](0238-the-ontology-is-the-map-between-vultrons-protocol-and-outside-systems-generated-from-the-code-where-the-code-defines-it.md) *(provisional)*
- [ADR-0239 A Benchmark Profile Judges a Case by Its Recorded Events, Entry by Entry, and the EU CRA Profile Is Its First Instance](0239-a-benchmark-profile-judges-a-case-by-its-recorded-events-entry-by-entry-and-the-eu-cra-profile-is-its-first-instance.md) *(provisional)*
- [ADR-0240 An Authored Rule Asserts a Goal Whose Premise the Chance Model Leaves Out, and Is Not Checked on It](0240-an-authored-rule-asserts-a-goal-whose-premise-the-chance-model-leaves-out-and-is-not-checked-on-it.md) *(revision 2)* *(provisional)* — partially supersedes 0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md

## Proposed ADRs

- [ADR-0156 Every Case Activity States Its Sender's Ledger Position](0156-every-case-activity-states-its-senders-ledger-position.md) *(revision 3)*
- [ADR-0162 Protocol Statecharts Are Projections of the Core Transition Tables, and Occasions Name Their Transitions](0162-protocol-statecharts-are-projections-of-the-core-transition-tables-and-occasions-name-their-transitions.md)
- [ADR-0178 A Participant Numbers Its Case Activities, and the Case Manager Applies Each Sender's in That Order](0178-a-participant-numbers-its-case-activities-and-the-case-manager-applies-them-in-that-order.md)
- [ADR-0208 Core Owns the AS2 Base Vocabulary](0208-core-owns-the-as2-base-vocabulary.md) — partially supersedes 0099-one-object-model-as2-is-a-serialization.md
- [ADR-0225 Core Owns the Generated CSAF Models](0225-core-owns-the-generated-csaf-models.md)
- [ADR-0231 Agents Queue Only the Decisions They Filled In](0231-agents-queue-only-the-decisions-they-filled-in.md)
- [ADR-0234 Every Desideratum Takes Chance From the Current Model, the 2021 Twelve Included](0234-every-desideratum-takes-chance-from-the-current-model-the-2021-twelve-included.md) — partially supersedes 0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md
- [ADR-0237 A Test's Spec Marker Is the Only Link from a Requirement to Its Tests](0237-a-tests-spec-marker-is-the-only-link-from-a-requirement-to-its-tests.md)
- [ADR-0241 The Site Builds on Zensical, Using Only the Features Zensical Supports](0241-the-site-builds-on-zensical-using-only-the-features-zensical-supports.md)

## Rejected ADRs

- none

## Superseded / Archived ADRs

Retired ADRs (`status: deprecated` or `superseded`) are moved to
[`docs/adr/archived/`](archived/README.md) so they stay out of the default `docs/adr/` context sweep.
Each is listed here with a forward link to its replacement.

- [ADR-0015 Create VulnerabilityCase at Report Receipt (RM.RECEIVED)](archived/0015-create-case-at-report-receipt.md) — superseded by 0041-caseactor-authoritative-case-initialization.md
- [ADR-0017 Domain/Wire Object Separation: Shared-Base, Two-Branch Hierarchy](archived/0017-domain-wire-object-separation.md) — superseded by 0099-one-object-model-as2-is-a-serialization.md
- [ADR-0046 Two-Gate Authorization Model for Received-Side CaseStatus Canonicalization](archived/0046-received-status-authorization.md) — superseded by 0210-how-the-case-manager-accepts-a-reported-p-x-or-a-value.md; partially superseded by 0166-adopting-p-x-or-a-and-ending-the-embargo-are-one-authorized-step.md
- [ADR-0056 `embargo_adherence` Is a Computed Property Derived from PEC State](archived/0056-embargo-adherence-computed-field.md) — superseded by 0122-per-embargo-participant-consent.md
- [ADR-0061 Adjudicate Received `ParticipantStatus` Per Dimension, Not as a Unit](archived/0061-per-dimension-partial-accept.md) — superseded by 0107-case-ledger-entry-is-a-postmark-on-the-received-envelope.md
- [ADR-0062 Normalise Wire → Core at Ingress, and Enforce It Again at the Persistence Boundary](archived/0062-normalise-wire-to-core-at-both-ingress-and-persistence.md) — superseded by 0082-wire-core-boundary-pairing-registry.md
- [ADR-0070 Reuse `validate-report` for Invited Actors; Derive `VultronOfferRecord` from Ledger Backfill](archived/0070-invited-actor-rm-triage-via-ledger-backfill.md) — superseded by 0121-joined-participant-judges-the-case-by-full-case-invite.md
- [ADR-0082 Wire/Core Boundary: One Declarative Pairing Registry, One Translator, and Reject Unknown Keys](archived/0082-wire-core-boundary-pairing-registry.md) — superseded by 0099-one-object-model-as2-is-a-serialization.md; supersedes 0062-normalise-wire-to-core-at-both-ingress-and-persistence.md
- [ADR-0084 Participant Status Is Self-Declaratory, With Narrow Externally-Evidenced On-Behalf Exceptions](archived/0084-participant-assertion-authority.md) — superseded by 0121-joined-participant-judges-the-case-by-full-case-invite.md
- [ADR-0094 Replace flake8, isort and black with ruff, and declare lint exclusions instead of discovering them](archived/0094-ruff-replaces-flake8-isort-black.md) — superseded by 0221-local-checks-run-on-what-a-change-touches-and-ci-runs-everything.md
- [ADR-0099 One Object Model: AS2 Is a Serialization of the Core Model, Not a Parallel Hierarchy](archived/0099-one-object-model-as2-is-a-serialization.md) — superseded by 0211-one-set-of-classes-for-the-domain-model-with-as2-as-its-wire-format.md; partially superseded by 0175-before-1-0-one-protocol-and-storage-version-so-a-former-field-name-is-an-unknown-key.md, 0208-core-owns-the-as2-base-vocabulary.md; supersedes 0017-domain-wire-object-separation.md, 0082-wire-core-boundary-pairing-registry.md; partially supersedes 0063-wire-rendering-port-for-core-objects.md, 0074-wire-activity-artifact-immutability.md
- [ADR-0111 Intake Is the First Stage of a Received-Side Tree: Record What Arrived Before Judging It](archived/0111-intake-is-the-first-received-side-stage.md) — superseded by 0214-how-a-received-message-is-checked-applied-and-kept.md; partially superseded by 0135-compose-received-trees-never-chain-them.md, 0151-a-received-act-commits-its-own-entry-with-its-consequences.md, 0154-a-received-message-is-one-staged-record-archived-only-when-applied.md
- [ADR-0114 Joining a Case: The Invite Creates an Inert Participant, the Stub Is Its Own Type, and RM Closes from *Received*](archived/0114-joining-a-case-stub-invite-inert-participant.md) *(revision 2)* — superseded by 0213-how-a-participant-joins-becomes-active-and-is-removed.md; partially superseded by 0172-an-active-participant-is-not-closed.md, 0205-invites-use-as2s-slots-and-the-stub-is-the-cases-preview.md
- [ADR-0116 Removing a Participant Withdraws Entitlement, Not Membership](archived/0116-removing-a-participant-withdraws-entitlement-not-membership.md) *(revision 3)* — superseded by 0213-how-a-participant-joins-becomes-active-and-is-removed.md; partially superseded by 0172-an-active-participant-is-not-closed.md, 0199-an-actor-sends-the-decision-it-makes-and-offers-only-what-another-decides.md, 0203-an-embargos-end-is-an-update-of-the-embargo-announced-to-every-signatory.md, 0212-how-embargo-status-and-participant-consent-are-recorded.md
- [ADR-0122 Participant Embargo Consent Is Recorded per (Participant, Embargo), Against an Embargo Register on the Case](archived/0122-per-embargo-participant-consent.md) *(revision 7)* — superseded by 0212-how-embargo-status-and-participant-consent-are-recorded.md; partially superseded by 0175-before-1-0-one-protocol-and-storage-version-so-a-former-field-name-is-an-unknown-key.md, 0180-the-case-owner-adds-an-embargo-to-the-case-and-answers-a-proposal-by-pointing-at-it.md, 0202-an-embargo-stores-its-own-status-and-the-register-is-the-cases-ordered-list-of-embargoes.md, 0203-an-embargos-end-is-an-update-of-the-embargo-announced-to-every-signatory.md; supersedes 0056-embargo-adherence-computed-field.md; partially supersedes 0048-pec-no-embargo-is-absence-not-pre-consent.md, 0091-rename-pec-no-embargo-to-unbound.md, 0093-signatory-declined-pec-transition.md, 0118-pec-expired-and-unbound-exited-states.md
- [ADR-0126 CI Is the Full-Suite Authority After a Pull Request's First Push](archived/0126-ci-is-the-full-suite-authority-after-the-first-push.md) *(revision 2)* — superseded by 0209-which-checks-run-locally-which-run-only-in-ci-and-when-to-merge-the-base-branch.md; partially superseded by 0138-a-pushed-pull-request-is-merged-locally-only-on-conflict.md, 0143-a-fix-commits-local-gate-escalates-only-for-shared-test-infrastructure.md, 0179-a-local-check-runs-only-when-it-answers-before-a-required-ci-gate.md
- [ADR-0130 EM Is Computed From the Embargo Register Under the EM Transition Table](archived/0130-em-is-computed-from-the-embargo-register-under-the-em-transition-table.md) *(revision 2)* — superseded by 0212-how-embargo-status-and-participant-consent-are-recorded.md
- [ADR-0135 Compose Received Trees, Never Chain Them](archived/0135-compose-received-trees-never-chain-them.md) *(revision 3)* — superseded by 0214-how-a-received-message-is-checked-applied-and-kept.md; partially superseded by 0154-a-received-message-is-one-staged-record-archived-only-when-applied.md; partially supersedes 0111-intake-is-the-first-received-side-stage.md
- [ADR-0138 A Pushed Pull Request Is Merged Locally Only on Conflict](archived/0138-a-pushed-pull-request-is-merged-locally-only-on-conflict.md) — superseded by 0209-which-checks-run-locally-which-run-only-in-ci-and-when-to-merge-the-base-branch.md; partially superseded by 0173-a-push-is-gated-by-cis-non-suite-checks-and-a-scratch-merge-of-the-overlap.md, 0179-a-local-check-runs-only-when-it-answers-before-a-required-ci-gate.md; partially supersedes 0126-ci-is-the-full-suite-authority-after-the-first-push.md
- [ADR-0143 A Fix Commit's Local Gate Escalates Only for Shared Test Infrastructure](archived/0143-a-fix-commits-local-gate-escalates-only-for-shared-test-infrastructure.md) — superseded by 0209-which-checks-run-locally-which-run-only-in-ci-and-when-to-merge-the-base-branch.md; partially superseded by 0179-a-local-check-runs-only-when-it-answers-before-a-required-ci-gate.md; partially supersedes 0126-ci-is-the-full-suite-authority-after-the-first-push.md
- [ADR-0151 A Received Act Commits Its Own Entry with Its Consequences](archived/0151-a-received-act-commits-its-own-entry-with-its-consequences.md) *(revision 2)* — superseded by 0214-how-a-received-message-is-checked-applied-and-kept.md; partially superseded by 0154-a-received-message-is-one-staged-record-archived-only-when-applied.md; partially supersedes 0111-intake-is-the-first-received-side-stage.md
- [ADR-0154 A Received Message Is One Staged Record, Archived Only When Applied](archived/0154-a-received-message-is-one-staged-record-archived-only-when-applied.md) *(revision 2)* — superseded by 0214-how-a-received-message-is-checked-applied-and-kept.md; partially supersedes 0111-intake-is-the-first-received-side-stage.md, 0135-compose-received-trees-never-chain-them.md, 0151-a-received-act-commits-its-own-entry-with-its-consequences.md
- [ADR-0166 Adopting P, X or A and Ending the Embargo Are One Authorized Step](archived/0166-adopting-p-x-or-a-and-ending-the-embargo-are-one-authorized-step.md) — superseded by 0210-how-the-case-manager-accepts-a-reported-p-x-or-a-value.md; partially supersedes 0046-received-status-authorization.md
- [ADR-0172 An Active Participant Is Not Closed](archived/0172-an-active-participant-is-not-closed.md) — superseded by 0213-how-a-participant-joins-becomes-active-and-is-removed.md; partially supersedes 0114-joining-a-case-stub-invite-inert-participant.md, 0116-removing-a-participant-withdraws-entitlement-not-membership.md
- [ADR-0173 A Push Is Gated by CI's Non-Suite Checks and a Scratch Merge of the Overlap](archived/0173-a-push-is-gated-by-cis-non-suite-checks-and-a-scratch-merge-of-the-overlap.md) — superseded by 0209-which-checks-run-locally-which-run-only-in-ci-and-when-to-merge-the-base-branch.md; partially superseded by 0179-a-local-check-runs-only-when-it-answers-before-a-required-ci-gate.md; partially supersedes 0138-a-pushed-pull-request-is-merged-locally-only-on-conflict.md
- [ADR-0179 A Local Check Runs Only When It Answers Before a Required CI Gate](archived/0179-a-local-check-runs-only-when-it-answers-before-a-required-ci-gate.md) — superseded by 0209-which-checks-run-locally-which-run-only-in-ci-and-when-to-merge-the-base-branch.md; partially supersedes 0126-ci-is-the-full-suite-authority-after-the-first-push.md, 0138-a-pushed-pull-request-is-merged-locally-only-on-conflict.md, 0143-a-fix-commits-local-gate-escalates-only-for-shared-test-infrastructure.md, 0173-a-push-is-gated-by-cis-non-suite-checks-and-a-scratch-merge-of-the-overlap.md
- [ADR-0180 The Case Owner Adds an Embargo to the Case, and Each Owner Decision Points at the Proposal It Answers](archived/0180-the-case-owner-adds-an-embargo-to-the-case-and-answers-a-proposal-by-pointing-at-it.md) *(revision 2)* — superseded by 0212-how-embargo-status-and-participant-consent-are-recorded.md; partially superseded by 0199-an-actor-sends-the-decision-it-makes-and-offers-only-what-another-decides.md; partially supersedes 0122-per-embargo-participant-consent.md
- [ADR-0200 Move Advice Puts Moves in Bands by Outcome Shift, Not by One Case Score](archived/0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md) *(revision 3)* — superseded by 0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md
- [ADR-0202 An Embargo Stores Its Own Status, and the Register Is the Case's Ordered List of Embargoes](archived/0202-an-embargo-stores-its-own-status-and-the-register-is-the-cases-ordered-list-of-embargoes.md) — superseded by 0212-how-embargo-status-and-participant-consent-are-recorded.md; partially supersedes 0122-per-embargo-participant-consent.md
- [ADR-0203 An Embargo's End Is an Update of the Embargo, Announced to Every Signatory](archived/0203-an-embargos-end-is-an-update-of-the-embargo-announced-to-every-signatory.md) *(revision 2)* — superseded by 0212-how-embargo-status-and-participant-consent-are-recorded.md; partially supersedes 0116-removing-a-participant-withdraws-entitlement-not-membership.md, 0122-per-embargo-participant-consent.md
- [ADR-0209 Which Checks Run Locally, Which Run Only in CI, and When to Merge the Base Branch](archived/0209-which-checks-run-locally-which-run-only-in-ci-and-when-to-merge-the-base-branch.md) — superseded by 0221-local-checks-run-on-what-a-change-touches-and-ci-runs-everything.md; supersedes 0126-ci-is-the-full-suite-authority-after-the-first-push.md, 0138-a-pushed-pull-request-is-merged-locally-only-on-conflict.md, 0143-a-fix-commits-local-gate-escalates-only-for-shared-test-infrastructure.md, 0173-a-push-is-gated-by-cis-non-suite-checks-and-a-scratch-merge-of-the-overlap.md, 0179-a-local-check-runs-only-when-it-answers-before-a-required-ci-gate.md
- [ADR-0216 Action Rules Span CS, RM, EM and PEC, and Authored Rules Are Compared With Rules Generated From Move Advice](archived/0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md) *(revision 2)* — superseded by 0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md
