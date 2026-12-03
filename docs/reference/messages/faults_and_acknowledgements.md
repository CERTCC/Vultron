---
stakeholder_type: [platform-developer, project-contributor]
level: 400
page_type: reference
subject: protocol
description: >
  The fault trichotomy and the cumulative hash-chain acknowledgment.
---

# Faults and Acknowledgments

The formal Vultron protocol defines per-state-machine error and acknowledgment
shorthands (`RE`/`EE`/`CE`/`GE` for faults; `RK`/`EK`/`CK`/`GK` for
acknowledgments). In the AS2 wire vocabulary, both concerns are served by
mechanisms partitioned on **different axes** from the formal set. Neither is
unimplemented; both are shaped differently.

This page is the primary reference for `Create(ProcessingFault)` and the refusal notice.
It is the second home of two activities documented elsewhere: the ledger negative acknowledgment, [Reject case ledger entry](ledger_replication.md#reject-case-ledger-entry), and [Close report](rm.md#report-closed) as an ordinary `as:Reject` on the fault axis.
The normative mapping is the [Fault and Acknowledgment Mechanism Evolution](../vultron-spec/requirements/messages.md#protocol-msm-05) requirements group; the design rationale is in [ADR-0083](../../adr/0083-formal-message-set-and-as2-vocabulary-are-different-shapes.md) and [Activity Vocabulary Design](../../topics/activity_vocabulary_design.md).

## Occasions

{% include-markdown "./_occasions/lookup-faults_and_acknowledgements.md" %}

---

## Fault reporting

The formal set partitions faults by **which state machine** the unexpected
message belonged to (`RE`, `EE`, `CE`, `GE`). The AS2 vocabulary partitions
faults by **why the message failed** — an axis that is actionable to a receiver
in a way that state-machine origin is not.

| Failure mode | Wire activity | Formal counterpart |
|---|---|---|
| Received and **not understood** | `Create(ProcessingFault)` | `RE` / `EE` / `CE` / `GE` |
| Received, understood, **processing failed** | `Create(ProcessingFault)`, internal-error class | `RE` / `EE` / `CE` / `GE` |
| Received, understood, **declined** | `as:Reject` | `RE` / `EE` / `CE` / `GE` |
| Received, understood, **needs explanation** | `Add(Note → Case)` | `RE` / `EE` / `CE` / `GE` |

{% include-markdown "./_occasions/sections/create-processing-fault.md" heading-offset=1 %}

In the example, a Vendor cannot apply a ledger entry from the CASE_MANAGER whose participant status names an impossible state, and reports the fault to the CASE_MANAGER ([RSH-09-006](../vultron-spec/requirements/message-processing.md#rsh-09-006), [RSH-09-013](../vultron-spec/requirements/message-processing.md#rsh-09-013)).
A participant reports two other refused ledger entries the same way, each with a `LedgerEntryRefused` failure class.
An entry whose content does not reproduce its hash takes `LedgerEntryRefused/HashMismatch` ([SYNC-03-007](../vultron-spec/requirements/ledger-replication.md#sync-03-007)).
An entry that extends the participant's chain but does not apply to its case takes `LedgerEntryRefused/CaseDiverged`, because the participant's case has diverged from the CASE_MANAGER's ([SYNC-16-001](../vultron-spec/requirements/ledger-replication.md#sync-16-001)).
The participant sends either fault only to the actor it knows as the case's CASE_MANAGER, and neither side commits it to the case ledger ([SYNC-16-002](../vultron-spec/requirements/ledger-replication.md#sync-16-002)).
The CASE_MANAGER answers a case-diverged fault from an active participant with a fresh `Announce(VulnerabilityCase)` of its current case, at most once per cooldown for each participant ([SYNC-16-003](../vultron-spec/requirements/ledger-replication.md#sync-16-003), [SYNC-16-004](../vultron-spec/requirements/ledger-replication.md#sync-16-004)).
A hash-mismatch fault from an active participant changes nothing: the CASE_MANAGER sends nothing for it, not even a fresh case copy, and records nothing, because a replay or a fresh copy would resend the same content ([SYNC-03-008](../vultron-spec/requirements/ledger-replication.md#sync-03-008)).
The CASE_MANAGER refuses either fault from any other sender.

A fault also answers a message that the receiver understood but failed to process.
When the use case that processes a received activity fails on the receiver's own internal error, the receiver keeps nothing of the act and its inbox sends the sender one `Create(ProcessingFault)` ([ASK-07-010](../vultron-spec/requirements/case-management.md#ask-07-010), [ASK-07-011](../specs/project.md#ask-07-011)).
Its failure class is `https://certcc.github.io/Vultron/ns/errors/InternalProcessingError`, and it names the failed activity in `inReplyTo` and nothing else, with no cause and no diagnostics ([ASK-07-006](../vultron-spec/requirements/case-management.md#ask-07-006)).
The receiver sends it after the act is rolled back, so the rollback does not remove it.
The inbox retries an activity it holds and replays later, such as one deferred until its case arrived, a bounded number of times ([IE-06-004](../specs/project.md#ie-06-004)).
For such an activity, the fault goes out only when the inbox stops retrying: when it moves the activity to its dead-letter store, or when it drops the activity at once because processing raised a protocol violation.
The fault is a notice, not a recovery: the sender decides whether to send the activity again, and a later delivery runs the act again with the body the receiver kept from the first delivery ([IE-10-001](../specs/project.md#ie-10-001)).
Its id is derived from the failed activity and the failure class, so a second failure of the same activity builds no second fault.
The receiver may send the same fault again, with the same id and body, and the sender discards the repeat.
This internal-error fault answers only a use case that failed: a body the inbox could not parse into an activity that names its sender never reaches one, and a processing fault that fails is not answered with another, so two receivers never answer each other's faults.
The prototype inbox does not yet authenticate a sender, so it answers the actor the activity names; a fault to an unauthenticated sender is not allowed ([ASK-07-002](../vultron-spec/requirements/case-management.md#ask-07-002)).
An activity the receiver will try again later is answered only when it stops trying, so a later success never follows a fault.
A processing fault is never recorded in the case ledger, at its sender or at the CASE_MANAGER, because it changes nothing in the case ([ASK-07-008](../vultron-spec/requirements/case-management.md#ask-07-008)).
A received fault is never answered with a fault, whatever the reason it cannot be processed ([ASK-07-019](../vultron-spec/requirements/case-management.md#ask-07-019)).

The formal fault shorthands have no dedicated wire counterpart ([MSM-05-001](../vultron-spec/requirements/messages.md#msm-05-001)).

{% include-markdown "./_occasions/sections/refusal-notice.md" heading-offset=1 %}

In the example, the CASE_MANAGER refuses a Vendor's status assertion because a precondition did not hold.

The refusal notice is the one answer a precondition guard's refusal owes the asserting participant ([CLP-05-001](../vultron-spec/requirements/ledger-replication.md#clp-05-001)).
It is a `Refuse`, the Vultron subtype of `as:Reject`, and it is sent as `"type": ["Refuse", "Reject"]`, so a receiver that knows only ActivityStreams still reads a `Reject`.
Its `object` is the refused activity, inline, and `inReplyTo` names that activity's id.
It goes to the asserting participant alone, and its `summary` gives the refusing guard's reason.
Its id is derived from the CASE_MANAGER and the refused activity, so a refused activity is answered once.

The CASE_MANAGER sends it when a precondition guard refuses the assertion, or when it refuses the assertion for its `senderSequence`.
It also sends it when the sender guard refuses a participant of the case that has not left it ([CLP-05-010](../vultron-spec/requirements/ledger-replication.md#clp-05-010)).
A participant that is not the Case Owner, sending an act only the Owner may send, is one example.
That notice tells the participant why its act had no effect, so its pending request does not wait for a timeout.
It sends none when the sender guard refuses any other sender, because an answer would tell an actor outside the case that the case exists and who handles it ([CLP-05-006](../vultron-spec/requirements/ledger-replication.md#clp-05-006)).
It sends none when a door guard refuses the delivery before any precondition is judged, when the activity repeats one whose effect is already in place, or when the activity is a redelivery ([CLP-02-005](../vultron-spec/requirements/ledger-replication.md#clp-02-005)).
The one door refusal it may answer is a late `Leave(VulnerabilityCase)` at the post-close write boundary, when it is configured to reply ([CM-23-057](../specs/project.md#cm-23-057)).
The door guards, in order, are the addressee check, the seen-before door, which answers a resend from what the receiver recorded for it, the path stage, the post-close write boundary, which is how a fully closed case turns a delivery away, and the closed-sender door.
A receiver on a path the message type does not address is refused at the path stage, so the refusal is about who received the activity rather than about what it asserts, and the sender is owed no answer about its content.
It sends none for a delivery that an answer of its own replaces, such as the `Reject` of the Invite that answers an embargo `Invite` or `Accept` once the case is public, an exploit is public, or attacks are observed, because that answer already tells the sender ([CLP-10-070](../specs/project.md#clp-10-070)).
It sends none for a failure inside the CASE_MANAGER, which is not a refusal: the internal-error fault above answers that.
It sends none when it refuses its own activity, such as a `Leave(VulnerabilityCase)` it may not send, because a notice to itself would be refused on arrival ([CLP-02-005](../vultron-spec/requirements/ledger-replication.md#clp-02-005)).
A refusal is not a case event, so the notice is not ledgered ([CLP-04-007](../vultron-spec/requirements/ledger-replication.md#clp-04-007)).

A participant numbers each case message it sends the CASE_MANAGER, and the CASE_MANAGER judges each sender's messages in that order ([SYNC-21-008](../vultron-spec/requirements/ledger-replication.md#sync-21-008)).
It refuses a message whose number is below the next one it expects, a message that reuses the number of one it holds, and a message that carries no number or one that is not a positive integer ([SYNC-21-014](../vultron-spec/requirements/ledger-replication.md#sync-21-014), [SYNC-21-017](../vultron-spec/requirements/ledger-replication.md#sync-21-017)).
For each, it sends the refusal notice with the next number it expects from the sender as `expectedSenderSequence`, and its `summary` gives the reason ([SYNC-21-015](../vultron-spec/requirements/ledger-replication.md#sync-21-015)).
It refuses a message for its number only after the door guards and the sender guard admit it, so a refusal at a door gets no notice here either ([SYNC-21-023](../vultron-spec/requirements/ledger-replication.md#sync-21-023)).
A repeat of a message already refused for its number is refused again, with no second notice.

The participant closes the pending assertion it recorded for the refused activity ([CLP-06-006](../specs/project.md#clp-06-006)).
A notice that names an `expectedSenderSequence` also moves the participant's count up to that number ([SYNC-21-007](../vultron-spec/requirements/ledger-replication.md#sync-21-007)).
It writes no case state and does not send the assertion again.

A refusal and a decline have different types.
The CASE_MANAGER's `Refuse` of an `Invite` or an `Offer` the participant sent is a refusal notice, and the participant reads it as one.
A `Reject` of the same request is the decision of the actor that sent it, such as a participant's decline, and the participant reads it with the use case that reads the decline.

### `as:Reject` is overloaded

`as:Reject` carries both error semantics and legitimate protocol refusals
(`close_report`, `reject_invite_to_embargo_on_case`,
`reject_invite_actor_to_case`, `reject_case_proposal`,
`reject_case_ownership_transfer`). A receiver cannot infer "error" from the
verb alone. The `reject_case_ledger_entry` semantic is also an `as:Reject` but
it is the ledger NAK described below — not an ordinary refusal ([MSM-05-003](../vultron-spec/requirements/messages.md#msm-05-003)).
The refusal notice is the exception: its `Refuse` type marks it as a refusal before the receiver reads its object.

---

## Acknowledgment

The formal set defines per-message positive acknowledgments keyed by state
machine: `RK` (RM), `EK` (EM), `CK` (CS), `GK` (General). The AS2
vocabulary splits them into two mechanisms.

### RK — a real wire activity

`RK` (Report Acknowledgment) is realized as `Read(Offer(VulnerabilityReport))`
(`MessageSemantics.ACK_REPORT`). Report submission is not ledger-replicated, so
an explicit per-message acknowledgment is the correct mechanism here.

Status: **direct** mapping — see [MSM-01-008](../vultron-spec/requirements/messages.md#msm-01-008).

### EK / CK / GK — cumulative and implicit via hash-chain

`EK`, `CK`, and `GK` have no per-message wire equivalents. Ledger-replicated
state is acknowledged **cumulatively and implicitly** via hash-chain continuity:

- A participant receiving `Add(CaseLedgerEntry)` whose `prev_log_hash`
  matches its local ledger tail says **nothing** — the match *is* the
  acknowledgment.
- On a mismatch the participant emits `Reject(CaseLedgerEntry)` stating its
  ledger tail as its `ledgerPosition`, whereupon the CASE_MANAGER replays all
  entries after that position.

This is negative acknowledgment with gap-fill replay — structurally closer to
TCP cumulative ACK/SACK than to per-message positive acknowledgment. A matching
hash proves receipt of the *entire* log prefix, not only one message.

Status: **evolved** — see [MSM-05-002](../vultron-spec/requirements/messages.md#msm-05-002).

#### A committed act is acknowledged by its commit

The acknowledgment above runs from a replica to the CASE_MANAGER.
The sender of an act learns the other way that its act committed: from the `Add(CaseLedgerEntry)` that commits it, which names the act in `inReplyTo` ([MSM-05-009](../vultron-spec/requirements/messages.md#msm-05-009), [ADR-0204](../../adr/0204-the-case-ledger-and-status-histories-are-named-ordered-collections.md)).
The sender is an active participant, so it receives that `Add` like every other participant, and no separate acknowledgment message is sent.
A refused act gets the [refusal notice](#refusal-notice) instead.
The `Add` lists nothing in `result`: every act names the act that caused it, its immediate cause, in `inReplyTo` (RF-08-005).
If B and C are each caused by A, each names A; if C is caused by B, which A caused, C names B and B names A.
An act an actor makes of its own volition has no cause and carries no `inReplyTo` (RF-08-006).
Examples are the seating `Add(CaseParticipant)`, a status `Add`, a case-status snapshot, a consent row, the `Announce(VulnerabilityCase)` that seeds a joiner and the full-case Invite that follows the joiner's `Accept`.
The opening records of a case name its `Create(VulnerabilityCase)`, a consent row that a relayed Invite causes names that Invite, the CASE_MANAGER's own consent names the proposal it answers, and an expired invitation's consent row names the expired Invite.
A report's `Add` names the report's Offer instead (CP-01-007).

#### Liveness

Between `Add(CaseLedgerEntry)` deliveries, silence and unreachability are
observationally indistinguishable. A participant that has received all entries
and a participant that is unreachable look identical until a new entry arrives.
Implementations MAY rely solely on `Add` deliveries for liveness inference
without emitting a dedicated periodic heartbeat ([MSM-05-006](../vultron-spec/requirements/messages.md#msm-05-006)).

A participant can still state how far it has got.
`Read(<case>/ledger)` states the last entry it applied, or index -1 when it holds none, and the CASE_MANAGER replays any entries after it ([SYNC-17-004](../vultron-spec/requirements/ledger-replication.md#sync-17-004)).
It is a statement of position, not an acknowledgment of a received entry: a participant sends it on its own policy, such as after a restart, so a lost last entry before a quiet period is recovered without waiting for a new one.

#### NAK path bounding

The replay triggered by `Reject(CaseLedgerEntry)` or `Read(<case>/ledger)` is rate-limited per peer to prevent amplification; see [SYNC-15-003](../vultron-spec/requirements/ledger-replication.md#sync-15-003).
The outbox delivery budget ([ADR-0066](../../adr/0066-outbox-terminal-state.md)) provides a finite total-attempt bound independent of the replay rate limit.

---

## See also

- [Activity Vocabulary Design](../../topics/activity_vocabulary_design.md) — why
  faults are partitioned by failure mode and acknowledgment moved to the hash
  chain.
- [How to Report a Protocol Fault](../../howto/activitypub/activities/error.md) — how-to guide
  for fault activities.
- [How to Acknowledge a Report](../../howto/activitypub/activities/acknowledge.md) —
  how-to guide for `RK`.
- [Ledger Replication](ledger_replication.md) — the wire format for
  `Add(CaseLedgerEntry)`, `Reject(CaseLedgerEntry)` and
  `Read(<case>/ledger)`.
