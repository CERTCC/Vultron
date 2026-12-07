---
status: accepted-provisional
date: 2026-11-18
created: 2026-11-18
updated: 2026-12-07
revision: 1
status_override: >-
  The maintainer approved this record on 2026-12-07, in the #6510 epic run, as
  re-applied on current main and restated in positive form and Simplified
  Technical English; the decision is the 2026-11-18 planning interview for #6615.
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; Idea #6615, Issue #6456, PR #6611, Issue #6330; ADR-0033,
  ADR-0212, ADR-0124, ADR-0198; specs/case-management.yaml CM-18, CM-23-044;
  specs/message-semantics-mapping.yaml MSM-07; specs/status-dimension-objects.yaml
  SDO-03; specs/received-status-handling.yaml RSH-09;
  specs/case-ledger-processing.yaml CLP-07, CLP-15-011
informed: []
stakeholder_type: [project-contributor]
---

# A Replica Changes State Only From the Case Manager's Entries, and Consent Is Part of a Participant's Status

## Context and Problem Statement

A participant's record keeps its **Embargo Consent** as separate rows.
It holds one `EmbargoConsent` row for each embargo in the case's **Embargo Register** (ADR-0212 revision 1).
A row carries no time.
Only the entry that caused a change shows when a participant agreed, declined or timed out.
For the same reason, the rule that every received whole object carries `published` has an exemption for consent rows (CLP-15-011, PR #6611).

The case keeps the other state of a participant in a different way.
When the CASE_MANAGER receives a validate, engage or defer from a participant, it writes a new **Participant Status** for that participant.
The status has the date of the act.
The CASE_MANAGER ledgers it as its own `Add(ParticipantStatus)` entry.
Replicas only copy that entry.
"I accepted this embargo" is a statement about the state of the participant, as "I validated this case" is.
But the case records the two statements in different places and in different ways.

The ledger also has two kinds of entry.
For RM verdicts, engagement decisions, case closure and ownership transfer, the entry of the participant only records what it said, and the next entry of the CASE_MANAGER carries the change.
For an embargo answer, the participant's own `Accept` or `Reject` entry is the change.
Each replica runs the consent step itself when it applies that entry (ADR-0124 revision 3).

The question: **where does the case record a participant's consent, and from which entries can a replica change its state?**

## Decision Drivers

- The case records one fact once, because two records of the same fact can disagree (ADR-0212).
- Every change of a participant's state has a date, so a reader can trace a case event by event.
- A replica only copies what the CASE_MANAGER recorded (ADR-0124, CM-23-044).
- The ledger keeps the words of a participant as the participant sent them, so a signed message stays verifiable.
- The checks on an embargo answer stay in one place: is the embargo still available, and can this participant withdraw.
- A stored status is always whole, so the latest status gives the whole state of the participant.

## Considered Options

- Keep consent rows, and stamp each row with the time of the act that changed it.
- Move consent into the participant's status, and let replicas apply the answer of a participant from its own entry.
- Move consent into the participant's status, and let a replica change state only from the CASE_MANAGER's entries.

## Decision Outcome

Chosen option: "Move consent into the participant's status, and let a replica change state only from the CASE_MANAGER's entries", because it is the only option in which each change of a participant's state is one dated record, with one author, that every replica copies.

### A replica changes state only from the CASE_MANAGER's entries

A replica changes its copy of the case only when it applies an entry that the CASE_MANAGER wrote.
The replica keeps every other entry only as a record of a message.
When an act changes the case, the entry of the act comes first.
The CASE_MANAGER's entries that carry each change follow it.

The ledger already uses this rule for RM verdicts, engagement decisions, case closure and ownership transfer.
This decision makes it the rule for the whole ledger.
Consent and the status claims of a participant use the rule from this decision.
The Case Owner's decisions, case Invite answers, role grants and the content that participants add use it in later work, and later decisions settle their details.

### Consent is part of a participant's status

A **Participant Status** carries the whole consent table of the participant.
The table holds one answer for each embargo that the participant was invited to, answered or carried over to, and the RSVP deadline of each open invitation.
Each new status copies the table forward from the previous status, as it copies all other state that it leaves as it is.
Thus the latest status is the whole state of the participant.

An embargo that is in the register of the case but not in the table has not been asked about.
The register lists every embargo of the case, so this read is complete and has one meaning.
A proposal writes a status only for a participant whose consent it changes.

The CASE_MANAGER writes a new status when the consent of a participant changes.
This includes an `Accept`, a `Reject` or a `Leave` from the participant.
It also includes the CASE_MANAGER's own changes: a carry-over, a time-out, and its own consent as a stakeholder.
One act writes at most one new status for each participant whose consent it changes, and that status carries every row that the act changed.
The status is attributed to the participant whose consent it records and has the date of the act.
The CASE_MANAGER ledgers it as its `Add(ParticipantStatus)`.

The CASE_MANAGER reads **Signatory** and **Lapsed** from the latest status and the register.
This decision removes the separate consent rows and their `Create(EmbargoConsent)` and `Update(EmbargoConsent)` entries.
A status is a whole object that carries `published`, so the exemption of consent rows from the received-time rule goes with them.

A participant changes its consent only by an embargo activity.
The CASE_MANAGER refuses a status claim from a participant that changes its consent, and the reason names the activity to send.

### A participant claims what changed, and the CASE_MANAGER records the whole status

A participant reports a change of its own state with an `Add(ParticipantStatus)` that carries only the fields that changed.
A field that the claim leaves out keeps its value.
A claim only sets fields.
No wire object carries a null (VM-07-001), and the state that a claim reports only moves forward, so the CASE_MANAGER refuses a claim that carries a null.

The CASE_MANAGER checks each field of the claim against the state of the participant.
Then it merges the claim onto the latest status of the participant.
It records the result as its own entry, which names the claim that it came from.
The CASE_MANAGER's act gives the id and the time of the recorded status, and the status stays attributed to its participant.
The ledger holds both entries: first the claim of the participant as it arrived, then the CASE_MANAGER's `Add(ParticipantStatus)` with the whole status.

### A claim and a record are two types

A status claim is a type in which every field is optional.
The recorded status is a subclass of it that requires every field of a whole status.
This is the lifecycle-staged pattern of ADR-0033: the general type is the parent, and a more specific stage narrows it.
It is different in one way: the strict subclass owns the `ParticipantStatus` wire type, so a stored status always reads back as a whole status.
The parse edge reads a received claim of a participant into the claim type, because the message that carries it says that it is a claim.

### Effect on earlier decisions

This decision edits ADR-0212, ADR-0124 and ADR-0198 in place to match it, with the maintainer's approval of 2026-11-18.

- ADR-0212 keeps its consent states, its triggers and its register.
  Consent becomes a table on each status, the register gives "not asked", and each consent change is a status entry of the CASE_MANAGER that carries its time.
- ADR-0124 keeps its single apply function and its rule that a replica copies.
  The entry of an act becomes a record, and the CASE_MANAGER's entries after it carry each change.
- ADR-0198 keeps its rule that every received whole object carries `published`, and keeps its other exemptions.
  It removes the exemption for an embargo consent row.

### Consequences

- Good, because each change of a participant's state, its consent included, is one dated status, so a reader can trace the case event by event.
- Good, because a replica only copies statuses that the CASE_MANAGER wrote, and the nodes that applied an embargo answer on a replica go away.
- Good, because the ledger keeps the message of each participant as it was sent, next to the record of what it changed.
- Good, because a participant reports only what changed, so a report of one field leaves every other field as it is.
- Good, because the received-time rule has one exemption less.
- Bad, because an answer to an embargo becomes two entries, the answer and the status, where it was one.
- Bad, because every status repeats the consent table.
  A case has few embargoes, so the table is small.
- Bad, because a claim that carries only changes hides any drift between the participant's view of its own state and the CASE_MANAGER's view.
- Bad, because the wire format changes: the status carries consent, a status claim can be partial, and `EmbargoConsent` stops travelling as an object of its own.
  The prototype keeps no compatibility with the old format.

## Validation

- Unit tests merge claims onto statuses.
  They assert that a field that a claim leaves out keeps its value, that the CASE_MANAGER refuses a claim that carries a null, and that it refuses a claim that changes consent.
- Tests assert that every consent change writes one dated status, and that signatory and lapsed give the same results as before.
- The rebuild-from-ledger test of ADR-0124 rebuilds consent from statuses alone.
- For the entry kinds that use this decision, a test asserts that a replica effect applies only entries that the CASE_MANAGER wrote.

## Pros and Cons of the Options

### Keep consent rows, and stamp each row with the time of the act

- Good, because it is the smallest change, and the rows stay on the participant record.
- Good, because it removes the exemption from the received-time rule.
- Bad, because consent stays the one part of the participant's state that is outside its status, so the latest status holds only part of its state.
- Bad, because replicas continue to apply embargo answers themselves.

### Move consent into the status, and let replicas apply answers from the participant's entry

- Good, because consent has a date and is part of the whole state.
- Bad, because a replica must still run the consent step from the message of a participant, so two kinds of entry change the state of a replica.
- Bad, because each replica must build the status that records an answer, and so each replica reads the time of the act.

### Move consent into the status, and let a replica change state only from the CASE_MANAGER's entries

- Good, because one author writes every change of state, and every replica copies it.
- Good, because consent has a date and is part of the whole state.
- Bad, because each answer is two entries.

## More Information

The decision came from the planning interview for Idea #6615 on 2026-11-17 and 2026-11-18.
The implementation work amends the specs that encode the replaced decisions, together with the code that meets them, so that each spec describes only behavior that the code has.
