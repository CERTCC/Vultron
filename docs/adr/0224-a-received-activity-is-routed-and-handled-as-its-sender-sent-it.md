---
status: accepted-provisional
date: 2026-11-30
created: 2026-11-30
updated: 2026-12-07
revision: 3
status_override: >-
  The maintainer approved on 2026-12-07, in the #6510 epic run, updating its
  embedded-object rule now that objects carry their own proofs (#6843).
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; ADR-0198; ADR-0205; ADR-0214; ADR-0222; the #6510 epic
  run, which found the defect while building #6625
informed: []
stakeholder_type: [project-contributor]
---

# A Received Activity Is Routed and Handled as Its Sender Sent It

## Context and Problem Statement

The inbox parses each delivery into a typed activity.
Before this decision, ingress did not route that activity.
It wrote the activity and its inline objects as rows into a scratch store, then read the activity back through the store's read pipeline.
The scratch store answered every other id from the receiver's own store first, so "the receiver's record wins over the carried copy".

That read merged two different things by id: what the sender said, and what the receiver holds.
When the receiver held an object under the id of an inline object, routing and the handler got the receiver's copy, not the sender's.
A Case Owner's `Update` of an embargo's status reached the CASE_MANAGER as the held embargo, without the new status, so no pattern matched it (#6625).
A typed reference whose type differed from the held object's type could also take the held object's type (#6632).

The received message is the thing that downstream processes act on.
A delivery can also embed an act of another actor, such as the `Invite` an `Accept` answers.
Since ADR-0222, that act travels exactly as its author sent it, with its author's proof, or by its id alone, and the inbox verifies each embedded proof by its author's key before it parses the delivery (SIG-01-004, SIG-03-006).
How does ingress resolve what a delivery names without replacing what it carries?

## Decision Drivers

- A handler judges the message a peer sent, so it must read that message, not the receiver's record of the same ids.
- An embedded act of another actor is authentic once its author's proof verifies at the inbox (SIG-03-006), so the carried copy is that actor's own statement.
- A bare reference names an object and carries nothing else, so reading the held object for it is correct.
- A typed reference names an object of a stated type, so the held object stands in only when it is of that type (MV-10-011).
- A guard that compares a claim with the receiver's record is a trust decision, and it belongs in the guard, where it is explicit (HP-08-006).
- Nothing from a received inline object is written at receipt or on replay (IO-03-004, CLP-10-038).
- Ingress only rehydrates what the receiver holds or retrieves what it lacks; it never reconstructs, in the glossary's sense, a part of the message from other data.

## Considered Options

- Route the parsed activity, with references resolved in place and inline objects kept as sent.
- Keep the scratch-store rebuild, and add a per-pattern exception that routes the carried copy.
- Keep the scratch-store rebuild, but stop its reads from going through to the receiver's store.
- Route the parsed activity, but read an embedded act of another actor as its id, resolved from the receiver's record.

## Decision Outcome

Chosen option: "Route the parsed activity, with references resolved in place", because it is the only option in which every handler reads the message its sender sent.

1. **The parsed activity is the routed activity.**
   Ingress routes the activity the parser yields, with each inline act and object exactly as sent.
   Ingress MUST NOT reconstruct any part of it: no step replaces an inline act or object with a record the receiver holds, and no step compares the two to decide which one routes.
2. **An embedded act of another actor is read as sent.**
   Its author's proof was verified at the inbox before the delivery was parsed (SIG-03-006, ADR-0222), so the carried copy is authentic.
   A delivery whose embedded act carries no valid proof of its author's is refused there, so it reaches no handler.
   An act's id names one act, so a delivery that embeds an act under an id the receiver holds as an act of a different actor is refused at ingress (IE-10-006); only the two actors are compared, never the content.
   An inline object that is not an act is read as sent when its own author's proof verifies (ADR-0222).
3. **References are rehydrated or retrieved, and nothing else is resolved.**
   A bare id is rehydrated from the receiver's held record.
   A bare id the receiver does not hold goes on as its bare id, so the activity routes as an unresolvable object.
   Where a fetch path exists, the inbox answers that by retrieving the object from its origin (AKM-05-007).
   A typed reference in an `object` slot is resolved only to a held object of the type it names, and otherwise it goes on as its bare id (MV-10-011).
   A typed reference in any other slot stays as it arrived.
   A reference that carries a preview, and a case reference, stay as they arrived (ADR-0205, ADR-0165).
   An inline object whose `type` the wire vocabulary does not name stays as sent, so a pattern that asks for a type does not match it (VM-06-013).
4. **A guard that needs the receiver's record reads it by id.**
   A guard that compares a claim with what the receiver holds reads the stored record explicitly.
   It does not rely on the routed activity already being the stored copy.
   An answer's entitlement is read from the recorded request, as CM-11-017 and the invitee and addressee kinds require, while the answered act's other fields are read as carried.
   These are one act, so no single source is needed: with the id rule (IE-10-006) and the proof check (SIG-03-006), a carried answered act is either the act its actor signed under that id or refused.
5. **A deferred activity is replayed by parsing its sealed body again.**
   The record that holds a deferred activity holds its sealed body (IO-03-009).
   The replay parses that body and resolves its references, as a first delivery is resolved.
   No store holds any part of it, so no replay merges it with stored records.

### Consequences

- Good, because a handler reads the carried copy, so a status, a type or a field the sender stated reaches it.
- Good, because an embedded act of another actor routes even where the receiver holds no record of it, such as a participant's `Accept` of the Case Owner's `Invite` at the CASE_MANAGER.
- Good, because ingress has one path for every activity type, so the special case for an inline `Add(CaseLedgerEntry)` goes.
- Good, because a deferred activity needs nothing but its body, so the record keeps no rows staged from it.
- Bad, because a guard that used to see the stored copy for free must read the record itself.
  The guards that compare a carried object with a stored one already read it by id.

## Validation

- `test/adapters/driving/fastapi/test_inbox_holding.py` asserts that a routed activity carries its inline object as sent when the receiver holds another copy under that id, and that the receiver's store holds nothing from it.
  The same file asserts that a deferred activity is held as its body alone and replays as it arrived.
- `test/adapters/driving/fastapi/test_received_routed_as_sent.py` drives the real inbox and asserts that the handler gets the carried copy, that a typed reference never routes as a held object of another type, and that an inline `target` of a type the wire does not name routes no actor-target pattern.
- The same file asserts that an embedded act of another actor routes as carried, both over a held copy and where the receiver holds none.
- The same file delivers an `Accept` whose embedded `Invite` takes the id of the receiver's own `Invite` as the sender's act, and as a third actor's act, and asserts that neither reaches a handler.
- `test/adapters/driving/fastapi/test_signed_delivery_refusal.py` posts a forged `Accept(Invite{id: X, object: B, context: C2})` to the real inbox and asserts that it is refused for its embedded act's missing proof and that nothing is stored.
- `test/adapters/driving/fastapi/test_inbox_outcome_chain.py` drives an untrusted `Announce(VulnerabilityCase)` and the retired `Create`s through the real inbox and asserts their refusal.

## Pros and Cons of the Options

### Route the parsed activity, with references resolved in place

- Good, because what the sender said and what the receiver holds stay apart until a guard compares them.
- Neutral, because the parser already yields the most specific class for each inline object, so routing needs no store read to type it.

### Keep the rebuild and add a per-pattern exception

- Good, because the change is small.
- Bad, because each pattern that reads a carried field needs its own exception, and a missing one fails silently as an unknown activity.

### Read another actor's embedded act as its id

- Good, because a sender cannot put words in another actor's act.
- Bad, because an act the receiver does not hold, such as the Case Owner's `Invite` at the CASE_MANAGER, then has no record to rehydrate and no fetch path, so the reply routes as unresolvable.
- Bad, because ADR-0222's proof check already makes the carried copy authentic, so the substitution buys no trust and is a reconstruction.

### Keep the rebuild without the read-through

- Good, because inline objects would come back as sent.
- Bad, because the activity still goes through a store's write and read, which change its shape, and a scratch store is kept only to undo that change.

## More Information

- [ADR-0214](0214-how-a-received-message-is-checked-applied-and-kept.md) decides the received tree's stages and the one record a message is held in.
- [ADR-0222](0222-an-embedded-act-travels-exactly-as-its-author-sent-it-or-by-its-id.md) decides that an embedded act of another actor carries its author's proof, which the inbox verifies.
- [ADR-0198](0198-an-object-slot-holds-a-whole-object-a-typed-reference-or-a-uri.md) decides what an object slot holds.

Approved by the maintainer on 2026-12-03 ("approve 224") in the #6510 epic run; accepted provisionally once IO-03-004, IO-03-008, IO-03-009, IO-03-010 and EMB-18-015 cite it (MS-14-010).

Generated spec requirements: IO-03-004 (rationale), IO-03-008, IO-03-009, IO-03-010, IE-10-006.
