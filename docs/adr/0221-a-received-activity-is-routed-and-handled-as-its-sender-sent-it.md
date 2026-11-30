---
status: proposed
date: 2026-11-30
created: 2026-11-30
updated: 2026-11-30
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; ADR-0198; ADR-0205; ADR-0214; the #6510 epic run, which
  found the defect while building #6625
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
How does ingress resolve what a delivery names without replacing what it carries?

## Decision Drivers

- A handler judges the message a peer sent, so it must read that message, not the receiver's record of the same ids.
- A bare reference names an object and carries nothing else, so reading the held object for it is correct.
- A typed reference names an object of a stated type, so the held object stands in only when it is of that type (MV-10-011).
- A guard that compares a claim with the receiver's record is a trust decision, and it belongs in the guard, where it is explicit (HP-08-006).
- Nothing from a received inline object is written at receipt or on replay (IO-03-004, CLP-10-038).

## Considered Options

- Route the parsed activity, with references resolved in place and inline objects kept as sent.
- Keep the scratch-store rebuild, and add a per-pattern exception that routes the carried copy.
- Keep the scratch-store rebuild, but stop its reads from going through to the receiver's store.

## Decision Outcome

Chosen option: "Route the parsed activity, with references resolved in place", because it is the only option in which every handler reads the message its sender sent.

1. **The parsed activity is the routed activity.**
   Ingress routes the activity the parser yields, with each inline object exactly as sent.
   No step replaces an inline object with an object the receiver holds.
2. **Rehydration resolves references only.**
   A bare id is resolved from the receiver's store.
   A typed reference in an `object` slot is resolved only to a held object of the type it names, and otherwise it goes on as its bare id (MV-10-011).
   A typed reference in any other slot stays as it arrived.
   A reference that carries a preview, and a case reference, stay as they arrived (ADR-0205, ADR-0165).
   An inline object whose `type` the wire vocabulary does not name stays as sent, so a pattern that asks for a type does not match it (VM-06-013).
3. **A guard that needs the receiver's record reads it by id.**
   A guard that compares a claim with what the receiver holds reads the stored record explicitly.
   It does not rely on the routed activity already being the stored copy.
4. **A deferred activity is replayed by parsing its sealed body again.**
   The record that holds a deferred activity holds its sealed body (IO-03-009).
   The replay parses that body and resolves its references, as a first delivery is resolved.
   No store holds any part of it, so no replay merges it with stored records.

### Consequences

- Good, because a handler reads the carried copy, so a status, a type or a field the sender stated reaches it.
- Good, because ingress has one path for every activity type, so the special case for an inline `Add(CaseLedgerEntry)` goes.
- Good, because a deferred activity needs nothing but its body, so the record keeps no rows staged from it.
- Bad, because a guard that used to see the stored copy for free must read the record itself.
  The guards that compare a carried object with a stored one already read it by id.

## Validation

- `test/adapters/driving/fastapi/test_inbox_holding.py` asserts that a routed activity carries its inline object as sent when the receiver holds another copy under that id, and that the receiver's store holds nothing from it.
  The same file asserts that a deferred activity is held as its body alone and replays as it arrived.
- `test/adapters/driving/fastapi/test_received_routed_as_sent.py` drives the real inbox and asserts that the handler gets the carried copy, that a typed reference never routes as a held object of another type, and that an inline `target` of a type the wire does not name routes no actor-target pattern.
- `test/adapters/driving/fastapi/test_inbox_outcome_chain.py` drives an untrusted `Announce(VulnerabilityCase)` and the retired `Create`s through the real inbox and asserts their refusal.

## Pros and Cons of the Options

### Route the parsed activity, with references resolved in place

- Good, because what the sender said and what the receiver holds stay apart until a guard compares them.
- Neutral, because the parser already yields the most specific class for each inline object, so routing needs no store read to type it.

### Keep the rebuild and add a per-pattern exception

- Good, because the change is small.
- Bad, because each pattern that reads a carried field needs its own exception, and a missing one fails silently as an unknown activity.

### Keep the rebuild without the read-through

- Good, because inline objects would come back as sent.
- Bad, because the activity still goes through a store's write and read, which change its shape, and a scratch store is kept only to undo that change.

## More Information

- [ADR-0214](0214-how-a-received-message-is-checked-applied-and-kept.md) decides the received tree's stages and the one record a message is held in.
- [ADR-0198](0198-an-object-slot-holds-a-whole-object-a-typed-reference-or-a-uri.md) decides what an object slot holds.

Generated spec requirements: IO-03-004 (rationale), IO-03-008, IO-03-009.
