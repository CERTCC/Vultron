---
status: accepted-provisional
date: 2026-12-04
created: 2026-12-04
updated: 2026-12-04
revision: 1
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
Participants address their case messages to it (ADR-0109, PCR-08-001), and it tells each participant what the case admitted.
But no rule said that one activity names one recipient.
Some senders put several actors in `to`.
The end-of-embargo `Announce` of #6483 went to every recipient at once, so a removed signatory saw who else was told, including participants who joined after it left.

The maintainer's rule (2026-12-04): "all messages in vultron should be point-to-point. the case manager acts as a hub and each participant message is a DM. Multiple 'to' addressees on an outgoing message is a code smell that we've missed a requirement somewhere."

How is an outbound activity addressed, where is that enforced, and what does a receiver do with an inbound activity that names several addressees?

## Decision Drivers

- No recipient learns from a message who else received it.
- Each send has one recipient, so each delivery, retry and refusal has one actor to answer for.
- A redelivered act rebuilds the same activities, so the receiver's dedup still holds (ID-04-004, OX-06-002).
- One rule, kept in one place, catches every sender, including one not written yet.
- A receiver stays liberal in what it accepts from other implementations (Postel).

## Considered Options

- One activity per recipient, refused at the seal of the outbound body
- One activity per recipient, refused in each factory
- Keep several actors in `to` and trust each sender to choose them

## Decision Outcome

Chosen option: "One activity per recipient, refused at the seal of the outbound body", because the seal is the one step every outbound activity passes before it is queued, whoever built it.

1. **One addressee.**
   Every activity an actor sends names exactly one actor in `to`.
   It names nothing in `cc`, `bto`, `bcc` or `audience`, and it does not address a collection such as a case's participants.
   An activity addressed to nobody is not sent: a CASE_MANAGER decision is committed, and each replica learns it from the ledger fan-out, one `Add(CaseLedgerEntry)` to each.
2. **A message to several actors is several activities.**
   A sender with several recipients builds one activity for each, and each activity's id is derived from the act and its recipient.
   One shared emit, `_EmitToEachRecipientBase`, is that mechanism: a node lists its recipients, and the emit builds, queues and records one activity for each.
3. **Refused where the body is sealed.**
   Every outbound body is sealed before it is queued (VM-08-003).
   The seal refuses a body addressed to more than one actor, to a collection, or to anyone outside `to`, so nothing badly addressed reaches an outbox.
   It does not refuse a body addressed to nobody, which the outbox refuses to deliver (OX-08-001).
   The refusal is a defect of the sender and is raised, not repaired.
4. **The receiver stays liberal.**
   An inbound activity that names the receiver in `to` is addressed to it, whatever else `to` names (HP-01-005).
   The receiver processes it, and sends any answer to the sender alone.
   `cc`, `bto`, `bcc` and `audience` still address no Vultron recipient, so a receiver named only there holds a misaddressed copy and refuses it (HP-01-005, HP-10-001).
   No existing rule asks a receiver to refuse a message only because its sender broke rule 1, and this ADR adds none: strict in what it sends, liberal in what it accepts, as RSH-09 and IE-11-002 already are.
5. **A genesis act names one addressee.**
   The create-case trigger's `Create(VulnerabilityCase)` is the case's genesis act and its first ledger entry, so it is one activity.
   Its request names at most one actor in `to`, and a request that names more is refused at the edge.

### Consequences

- Good, because no recipient learns from a message who else received it.
- Good, because each outbox row has one recipient, so a delivery failure names one actor.
- Good, because a new multi-recipient sender fails its first test rather than leaking a roster.
- Bad, because a broadcast is N activities with N ids and N proofs, not one.
- Bad, because the create-case trigger now refuses a request that names several recipients, which it used to send one `Create` to.

## Validation

- `test/adapters/test_outbox_point_to_point.py` asserts that the seal refuses more than one `to`, any `cc`, `bto`, `bcc` or `audience`, and a participants collection.
- `test/adapters/driven/trigger_activity_adapter/test_sealed_body_audit.py` asserts that every trigger-port method seals a body with one `to` and no secondary addressing.
- The unit, integration and demo suites run with the refusal in place, so every sender they reach is checked.

## Pros and Cons of the Options

### One activity per recipient, refused at the seal of the outbound body

- Good, because the trigger adapter, the sync adapter and the outbox route all seal, so no sender can skip the check.
- Bad, because the refusal comes after the activity is built, not where its recipient list was chosen.

### One activity per recipient, refused in each factory

- Good, because the refusal names the factory that built the activity.
- Bad, because some outbound activities are not built by a factory, so the check has gaps.

### Keep several actors in `to`

- Good, because one activity reaches many recipients.
- Bad, because every recipient learns the others, which is what #6483 found.

## More Information

ADR-0109 retired `cc` as an addressing mechanism; this ADR makes `to` name one actor.
ADR-0196 gives a refusal notice one recipient; this ADR makes that true of every activity.

Generated spec requirements: `outbox.yaml` OX-08-005 through OX-08-008.
