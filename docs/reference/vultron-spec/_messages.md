## 4. Messages [N]

!!! question "What happened to the formal message type shorthand?"
    The formal message set, with its two-letter shorthands such as `RS`, `EP` and `CV`, was a design model of the protocol's messages.
    This version realizes that model as occasions, each conveyed by one wire activity.
    Formal types that share one wire activity merged, and context tells them apart: the receiver's embargo state separates `EV`, `EJ` and `EC` from `EP`, `ER` and `EA`, and a field value separates `CV`, `CF` and `CD`, and `CP`, `CX` and `CA`.
    `EA` and `EC` are the Case Owner's activation of a proposal, and `ER` and `EJ` its rejection, told apart by whether the case embargo is Proposed or Revise.
    `ER` is also the CASE_MANAGER's abandonment of a proposal, its own `Reject` of the `Invite`.
    A participant's `Accept` or `Reject` of an embargo `Invite` is its own consent, which the formal set does not model, so it carries no shorthand (MSM-02-010).
    The formal set remains the vocabulary of the transition tables of [§6 Report Management (RM) State Machine](tracking-models.md#6-report-management-rm-state-machine-n) through [§9 Participant Embargo Consent (PEC) State Machine](tracking-models.md#9-participant-embargo-consent-pec-state-machine-n) ([ADR-0083](../../adr/0083-formal-message-set-and-as2-vocabulary-are-different-shapes.md)).

This section defines what a participant sends in each situation of a case, and what a message it receives means.
Its unit is the [occasion](../glossary.md#messaging-and-protocol): a situation in a case that a sender conveys with a particular [Wire Activity](../glossary.md#messaging-and-protocol).
A normative statement about a message is a statement about an occasion.
A protocol shorthand, such as `RS` or `EP`, is a cross-reference tag that names the formal message an occasion realizes.

Wire activities are written in the notation of [Wire Activity Notation](annex-c-notation.md#wire-activity-notation), `Verb(Object)[field=Value]`, using the `type` values a sender puts on the wire.
[§5 Encoding and Transport](layers.md#5-encoding-and-transport-n) specifies how each one is encoded and delivered.

### 4.1 Rules Under Any Coordination Model

These rules hold for every message, however the case is coordinated.

**Every message reports something that already happened.**
A message does not instruct its recipient to make a transition.
It tells the recipient that the sender has made one, or that the sender has observed something ([§3.1 Coordination Model](introduction.md#31-coordination-model)).
A proposal, such as an embargo invitation, asks for a decision, and its answer reports the decision once it is made.

**A message that arrives before its case is held, not applied.**
A message from the CASE_MANAGER may reach a participant before the bootstrap message that establishes the case and its trust ([§10.3 Case Bootstrap and the Trust Root](interactions.md#103-case-bootstrap-and-the-trust-root)).
The participant holds such a message for a short, bounded interval, and drops it if the bootstrap message has not been validated by then.
Applying it early would create case state from a message whose context was never established.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CBT-03-001", "CBT-03-002", "CBT-03-003"))
```

Messages are addressed according to the routing rules of [§10 Case Coordination](interactions.md#10-case-coordination-n).

### 4.2 Knowledge Model and Actor Isolation

Each participant knows only what it has been told.
This subsection states what follows from that, including why a recipient can obtain every object a message names ([§5.2 Serialization](layers.md#52-serialization)).

**What a participant knows versus what is true.**
A participant's replica reflects the messages it has received.
Two participants in the same case may hold different views at the same moment, because a message is in transit or because a participant has not yet reported a change.
The protocol does not keep every participant in agreement at every instant.
Each participant converges on the case's canonical state as ledger entries reach it.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("VP-01-003"))
```

**No participant reads another's state.**
Actors exchange information only through protocol messages, even when they run in one process.
What a participant knows about another comes from the messages it has received, including the entries of the canonical ledger.
This is what makes a participant's knowledge independent of any other participant being reachable.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("AKM-01-002", "AKM-01-003", "PCR-01-003", "PCR-01-004", "PCR-01-005", "PCR-01-006", "PCR-01-007"))
```

**A recipient can obtain what a message names.**
A sender does not assume that a recipient holds an object it was never sent.
An object the recipient cannot be expected to hold is carried inline, or by a reference the recipient can dereference.
Either form satisfies the protocol.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("AKM-02-001", "AKM-02-002"))
```

!!! info "See also"
    - [Actor Knowledge Model](../../topics/actor-knowledge-model.md)
    - [ADR-0012: Per-Actor Data Layer Isolation](../../adr/0012-per-actor-datalayer-isolation.md)

### 4.3 Object Types

An activity's meaning depends on what it acts on, so the object types matter as much as the verbs.
Vultron extends the ActivityStreams 2.0 (AS2) vocabulary with the object types a vulnerability case needs, and they are not a flat set.
A case contains participants, reports, status records, embargoes and an ordered ledger, as the diagram below shows.
That containment is the model the rest of this specification assumes.

```mermaid
---
title: Vultron object containment
---
classDiagram
    VulnerabilityCase "1" *-- "1..*" CaseParticipant
    VulnerabilityCase "1" *-- "0..*" VulnerabilityReport
    VulnerabilityCase "1" *-- "1" CaseStatus
    VulnerabilityCase "1" *-- "0..*" CaseLedgerEntry
    VulnerabilityCase "1" *-- "0..*" EmbargoEvent
    VulnerabilityCase "1" *-- "0..*" Note
    CaseParticipant "1" *-- "0..*" ParticipantStatus
    CaseParticipant "1" o-- "0..*" CaseParticipantRole
    CaseParticipant "1" *-- "0..*" EmbargoConsent
    EmbargoConsent ..> EmbargoEvent : consents to
    CaseProposal ..> VulnerabilityCase : requests creation of
```

| Object | What it is |
|---|---|
| `VulnerabilityCase` | The case itself: the container for everything below |
| `CasePreview` | The case's preview: the case cut down for an invited actor, showing its summary, its Case Owner and, while an embargo is in force, the embargo terms and embargo state, and withholding the rest, sent as the `preview` of the case reference a stub Invite carries as its `object` |
| `VulnerabilityReport` | A report of the vulnerability, such as the one that started the case |
| `CaseParticipant` | An actor's membership in a case, carrying the roles it holds and the state it owns |
| `CaseParticipantRole` | A role offered to an actor in the context of a case. It is a distinct type so that offering a role is structurally different from offering ownership of the case |
| `EmbargoEvent` | An embargo's terms: its start and end times. It is a Vultron extension of the AS2 `Event` type, which is why embargo messages are invitations to an event rather than an embargo-specific verb |
| `EmbargoConsent` | One participant's consent to one embargo, held on that participant's record ([§9 Participant Embargo Consent (PEC) State Machine](tracking-models.md#9-participant-embargo-consent-pec-state-machine-n)) |
| `CaseLedgerEntry` | One entry in the canonical case ledger ([§2.3 Protocol Objects and Messages](introduction.md#23-protocol-objects-and-messages)) |
| `CaseProposal` | A request that some actor create and manage a case. The requesting actor does not intend to manage the case itself, and the actor that accepts becomes the case's creator |
| `CaseStatus` / `ParticipantStatus` | Status records: a `ParticipantStatus` is one participant's claim, and a `CaseStatus` is the case's canonical status, which only the CASE_MANAGER writes ([§10.5 Claims and Canonical Status](interactions.md#105-claims-and-canonical-status)) |
| `ProcessingFault` | A receiver's report that it could not process a message ([§4.11 Faults and Acknowledgments](layers.md#411-faults-and-acknowledgments)) |
| `Note` | The AS2 `Note` type, used unchanged for narrative posted to the case |

**An embargo is sent as `type: ["EmbargoEvent", "Event"]`.**
A sender gives an embargo the `type` value `["EmbargoEvent", "Event"]`: the Vultron type first, then the plain AS2 `Event` it extends.
The occasion tables name it by its Vultron type, `EmbargoEvent` ([Wire Activity Notation](annex-c-notation.md#wire-activity-notation)).

### 4.4 Message Tables

Each message subsection below includes its group of the occasion table, generated from the reference implementation's registry of wire activities ([Message Types](../messages/index.md)).
Each row is one occasion, and its columns say:

| Column | Says |
|---|---|
| When… | The sender's situation |
| Send | The wire activity that conveys it |
| Send to | The addressee: the CASE_MANAGER, a participant, or, before a case exists, an actor outside any case |
| Sent by | The standing a receiver requires of the sender |
| Distinguished by | What tells this occasion apart from another occasion that shares its wire activity and addressee |
| Details | The occasion's section in the message reference, named by its protocol shorthand where it has one |

"The CASE_MANAGER" in a table is the participant that holds the CASE_MANAGER role for the case, whichever actor that is ([§10 Case Coordination](interactions.md#10-case-coordination-n)).
A row whose "Sent by" reads "internal to the CASE_MANAGER" is an act the CASE_MANAGER performs on its own case.
No receiver handles such an activity, though the CASE_MANAGER may commit it to the case ledger.

### 4.5 Report Management Messages

These messages concern one participant's handling of a report.
Each reports a change to the **sender's** report management state ([§6 Report Management (RM) State Machine](tracking-models.md#6-report-management-rm-state-machine-n)).

{% include-markdown "../messages/_occasions/lookup-rm.md" %}

Only Report Submission (`RS`) drives a state change in its **receiver**: receiving a report moves the receiver to Received.
The other messages tell the receiver something about the sender and leave the receiver's own state alone.
A participant that joined the case by invitation never saw the report offer, so it reports Report Valid (`RV`), Report Invalid (`RI`) or Report Closed (`RC`) by answering the full-case `Invite` ([§4.7 Case and Participant Messages](layers.md#47-case-and-participant-messages)).

!!! note "`RK` acknowledges the submission, not the reading"
    Report Acknowledgment (`RK`) reports that the submission arrived.
    It does not report that the recipient has read the report, assessed it, or agreed to work on it: those are `RV`, `RI`, Report/Case Accepted (`RA`) and Report/Case Deferred (`RD`).

    The protocol defines no message meaning "I have read the report".
    `RK` carries no report management state, so it tells the reporter nothing about whether the recipient has examined the content.

    ```python exec="true" idprefix=""
    from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("RMB-08-003", "RMB-08-005", "RMB-08-006", "RMB-08-007", "VP-03-009"))
    ```

### 4.6 Case Proposal Messages

A report receiver that does not intend to manage a case itself asks a Case Actor Service to open one.
This exchange happens before the case exists, so its messages go to an actor outside any case.

{% include-markdown "../messages/_occasions/lookup-case_proposal.md" %}

### 4.7 Case and Participant Messages

These messages create a case and manage who is in it.
Most have no protocol shorthand, because they concern the case as an object rather than any state machine's state.
The exception is the answer to the full-case `Invite`, which realizes `RV`, `RI` or `RC`, as described below.
How a participant joins, changes role and leaves is specified at [§12 Participant Lifecycle Within a Case](interactions.md#12-participant-lifecycle-within-a-case-n).

{% include-markdown "../messages/_occasions/lookup-case_management.md" %}

**The two ways an actor joins a case are different messages.**
Conflating them loses a round trip in which the Case Owner decides:

- `Invite(VulnerabilityCase preview)[target=Actor]` is the CASE_MANAGER inviting an actor to join on the Case Owner's behalf.
  It is answered with `Accept` or `Reject`.
- `Offer(Actor)[target=VulnerabilityCase]` is a participant *recommending* an actor ([§4.10 General Messages](layers.md#410-general-messages)).
  It goes to the CASE_MANAGER, which passes it to the Case Owner as an `Offer(CaseParticipant)`.
  The Case Owner decides on it, and its approval may cause an `Invite` to be sent.
  It is not an invitation to the recommended actor.

Both paths end in an `Accept` of the stub `Invite` ([§12.2 Invitation and Acceptance](interactions.md#122-invitation-and-acceptance-n)).
That `Accept` joins the case; it is not `RV`.
The joined participant judges the case by answering the full-case `Invite`, `Invite(whole VulnerabilityCase)[target=Actor]`, and that answer is `RV`, `RI` or `RC`.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CM-16-001", "CM-16-004", "CM-11-011", "CM-11-034", "CM-11-020", "CM-11-051"))
```

**A participant offers the case new content as the act it proposes.**
A participant that knows of a vulnerability or a reference the case does not hold does not add it.
A participant that knows of a change to an item the case holds does not make it either.
It sends the CASE_MANAGER an `Offer` of the act:

- `Offer(Add(VulnerabilityItem)[target=VulnerabilityCase])` proposes a new vulnerability item, carried in full.
- `Offer(Add(CaseReference)[target=VulnerabilityCase])` proposes a new case reference, carried with its id, its `url` Link, whether its resource is `public` and whether it discloses the vul (`disclosesVul`).
- `Offer(Update(VulnerabilityItem))[target=VulnerabilityCase]` proposes a change to an item the case holds, such as a newly assigned CVE ID: the `Update` carries the item's id and only the fields it changes.

The CASE_MANAGER records the offer and decides it once, answering either way.
For a case reference, that decision is the `AdmitCaseContentOffer` Evaluator call-out, which verifies the offering participant's `public` and `disclosesVul` claims along with the rest of the reference.
The prototype stubs the call-out, holding each offer for the CASE_MANAGER by default, but it remains a decision point.
An `Accept` admits the offer, and the CASE_MANAGER then records the change as its own ledger entry, so each participant learns of it from the ledger.
For a new item or reference that entry is its own `Add` of the record; for an update it is its own `Update` carrying the revised item in full.
An admitted update replaces each single-valued field it supplies and appends each list entry the item lacks, so it never removes an identifier, a note or a reference.
A `Reject` declines the offer, with its reason in `summary`, and leaves the case unchanged.
An offer of an item or reference the case already lists is declined at once with a `Reject`, unless its sender offered that record before: that offer is a repeat, and gets no answer.
An update of an item the case does not hold, or one that changes nothing the item holds, is declined at once with a `Reject`.
An offer from a sender that is not an active participant is refused: the CASE_MANAGER records nothing and sends no answer.
A CASE_MANAGER may admit offers automatically; by default it holds each one for its own decision.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CM-34-001", "CM-34-002", "CM-34-003", "CM-34-004", "CM-34-005", "CM-34-006", "CM-34-007", "CM-34-008", "CM-34-009", "CM-34-010", "CM-34-011"))
```

**A participant offers a vendor's products the same way.**
A product is a CSAF full product name, held on the participant record of its vendor.
A participant proposes one, or a change to one, with an `Offer` of the act:

- `Offer(Add(Product)[target=CaseParticipant])[target=VulnerabilityCase]` proposes a new product, carried in full, for the vendor's participant record the `Add` targets.
- `Offer(Update(Product))[target=VulnerabilityCase]` proposes a change to a product a vendor's record holds: the `Update` carries the product's id, its name and only the other fields it changes.

The CASE_MANAGER answers, admits, declines and refuses each as it does a vulnerability item offer.
An admitted offer's change is the CASE_MANAGER's own `Add(Product)` or `Update(Product)` entry, after the offer's.
An admitted update replaces each single-valued field it supplies and keeps each held entry of an identification helper list.
An offer for a record that is not a vendor's, an update of a product the case does not hold, a combined product that names a product the case does not hold, and one that names itself through another held combination are each declined at once with a `Reject`.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CM-36-001", "CM-36-005", "CM-36-006", "CM-36-007"))
```

**A participant states the status of a vendor's product as its own statement.**
A product status is one author's status of a product a vendor's record holds, for one of the case's vulnerability items.
Its content is CSAF's record format: the CSAF product status lists the product is in, CSAF remediations and CSAF flags.
The author sends `Add(ProductStatus)[target=CaseParticipant]` to the CASE_MANAGER, which admits it whole or refuses it whole, as it does a participant status.
The CASE_MANAGER checks who may state it and where it may sit, never whether it is true.
Every author's statuses stay side by side on the vendor's record, and an author's later status supersedes only its own.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CM-37-001", "CM-37-002", "CM-37-003", "CM-37-004", "CM-37-005", "CM-37-006", "CM-37-007"))
```

### 4.8 Embargo Management Messages

These messages negotiate the case's embargo ([§7 Embargo Management (EM) State Machine](tracking-models.md#7-embargo-management-em-state-machine-n)).
A participant proposes or answers terms by writing to the CASE_MANAGER, which asks each other participant about a proposal, and the Case Owner decides whether a proposal takes effect.

{% include-markdown "../messages/_occasions/lookup-em.md" %}

!!! warning "A revision proposal and an initial proposal are the same activity"
    Embargo Revision Proposal (`EV`), Embargo Revision Rejection (`EJ`) and Embargo Revision Acceptance (`EC`) share their wire activities with Embargo Proposal (`EP`), Embargo Proposal Rejection (`ER`) and Embargo Proposal Acceptance (`EA`).
    The activity does not encode the difference.
    `EA` and `EC` are both the Case Owner's `Update(EmbargoEvent{status: ACTIVE})`, which puts the embargo in force, and `ER` and `EJ` are both its `Update(EmbargoEvent{status: REJECTED})`.
    Each of the four names the `Invite(EmbargoEvent)` that proposed the embargo in `inReplyTo`.
    `ER` is also the CASE_MANAGER's `Reject(Invite(EmbargoEvent))` that abandons a proposal.
    A participant's `Accept` or `Reject` of the `Invite` it was sent is its own consent, carries no shorthand, and moves no embargo state (MSM-02-010).

    A receiver tells which it has received from its own embargo state, as the "Distinguished by" column states.
    If the case embargo is Active or Revise, an arriving proposal is a revision.
    If it is None or Proposed, the same message is an initial proposal.

    The outcome of a rejection differs between the two: rejecting an initial proposal leaves the case with no embargo, while rejecting a revision leaves the agreed terms in force ([§7.2 Transitions and Guards](tracking-models.md#72-transitions-and-guards)).
    An implementation that treats the activity as self-describing will mishandle every revision.
    Because a mishandled revision rejection returns the case to None, it silently drops embargoes that every participant still believes are in force.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EMB-01-001", "EMB-03-001"))
```

**Choosing between `EV` and `ET`.**
Embargo Termination (`ET`) takes effect immediately.
A sender that wants the embargo to end at some future point proposes that end date with `EV` instead.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("VP-11-008"))
```

**Tacit acceptance of a default embargo.**
Submitting a report without proposing terms accepts the receiver's default embargo policy ([§7.2 Transitions and Guards](tracking-models.md#72-transitions-and-guards)).
Where the receiver has published no default, the same section specifies a short protocol default, so an embargo-eligible case never begins without an embargo.

### 4.9 Case State Messages

These messages report facts about the vulnerability ([§8 Case State (CS) Dimensions](tracking-models.md#8-case-state-cs-dimensions-n)).
A participant reports them as a claim in a `ParticipantStatus`, and the CASE_MANAGER records the facts it adopts about the world in a `CaseStatus`.

{% include-markdown "../messages/_occasions/lookup-cs.md" %}

!!! warning "Several case state occasions share one activity"
    Every claim a participant makes, whichever fact it reports, is `Add(ParticipantStatus, target=<participant>/statuses)`.
    Every fact the CASE_MANAGER records about the world is `Add(CaseStatus, target=<case>/statuses)`.
    The fact travels in the status record's fields, as the "Distinguished by" column states, so an implementation that dispatches on the activity alone cannot tell Fix Readiness (`CF`) from Attacks Observed (`CA`).

    The two activities differ by the sender's authority, not by the fact.
    Only the CASE_MANAGER sends `Add(CaseStatus)` ([§10.5 Claims and Canonical Status](interactions.md#105-claims-and-canonical-status)).

    ```python exec="true" idprefix=""
    from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("RSH-04-001", "RSH-04-007", "RSH-04-005", "RSH-04-012"))
    ```

The Vendor aware, Fix ready, fix Deployed (VFD) occasions report the sender's own progress, so receiving one updates the receiver's model of the sender rather than the receiver's own state ([§8.4 Receiving CS Messages: Own State vs. Model of Others](tracking-models.md#84-receiving-cs-messages-own-state-vs-model-of-others)).
The Public aware, eXploit public, Attacks observed (PXA) occasions in a `ParticipantStatus` report a claim about the world.
That claim becomes canonical case state only if the CASE_MANAGER adopts it ([§11.3 Status Adoption: One Authorization Gate](interactions.md#113-status-adoption-one-authorization-gate)).

### 4.10 General Messages

These messages carry narrative and actor suggestions.
Together they realize the formal General Inquiry (`GI`), which spans two exchanges:

- the note lifecycle, `Add(Note)[target=VulnerabilityCase]` and `Remove(Note)[origin=VulnerabilityCase]`;
- the actor-suggestion exchange, in which a participant suggests an actor, the CASE_MANAGER presents the suggestion to the Case Owner, and the CASE_MANAGER tells the recommender the Case Owner's decision.

{% include-markdown "../messages/_occasions/lookup-general.md" %}

A received `Create(Note)` is not a protocol message, and its receiver does not change the case because of it.
General Acknowledgment (`GK`) and General Error (`GE`) have no wire activity of their own; the mechanisms of [§4.11 Faults and Acknowledgments](layers.md#411-faults-and-acknowledgments) serve their purposes.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("VAM-01-011", "VAM-01-019", "VAM-01-020"))
```

### 4.11 Faults and Acknowledgments

The formal message set defines an acknowledgment and an error message for each of its four groups: `RK`, `EK`, `CK` and `GK`, and `RE`, `EE`, `CE` and `GE`.
Their status here is **not uniform**: the groups are not symmetric.

Of the eight, only `RK` has a wire activity, `Read(Offer(VulnerabilityReport))` ([§4.5 Report Management Messages](layers.md#45-report-management-messages)).
The other seven have none.
None of the seven arrives as a message of its own, so a participant that waits for one waits forever.

The absences have two different reasons.

**`EK`, `CK` and `GK` are redundant.**
Changes to a case are replicated through the case ledger, and a participant shows that it received them by holding an unbroken hash chain ([§4.12 Ledger Replication Messages](layers.md#412-ledger-replication-messages)).
A per-message acknowledgment would restate what the chain already shows.
`RK` survives because report submission happens before the case exists, so there is no ledger to carry it.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EP-09-009"))
```

**`RE`, `EE`, `CE` and `GE` are deliberately unmodeled, not merely unimplemented.**
The protocol does not type an error message by the state machine that produced it, because that grouping tells a receiver nothing it can act on.
Knowing *which* machine was confused does not indicate what to do about it.
Errors are grouped by **failure mode** instead, which is actionable:

| Failure mode | When it applies | Wire activity | What the sender can do |
|---|---|---|---|
| Not understood | The message could not be parsed, or its meaning is unrecognized | `Create(ProcessingFault)` | Re-send, or send a simpler equivalent |
| Understood but declined | The message was well-formed and meaningful, but the receiver will not act on it given the case's state | `Reject` of the message being declined | Reconsider; the state, not the message, is the obstacle |
| Needs explanation | The condition cannot be expressed as a structured message and requires prose | `Add(Note)[target=VulnerabilityCase]` | Read the explanation; there is no automatic recovery |

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("MSM-05-001"))
```

{% include-markdown "../messages/_occasions/lookup-faults_and_acknowledgements.md" %}

An actor that cannot process an inbound activity from an authenticated sender notifies that sender with `Create(ProcessingFault)`.
It sends no fault to a sender that is not authenticated.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("ASK-07-001", "ASK-07-002"))
```

!!! warning "`Reject` does not mean error"
    The `Reject` verb alone does not signal an error.
    `Reject` also carries legitimate protocol answers, including closing a report and declining an embargo invitation, a case invitation, a case proposal or a case ownership transfer.

    ```python exec="true" idprefix=""
    from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("MSM-05-003"))
    ```

{% include-markdown "./_oq-negative-ack.md" %}

### 4.12 Ledger Replication Messages

These messages keep every active participant's replica of the case ledger in step with the CASE_MANAGER's ([§10.4 Ledger Replication and Case Delivery](interactions.md#104-ledger-replication-and-case-delivery)).

{% include-markdown "../messages/_occasions/lookup-ledger_replication.md" %}

Acknowledgment of the ledger is cumulative and implicit.
A participant whose local tail matches a received entry's previous-entry hash sends nothing, because the match is the acknowledgment.
On a mismatch it sends `Reject(CaseLedgerEntry)`, and the CASE_MANAGER replays every entry after the last one the participant accepted.
A participant that wants to check its replica is current, after a restart for example, states its position with `Read(<case>/ledger)`, a `Read` of the case's ledger stating the last entry it applied, and the CASE_MANAGER answers a lag the same way.
Whenever a participant states a position, the CASE_MANAGER also resends each Invite that participant still owes an answer to, as first sent, so an Invite lost before the participant could answer it reaches it again.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("MSM-05-002", "MSM-05-007", "MSM-05-008", "SYNC-17-001", "SYNC-17-004", "SYNC-17-010", "SYNC-20-001"))
```

### 4.13 Formal Message Set

The table below lists all 28 messages of the formal message set, each with the wire activities whose occasions carry it.
It is generated from the same registry as the occasion tables above.
A shorthand with no wire activity links to the section of the message reference that says why ([§4.11 Faults and Acknowledgments](layers.md#411-faults-and-acknowledgments)).

{% include-markdown "../messages/_occasions/shorthands.md" %}

---
