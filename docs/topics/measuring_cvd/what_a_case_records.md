---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  The events that a Vultron case records, which events belong to the case or to one participant, the two times on each entry, and the data gaps.
---

# What a Case Records

{% include-markdown "../../includes/not_normative.md" %}

This page describes the record that a Vultron case keeps.
Every measure in the Measuring CVD section uses this record as its data.
The page tells which events the case records, and whether each event belongs to the case or to one participant.
The page also tells which times the case puts on each event, where the record has gaps, and which participants can see which events.

The page is for people who measure Coordinated Vulnerability Disclosure (CVD) from cases.
These people need to know the limits of the data before they calculate.

Vultron models Multi-Party CVD (MPCVD) as the general case.
A two-party case has one reporter and one vendor.
A two-party case is a special case of the same record, not a different record.
The [last section](#in-a-two-party-case) tells what changes in a two-party case.

---

## Per-case and per-participant state

The state of a case is the set of facts that the case tracks, for example whether the vul is public.
An event is a change in one of these facts, for example the change from "not public" to "public".
The table below gives the events that the Measuring CVD pages use, with the symbol for each event.

{% include-markdown "./_case_events.md" %}

Each participant in a case has one or more [roles](../../reference/glossary.md#cvd-roles-and-participants), such as reporter, vendor, deployer, or coordinator.

A case holds two kinds of state:

- **Participant-agnostic state** belongs to the case. The case has one copy, and that copy is the same for every participant.
- **Participant-specific state** belongs to one participant. Each participant has its own copy, and one participant's copy does not change when another participant's copy changes.

The [Glossary](../../reference/glossary.md#state-machines-and-status) defines both terms.
The table below shows which kind each part of the case state is.

| State | Belongs to | Held by |
|---|---|---|
| Public awareness, public exploit, attacks observed (PXA) | The case | Every case, once (SDO-03-001) |
| Embargo Management (EM) | The case | Every case, once, derived from its embargo register (ADR-0212) |
| Report Management (RM) | Each participant | Every participant (SDO-03-002) |
| Vendor fix path: vendor awareness and fix readiness (VF) | Each vendor | Every participant with the Vendor role (SDO-03-002) |
| Fix deployment (D) | Each deployer | Every participant with the Deployer role (SDO-03-002) |
| Participant Embargo Consent (PEC) | Each participant, per embargo | One row for every entry in the embargo register (CM-18-001) |

!!! note "Embargo register and consent rows"

    The embargo register is the list of every embargo that anyone proposed for the case.
    Each embargo in the register stores its own status, such as proposed, active, or ended (ADR-0212).
    The case derives its EM state from the statuses in the register.

    A consent row records the answer of one participant to one embargo in the register.
    The answer is one of `UNINVITED`, `INVITED`, `AGREED`, `DECLINED`, or `TIMED_OUT` (CM-18-001).
    A participant with an `AGREED` row for the active embargo is a signatory of that embargo.

A participant that is both a vendor and a deployer holds a fix path and a deployment state.
A reporter, a coordinator, or an observer holds only an RM state and consent rows.

The kind of state controls how many times an event can occur in one case.
Public awareness ($\evP$) is participant-agnostic, so $\evP$ occurs at most once in a case.
Fix readiness ($\evF$) is participant-specific, so $\evF$ can occur once for each vendor.
A case with ten vendors can have ten $\evF$ events.

The [2021 model](origins/index.md) gives each case six events, and each event occurs once.
That assumption is correct for the participant-agnostic events $\evP$, a public exploit ($\evX$), and observed attacks ($\evA$).
That assumption is not correct for the participant-specific events vendor awareness ($\evV$), $\evF$, and fix deployment ($\evD$).
These events can occur more than once in a case with more than one vendor or deployer.

The case does not link a deployer to a vendor.
A deployer that is not also a vendor can record a deployment after any vendor in the case has a fix ready (CSB-15-004).
The case does not record which vendor made the fix that the deployer deployed.

---

## Events a case records

The [CASE_MANAGER](../case_lifecycle/case_manager_and_ledger.md) is the participant that holds the canonical record of the case.
This record is the case ledger.
Participants send their changes to the CASE_MANAGER as protocol messages.
The CASE_MANAGER checks each change, and admits the change to the case only if the change is valid.
For each admitted change, the CASE_MANAGER writes one case ledger entry (CLP-07-013).

The CASE_MANAGER writes the entries in the order that it admits the changes.
The CASE_MANAGER then sends a copy of each entry to the other participants.
The copy of the ledger that a participant holds is its replica.

A decision that changes nothing is not an entry.
For example, the CASE_MANAGER does not write an entry when it sees that a deadline has passed and nothing else changes.

The table below names each entry by its protocol message.
A protocol message has the form of an ActivityStreams activity: a verb and the object of the verb.
For example, `Add(ParticipantStatus)` adds a new status to a participant.
The [message reference](../../reference/messages/index.md) describes each message.
The Case Owner is the participant that created the case, or that later received ownership of the case.

| Event | Belongs to | Recorded as |
|---|---|---|
| Case creation | The case | The first entry of the ledger (the genesis entry), the CASE_MANAGER's `Create(VulnerabilityCase)` |
| A participant joins | The participant | The participant's acceptance of the invitation to the case, and the CASE_MANAGER's record of the new participant |
| Report received, valid, accepted, deferred, closed | The participant | The participant's status update, `Add(ParticipantStatus)`, or the act that changes the participant's RM state: joining, validating, deferring, or leaving the case |
| Vendor awareness, fix ready | The vendor | The vendor's status update, `Add(ParticipantStatus)`, with a new fix-path state |
| Fix deployed | The deployer | A status update with a new deployment state, sent by the deployer, or by the CASE_MANAGER or the Case Owner for the deployer |
| Public awareness, public exploit, attacks observed | The case | The CASE_MANAGER's own `Add(CaseStatus)`, written when the CASE_MANAGER accepts a participant's report as the state of the case (adoption) |
| Embargo proposed, accepted, rejected, canceled, ended | The case | The proposal's `Invite(EmbargoEvent)`, the Case Owner's activation or its rejection `Update(EmbargoEvent{status: REJECTED})`, the CASE_MANAGER's cancellation of an abandoned proposal, and the termination's `Update(EmbargoEvent{status: TERMINATED})` |
| Invited to an embargo | The participant, per embargo | The CASE_MANAGER's `Update(EmbargoConsent)` that sets the participant's consent row to `INVITED`, with the RSVP deadline of the Invite |
| Consent given, refused, or timed out | The participant, per embargo | The participant's `Accept` or `Reject` of the embargo Invite, or the CASE_MANAGER's `Update(EmbargoConsent)` |
| A note added or removed | The case | The `Add` or `Remove` of the note |
| A case reference added | The case | The CASE_MANAGER's own `Add(CaseReference)`, written when it admits a participant's offer of the reference, or when it lifts the evidence of a public-state basis into the case (CM-34-005, CM-34-013) |
| Case closed | The case | The Case Owner's `Leave(VulnerabilityCase)` |
| Case ownership transferred | The case | The transfer offer, the answer to the offer, and the CASE_MANAGER's `Update(VulnerabilityCase)` that names the new owner |

A proposal leaves the proposed state in one of three ways.
The Case Owner accepts it, and the embargo starts.
The Case Owner rejects it.
Or the proposal is canceled: the CASE_MANAGER abandons it when the case becomes public, an exploit is public, or attacks are observed (EMB-16-001), or the end of the embargo in force closes it (EP-08-004).
A cancellation is not a decision about the proposal's terms, so a measure keeps it apart from a rejection.

Every embargo carries its end time.
The proposal also carries the proposer's ledger position: the last entry that the proposer held when it sent the proposal (SYNC-18-001).
That position shows what the proposer could see of the case, such as which embargo was in force.

The ledger is thus a history of the case in time order.
The ledger records every change to report status, embargo, consent, participants, and case status.

The ledger is a hash chain: each entry includes the hash of the entry before it.
Thus no one can change an earlier entry without detection.
Each entry has a log index, which is the position of the entry in the hash chain.
The log index gives the authoritative order in which the CASE_MANAGER admitted the changes (CLP-14-001).

---

## Events from the process models

The six events of the [2021 model](origins/index.md) are vendor awareness, fix readiness, fix deployment, public awareness, a public exploit, and observed attacks.
The process models add the other events of the event table.
The table below gives the step of a process model at which each of these events occurs.

| Event | Process model step |
|---|---|
| Report receipt ($\evR_i$) | RM Start → Received |
| Report validation ($\evVa_i$) | RM → Valid |
| Report acceptance ($\evAc_i$) | RM → Accepted |
| Report closure ($\evC_i$) | RM → Closed |
| Embargo start ($\evE$) | EM → Active, the first time on the case |
| Embargo exit ($\evEx$) | EM → eXited |
| Joining ($\evJ_i$) | Acceptance of the Stub Invite to the case (CM-11-001) |
| Embargo agreement ($\evS_i$) | PEC → `AGREED` |

The embargo start ($\evE$) and the embargo exit ($\evEx$) belong to the whole case, because a case has at most one active embargo.
When an embargo is active, $\evJ_i$ and $\evS_i$ are one event.
The reason is that acceptance of the Stub Invite both joins the case and agrees to the embargo (CM-11-001).
Joining and embargo agreement are separate events only for a participant that joins when no embargo is active, or that answers a later embargo.

### Splitting embargo exit by cause

The same change of state can be a success or a failure, depending on its cause.
Thus the measures split the embargo exit into three outcomes by cause.

| Split | Meaning |
|---|---|
| Embargo exit on its own terms ($\evExOwn$) | The embargo ends because its end time is reached, or ends early because fixes are ready or deployed |
| Embargo exit on a threat signal ($\evExThreat$) | The embargo ends because of public awareness, a public exploit, or observed attacks |
| Other early embargo exit ($\evExOther$) | The embargo ends early for another reason, or for no recorded reason |

The protocol records this split.
When the cause is known, a terminated embargo records a structured cause: `END_TIME_REACHED`, `THREAT_SIGNAL`, `FIX_READY`, `FIX_DEPLOYED`, or `OTHER` (EMB-13-010).
Every cause except `END_TIME_REACHED` means that the embargo ended early.

`END_TIME_REACHED`, `FIX_READY`, and `FIX_DEPLOYED` are $\evExOwn$.
`THREAT_SIGNAL` is $\evExThreat$.
An early end with the cause `OTHER`, or with no recorded cause, is $\evExOther$.
Only the CASE_MANAGER can record `THREAT_SIGNAL`, when a case status update sets public awareness, a public exploit, or observed attacks (EMB-13-005).
Thus $\evExOther$ is never a recorded threat signal.

### Public awareness is one event

Public awareness ($\evP$) is one event of the case, whatever made the information public.
A coordinated publication by a participant and a leak are different causes, but each is one $\evP$.

A participant reports public awareness with a case status update that sets P.
The update can state a public-state basis for P: who made the information public, with evidence links in the case's reference format ([ADR-0226](../../adr/0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md)).
The "who" is the sender, another participant that the basis names, someone outside the case, or unknown.
The basis can also state how the information was made public: deliberately, unintentionally, or in a way not known ([ADR-0236](../../adr/0236-a-public-state-basis-states-whether-it-was-made-public-on-purpose-and-a-publishers-own-deliberate-publication-is-graded-as-its-choice.md)).
The "how" is independent of the "who": a sender can say that it made the information public itself, by mistake.
A status that sets P with no basis reads as unknown, for both the "who" and the "how".
A basis that states no "how" reads as made public in a way not known, whatever its "who".
The case history keeps the "how" as stated beside the "who", and no measure reads it.

Each basis is its sender's observation.
"I posted this" and "I saw this posted" are both true, and either shows that the information is public.
So the case keeps every basis side by side, and the case-level $\evP$ event carries the bases of the case status that set it (CEH-04-021).
The history also keeps every basis that any status states, with its author and the embargo then in force (CEH-04-022).

The same is true of a public exploit ($\evX$).
A basis for X says who published the exploit, as its sender observed it.
Observed attacks ($\evA$) are observed, not published, so a basis for A carries evidence and no "who".

The basis does not split $\evP$ or $\evX$ into one event for each cause.
It records what each participant said about the event, and the Case Manager or Case Owner decides what those observations mean.

### Mitigations, detections, and published fixes

A case reference links to a resource, such as an advisory, a patch, or a note of the case.
The reference carries tags that say what kind of resource it is, such as `mitigation`, `signature`, or `patch`.
The reference also states its visibility: `private`, `public_not_disclosing`, or `public_disclosing` (CM-05-022).
A public resource is `public_disclosing` when an adversary could reproduce the vul from it in short order.
A mitigation that a participant writes as the text of a case note is a `private` reference to that note (CM-05-027).

The case reads five facts from the references that the CASE_MANAGER admits ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md)).
Each fact belongs to the case, and each occurs at most once.

| Fact | The entry that records it |
|---|---|
| Mitigation available ($\evM$) | The first admitted reference tagged `mitigation`, with any visibility (CEH-04-029) |
| Detection available ($\evDt$) | The first admitted reference tagged `signature`, with any visibility (CEH-04-029) |
| Mitigation published ($\evMpub$) | The first admitted reference tagged `mitigation` that is public, disclosing or not (CEH-04-030) |
| Detection published ($\evDtpub$) | The first admitted reference tagged `signature` that is public, disclosing or not (CEH-04-030) |
| Fix published ($\evFpub$) | The later of the first admitted public reference tagged `patch` and the case status that makes the case public (CEH-04-031) |

A published fact also makes its available fact true.
When the first public reference of a tag has no earlier reference of that tag, the same entry records the available fact and then the published fact (CEH-04-032).

A published mitigation or detection does not make the case public, so $\evMpub$ and $\evDtpub$ can come before $\evP$.
A fix published needs both the fix and the vul to be public.
Thus a silent patch, which is public but does not disclose the vul, becomes $\evFpub$ only at the entry where the case becomes public.
A public exploit with the public unaware is a state that public awareness must follow, so the adoption of $\evX$ also makes the case public for $\evFpub$.
A reference never changes the public state of the case itself.
Only the case status that the CASE_MANAGER adopts does that.

An offer of a reference, and the answer to the offer, carry the reference but record no fact (CEH-04-014).
A reference that the CASE_MANAGER declines never joins the case.

---

## Two clocks

Each ledger entry carries two times.

| Time | Where it is | What it means |
|---|---|---|
| Commit stamp | The `published` field of the entry, equal to its `receivedAt` | The time on the CASE_MANAGER's clock when the CASE_MANAGER committed the entry (CLP-14-002); the commit stamp never decreases in log order (CLP-14-003) |
| Claimed time | The `published` field of the activity in the entry | The time that the sender put on its activity; every activity must carry a claimed time (CLP-15-006) |

All commit stamps in a case come from one clock, the CASE_MANAGER's clock.
Thus the interval between any two commit stamps in a case is a valid comparison.
A commit stamp tells you when the CASE_MANAGER learned of an event.
The CASE_MANAGER can learn of an event after the event occurred.

A claimed time comes from the clock of the sender.
The sender should use the time that the event occurred, not the time that the sender sent the message or sent it again (CLP-15-004).
The claimed times of one participant must not decrease across activities that depend on each other (CLP-15-003).
The claimed times of two different participants come from two different clocks, so these claimed times can disagree.

The CASE_MANAGER records each claimed time as received, and does not correct it.
The reason is that the ledger records what the CASE_MANAGER observed (CLP-15-005).
The ledger does not try to rebuild the order of events at each participant.

Some entries are written by the CASE_MANAGER itself, for example an adopted case status or an embargo termination.
For these entries, the commit stamp and the claimed time both come from the CASE_MANAGER's clock.

---

## Data gaps

Most measures need only the case ledger.
The gaps in this section limit some measures.

### Statuses seated at case creation

The Case Owner creates the case after it receives the report.
The [RM model](../process_models/rm/index.md) gives each participant a report state, such as Received, Valid, Accepted, Deferred, or Closed.
The creation sequence puts the Case Owner at RM Received (CM-14-009), and puts the reporter at RM Accepted (CM-14-012).
A Case Owner with the Vendor role is also Vendor Aware in that first status, because the report is how the Case Owner learned of the vulnerability (VP-03-002).
The CASE_MANAGER commits these two statuses during the creation sequence.
Thus the commit stamps of these two statuses show the creation time, not the time of each event.

For the Case Owner, the time of report receipt ($\evR$) is the creation time, and so is the time of vendor awareness ($\evV$) for a Case Owner with the Vendor role.
The time that the Case Owner actually received the report stays with the Case Owner, outside the case ledger.
The time on the report gives a bound on how long the Case Owner held the report ([Awareness Before Exposure](awareness_before_exposure.md#timing)).
For the reporter, report acceptance ($\evAc$) is not a decision, so $\evAc$ has no interval to measure.
The later validation and acceptance by the Case Owner are separate entries.
Thus the time from case creation to the validation and acceptance by the Case Owner is measurable.

### Clock decisions are stamped when the CASE_MANAGER next acts

Two kinds of change occur because a deadline passes:

- An embargo reaches its end time.
- An embargo Invite reaches its RSVP deadline, and the invitee has not answered. The RSVP deadline is the time by which the invited participant must answer.

A timer does not start these changes.
The CASE_MANAGER ends an embargo at the end time in one of two conditions (EMB-13-003):

- The CASE_MANAGER next handles the case.
- An outside service, such as a monitor of embargo timers, tells the CASE_MANAGER to end the embargo.

The CASE_MANAGER times out an unanswered Invite when it next processes an embargo activity for the case (CM-28-015, CM-28-028).

The CASE_MANAGER stamps each of these changes when it makes the change.
This time can be much later than the deadline.
The claimed time of the termination is also the time that the CASE_MANAGER handled the case, not the end time.

The record keeps each deadline.
The embargo carries its end time, and the Invite carries its RSVP deadline.
Each termination records its cause, and `END_TIME_REACHED` is the cause for an embargo that ended because its end time passed.
For an `END_TIME_REACHED` termination, the end time on the embargo is the actual end of the embargo.
The commit stamp of the termination is only the latest possible end.

### An ownership-transfer expiry is not ledgered

An offer to transfer case ownership carries an end time.
When the end time passes, the CASE_MANAGER treats the offer as closed.
The CASE_MANAGER does not record an entry for the expiry, because no participant's record changes (CM-21-043, ADR-0152).
A measure of the time from an offer to its expiry must get the expiry time from the end time on the ledgered offer.

### The case's public state is stamped when it is adopted

A participant can learn of public awareness, a public exploit, or attacks.
The participant then reports this information in its own status update.
The status update can also say who made the information public, and how, and link evidence for it, in its public-state basis ([Public-state basis](../../reference/messages/cs.md#public-state-basis)).
The CASE_MANAGER ledgers the status update with the claimed time of the participant.

The PXA state of the case changes only when the CASE_MANAGER adopts the report.
To adopt the report, the CASE_MANAGER commits its own `Add(CaseStatus)`.
Both times on the `Add(CaseStatus)` entry come from the CASE_MANAGER's clock at adoption.
The case status in the entry usually takes its time from that clock too.
But the case status is always timed later than the one before it ([CM-29-005](../../reference/vultron-spec/requirements/case-management.md#cm-29-005)).
So when the clock has not passed the time of the status before it, the new status is timed one microsecond after that status instead.
This happens when two adoptions fall in one clock tick, or when the clock steps back.

Thus the case-level time of $\evP$, $\evX$, or $\evA$ is the time that the CASE_MANAGER adopted the report.
The case-level time is not the time that a participant first reported the event.
The first report is in the status entries of the participants.
These status entries come before the `Add(CaseStatus)` entry in the ledger.

### Events outside the protocol are stamped when reported

Some events are protocol acts, for example an acceptance, an embargo step, or a join.
For a protocol act, the event and its commit occur at almost the same time.

The events $\evX$ and $\evA$ occur outside the protocol.
A participant can report $\evX$ or $\evA$ a long time after the event.
The record does not show the length of this delay.

### Refusals and replays are not on the ledger

When the CASE_MANAGER does not admit a change, it sends a refusal notice to the participant that sent the change (CLP-05-001).
A refusal notice is about the ledger, not about the case.
A replica that misses entries can ask the CASE_MANAGER to send the entries again, which is a replay.

A request for a replay is also about the ledger, not about the case.
Thus the CASE_MANAGER does not ledger refusal notices or replay requests (CLP-02-012, CLP-02-013).
A count of refusals or replays must use the CASE_MANAGER's own logs or its outbox.

### Embargo register entries and consent rows carry no times of their own

An entry in the embargo register holds a status.
A participant's consent row also holds a status.
Neither record holds the time of the step that set the status.

These records do hold two deadlines: the end time of an embargo, and the RSVP deadline of an Invite.
The time of each step is only in the ledger entry that recorded the step.
Thus every embargo measure must connect the embargo register and the consent rows to the ledger entries.

---

## Who observes what

The CASE_MANAGER holds the complete ledger.
Every other participant holds a replica of the ledger.
A participant's replica receives ledger entries while the participant is active in the case (CM-10-004).
A participant is active after it joins the case, until it is removed.
While an embargo is active, a participant is also active only if it agreed to that embargo.

These conditions stop or pause the flow of entries to a participant:

- An embargo is active, and the participant has not agreed to it. The participant receives no entries until it agrees or the embargo ends. Then the participant receives every entry that it did not get, in order (CM-10-005, CM-10-006).
- The participant's report is closed. The participant receives no entries after the entries that record its closure (CM-23-004).

Thus a participant's replica holds all or part of the CASE_MANAGER's ledger.
Only the CASE_MANAGER's ledger is complete.

The ledger can only be as accurate as the reports of the participants.
The table below shows the source of each kind of event.

| Event | Source |
|---|---|
| Report handling, embargo steps, consent, joining | Protocol acts. The ledger records each act when it occurs. |
| Fix readiness | The vendor's own report |
| Deployment | The deployer's own report, or a report for the deployer by the CASE_MANAGER or the Case Owner. Deployment is the event that participants report least often. |
| Public exploit, attacks observed | Events outside the protocol. The case learns of them only when a participant reports them. |

Most of the events that the process models add are protocol acts.
These acts include $\evAc_i$, $\evE$, $\evEx$, $\evJ_i$, and $\evS_i$.
The CASE_MANAGER writes each of them to the ledger when it admits the act, except the statuses seated at case creation.
Thus a measure can read the order of two protocol acts from the ledger alone.
An order that uses $\evX$ or $\evA$ has the observation problems of those events.

Parties outside the case see only what the participants publish.
[Observing Skill](observing_skill.md) shows what the public record alone can tell.

---

## In a two-party case

A two-party case has one reporter and one vendor.
The participant-agnostic state of a two-party case is the same as in any case: one PXA state and one EM state.

The participant-specific state of a two-party case has two copies:

- The reporter holds an RM state and consent rows.
- The vendor holds an RM state, a fix path, and consent rows.

In a two-party case, $\evV$ and $\evF$ each occur at most once, because the case has one vendor.
Thus the six-event [2021 model](origins/index.md) is almost correct for a two-party case.

Deployment ($\evD$) is the exception.
The case records $\evD$ only in one of two conditions:

- The vendor also has the Deployer role.
- A deployer joins the case. The case then has three participants and is no longer a two-party case.

---

## Reading the record

A measure starts with the CASE_MANAGER's ledger.
If the CASE_MANAGER's ledger is not available, the measure merges the replicas of the participants.
For embargo times, the measure connects the embargo register and the consent rows to the ledger entries that set them.

!!! info "In the reference implementation"

    The demo scenarios write each actor's copy of the ledger as JavaScript Object Notation (JSON) Lines files, under `devlogs/<demo>/<actor>/` (`vultron/demo/helpers/ledger_dump/`).
    Each file holds one actor's copy of the ledger for one case.
    `vultron-demo-report` (`vultron/demo/report/`) reads these files and merges the replicas into one timeline for each case, in log order (DRPT-02).
    The report also shows which actors' replicas hold each entry.
    Each timeline event shows the actor, the semantic type, the target, the commit stamp, and the state changes that the entry records.
    The measure layer reads the same files through one shared reader (`vultron/measure/ledger/`).
    No entry says whose copy it is, because a replica's entries are identical to the CASE_MANAGER's, so the reader finds the copy by completeness.
    It reads a copy alone when that copy holds every log index without a gap and every entry that any other copy holds.
    Otherwise it merges the replicas and names the log indices that no replica holds.
    Completeness can only be judged against the files the reader is given, so the reader also reports whether the ledger's end is confirmed.
    The end is confirmed when the last entry is the CASE_MANAGER's own closure, or when another copy ends on the same entry.
    The measure layer then derives the case's event history from the entries (`vultron/measure/history/`).
    Each event in the history names its kind, and the participant it belongs to or the case.
    Each event also names the semantic type and log index of the entry that recorded it, the commit stamp, and the claimed time in a separate field.
    Each event carries the labels of the data gaps on this page that affect its time, and a deadline when the ledger records one that bounds the time.
    An embargo proposal event names its proposer and carries the proposed end time and the proposer's ledger position (CEH-04-024, CEH-04-026).
    An embargo start event carries the end time of the embargo that started (CEH-04-027).
    Each mitigation, detection, or fix-published event names the case reference that it was read from (CEH-04-033).
    It also names the participant that brought the reference to the case, when the ledger says: the sender of the reference offer that the CASE_MANAGER accepted, or the reporter of the status whose evidence held the reference (CEH-04-035).
    A fix published at the entry that makes the case public names the earlier `patch` reference, and carries the data-gap labels of that adoption (CEH-03-012, CEH-03-014).
    A proposal that is rejected or canceled gives one rejection or cancellation event, which names the actor that rejected or canceled it (CEH-04-025).
    When only a later copy of the case shows the proposal closed, as in a merged ledger that lacks the step, the event names the actor that sent that copy instead.
    A relayed copy of a rejection or a cancellation gives no second event.
    The history lists every entry that named a state behind the state already reached, and it records no event for that state.
    `vultron-case-history` (`vultron/measure/history/cli.py`) writes the event history of a case from the ledger files it is given, as JSON for a program or as a Markdown table for a person.
    The table names each actor and object by a display name, never by a bare identifier.
    It words each event with the phrase that the semantic registry gives its semantic type.
    The command fails with an error when a file is missing, when the files it is given hold no ledger entry, or when they do not hold the case it is asked for.
    The same walk gives the case narrative (`vultron/measure/history/narrative.py`), which the case shadow tool shows.
    The narrative has one line for each entry, with its two times, its actor, its object, its phrase, and each state that the entry changed.
    The interval query (`vultron/measure/history/intervals.py`) gives the time between any two events of the history, as [Margins and Intervals](margins_and_intervals.md#computing-an-interval) describes.
    From the history, the measure layer builds one case-state sequence for each participant that has a vendor-awareness event (`vultron/measure/sequences/`).
    Each sequence holds that vendor's fix-path and deployment events and the case's public-state events, in log order, and must replay as a valid start of a case history.
    The model counts the public as aware once an exploit is published, and the vendor as aware once the public is.
    So when the ledger records one of these events late, after another event, the sequence moves it up to where the model puts it and marks it.
    When the ledger never records public awareness after a published exploit, the sequence adds an implied public-awareness event at the exploit's log index and times, and marks it.
    The case's event history stays as the ledger records it.
    The layer reports every other participant with the reason it has no sequence, and it computes no score.
    The measures that score these sequences, and the standing record that gathers the results for one case, are on [Judging a Case Against Chance](judging_against_chance.md#many-vendors).

## Further reading

- [The CASE_MANAGER and the Case Ledger](../case_lifecycle/case_manager_and_ledger.md) — the ledger that supplies every entry and every time on this page.
- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the orders of these events that a case should achieve.
- [Judging a Case Against Chance](judging_against_chance.md) — how a case's record is compared with chance.
- [Margins and Intervals](margins_and_intervals.md) — the intervals between these events that the two clocks make measurable.
- [Open Questions](open_questions.md) — the questions about measuring CVD that are still open.
