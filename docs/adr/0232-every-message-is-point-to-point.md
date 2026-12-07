---
status: accepted-provisional
date: 2026-12-04
created: 2026-12-04
updated: 2026-12-07
revision: 1
status_override: >-
  The maintainer approved this record on 2026-12-07, in the #6510 epic run, as
  restated in positive form and Simplified Technical English.
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the #6510 epic run (2026-12-04), where #6483 found an
  embargo-end Announce addressed to every recipient at once
informed: []
stakeholder_type: [project-contributor]
---

# Every Message Is Point to Point

## Context and Problem Statement

A Vultron case has one hub, the CASE_MANAGER.
Participants send their case messages to the CASE_MANAGER (ADR-0109, PCR-08-001), and the CASE_MANAGER tells each participant what the case admitted.
But no rule said that one activity has one recipient.
Some senders put several actors in `to`.
The end-of-embargo `Announce` of #6483 went to all its recipients in one activity.
Thus a removed signatory saw all the other recipients, including participants who joined after it left.

The maintainer's rule (2026-12-04): "all messages in vultron should be point-to-point. the case manager acts as a hub and each participant message is a DM. Multiple 'to' addressees on an outgoing message is a code smell that we've missed a requirement somewhere."

How does a sender address an outbound activity?
Where does the code enforce that rule?
What does a receiver do with an inbound activity that names several addressees?

## Decision Drivers

- A recipient learns from a message only that it received the message.
- Each send has one recipient, so each delivery, retry and refusal has one actor to answer for.
- A redelivered act builds the same activities again, so the receiver's dedup stays correct (ID-04-004, OX-06-002).
- One rule, in one location, applies to all senders, including senders that do not exist yet.
- A receiver accepts liberally what other implementations send (Postel).

## Considered Options

- One activity per recipient, refused at the seal of the outbound body
- One activity per recipient, refused in each factory
- Keep several actors in `to` and trust each sender to choose them

## Decision Outcome

Chosen option: "One activity per recipient, refused at the seal of the outbound body", because each outbound activity goes through the seal before the outbox queues it, whoever built it.

1. **One addressee.**
   Each activity that an actor sends names exactly one actor in `to`.
   `to` is the only addressing field that a Vultron activity uses: `cc`, `bto`, `bcc` and `audience` stay empty.
   An activity that names no addressee stays unsent.
   A CASE_MANAGER decision is an example: the CASE_MANAGER commits it, and each replica gets it from the ledger fan-out, one `Add(CaseLedgerEntry)` to each replica.
2. **A message to several actors is several activities.**
   A sender with several recipients builds one activity for each recipient.
   Each activity gets an id derived from the act and its recipient.
   One shared emit, `_EmitToEachRecipientBase`, does this: a node lists its recipients, and the emit builds, queues and records one activity for each.
3. **The seal refuses a bad address.**
   The seal operates on each outbound body before the outbox queues it (VM-08-003).
   The seal refuses a body that names more than one entry in `to`, an entry that is not an actor, or any entry in another addressing field.
   Thus only correctly addressed bodies get to an outbox.
   The seal accepts a body that names no addressee, and the outbox refuses to deliver it (OX-08-001).
   A refusal is a defect of the sender, so the seal raises an error and does not repair the body.
4. **The receiver accepts liberally.**
   An inbound activity that names the receiver in `to` is addressed to the receiver, whatever else `to` names (HP-01-005).
   The receiver processes the activity and sends each answer to the sender only.
   `cc`, `bto`, `bcc` and `audience` address no Vultron recipient.
   Thus a receiver named only in these fields has a misaddressed copy, and it refuses that copy (HP-01-005, HP-10-001).
   This ADR adds no receiver rule for a sender that breaks rule 1.
   A receiver is strict in what it sends and liberal in what it accepts, as RSH-09 and IE-11-002 already state.
5. **A genesis act names one addressee.**
   The `Create(VulnerabilityCase)` of the create-case trigger is the case's genesis act and its first ledger entry, so it is one activity.
   Its request names at most one actor in `to`, and the edge refuses a request that names more.

### Consequences

- Good, because a recipient learns from a message only that it received the message.
- Good, because each outbox row has one recipient, so a delivery failure names one actor.
- Good, because a new multi-recipient sender fails its first test, before it can show a roster to a recipient.
- Bad, because a broadcast is N activities with N ids and N proofs, not one.
- Bad, because the create-case trigger now refuses a request that names several recipients, which it used to send one `Create` to.

## Validation

- `test/adapters/test_outbox_point_to_point.py` asserts that the seal refuses more than one `to`, any `cc`, `bto`, `bcc` or `audience`, and a participants collection.
- `test/adapters/driven/trigger_activity_adapter/test_sealed_body_audit.py` asserts that each trigger-port method seals a body with one `to` and no other addressing field.
- The unit, integration and demo suites run with the refusal in place, so the seal checks each sender that they reach.

## Pros and Cons of the Options

### One activity per recipient, refused at the seal of the outbound body

- Good, because the trigger adapter, the sync adapter and the outbox route all seal, so the check applies to each sender.
- Bad, because the refusal occurs after the sender builds the activity, not where the sender chose the recipient list.

### One activity per recipient, refused in each factory

- Good, because the refusal names the factory that built the activity.
- Bad, because a factory does not build each outbound activity, so the check has gaps.

### Keep several actors in `to`

- Good, because one activity gets to many recipients.
- Bad, because each recipient learns the other recipients, which is what #6483 found.

## More Information

ADR-0109 removed `cc` as an addressing mechanism.
This ADR makes `to` name one actor.
ADR-0196 gives a refusal notice one recipient.
This ADR makes that true of each activity.

Generated spec requirements: `outbox.yaml` OX-08-005 through OX-08-008.
