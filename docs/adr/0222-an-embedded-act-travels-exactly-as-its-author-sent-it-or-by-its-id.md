---
status: accepted-provisional
date: 2026-11-30
created: 2026-11-30
updated: 2026-12-02
revision: 2
status_override: >-
  The maintainer decided on 2026-12-02, in PR #6840 before this ADR was released,
  that it is rewritten in place to cover embedded objects as well as acts.
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; FEP-8b32 (Object Integrity Proofs); ADR-0164; ADR-0149;
  specs/signing.yaml SIG-01, SIG-03, SIG-04; specs/datalayer.yaml DL-06-004;
  issues #6830, #6819, #6510
informed: []
stakeholder_type: [project-contributor]
---

# An Embedded Act Travels Exactly as Its Author Sent It, or by Its Id

## Context and Problem Statement

Many activities carry another act inside them.
An `Accept` carries the `Invite` it accepts, an `Announce` carries the act the CASE_MANAGER admitted, a refusal notice carries the refused act, and a ledger entry's `payloadSnapshot` carries the act the entry records.
The protocol asserts "I accepted the thing that you offered", and both halves of that sentence must be provable.

ADR-0164 puts a `proof` inside every activity an actor sends, and a proof covers the exact JSON as sent (SIG-01-003).
A parsed copy has no `proof`, and a re-serialized parsed or stored copy is a different JSON text: a dropped key, a default or an alias change breaks the author's proof even when one is added back.
So an embedded copy rebuilt from what the sender parsed or stored proves only that the outer sender sent *something*.
A forged embedded act, signed only by the outer sender, cannot be told from the real one.

Activities also carry objects that other actors wrote, such as a reporter's report or a proposer's case proposal.
A copy rebuilt from the parsed or stored object is the relaying actor's version of it, not its author's.

Only the ledger's `payloadSnapshot` had a rule (SIG-04-001, SIG-04-002).
Which JSON may an activity embed when it carries another actor's act or object, and what does a receiver check?

## Decision Drivers

- A reply must prove both sides of an exchange: that the other actor sent exactly this act, and that the replier answered it.
- The rule must hold for every activity that embeds another actor's act or object, not only for `Accept(Invite)` or the ledger.
- Objects must be verifiable outside the activities that carry them, and activities must be verifiable too.
- Embedding must be rehydration (parse what was stored, compute nothing) or a reference, never reconstruction (derived data).
- A receiver must be able to check an embedded act without trusting the actor that relayed it.

## Considered Options

- Embed a fresh serialization of the sender's parsed or stored copy, and trust the outer proof.
- Embed the act exactly as its author sent it, its author's proof included, or name it by its id; verify every embedded proof on receipt.
- Embed only ids, always.

## Decision Outcome

Chosen option: "embed the act exactly as its author sent it, or by its id; verify every embedded proof on receipt", because only the author's own proof on the exact JSON shows what the author said, and it keeps one rule for every activity that embeds another act.

- **As sent, or by id.**
  An activity that embeds another act carries the JSON its author sent, proof included, or only the act's id.
  For a received act that JSON is the body the receiver holds as received (ADR-0149).
  For an act the sender wrote itself it is the body its own outbox sealed, its own proof included.
  An embedded act is never a serialization of a parsed or stored copy.
- **Objects too.**
  An object another actor wrote is embedded exactly as it sat in the signed act that carried it, or by its id.
  It is never rebuilt from a parsed or stored copy.
  An object carries its author's own proof as an activity does ("signed activity with embedded signed object", FEP-8b32).
  Signing objects and verifying their proofs come with #6843.
  Until then, such an object is covered by the proof of the act it travels in, or it is sent by id.
- **One way to embed.**
  The activity factories take the act or object they embed through one shared helper, which yields the exact JSON as sent.
  No factory keeps a way of its own.
- **Verify every embedded proof.**
  A receiver verifies the proof of every act embedded in a delivery, at any depth, by the key of that act's own `actor`.
  It refuses the whole delivery when an embedded proof fails, or when an embedded copy of another actor's act carries no proof.
  An embedded act of the actor whose proof already covers it needs no proof of its own, since the covering proof shows that actor wrote it.
  A bare id is not refused: the receiver resolves it from a record it holds or by fetching it from its origin.
- **The ledger rule is a case of this one.**
  A ledger entry's `payloadSnapshot` is an embedded act, kept as received (SIG-04-001).
  It still needs a proof of its own whoever wrote it (SIG-04-002).

This decision changes which JSON is embedded and which proofs are verified.
It does not change the proof form, the seeded keys or key discovery (ADR-0164), and production key handling stays with #1184.

### Consequences

- Good, because a receiver of `Accept(Invite)` can check that the Owner sent exactly that `Invite` and that the invitee accepted it.
- Good, because a relayed act keeps its author's proof through any number of relays.
- Good, because another actor's object reaches each receiver as its author wrote it, ready for that author's own proof (#6843).
- Good, because a forged embedded act is refused at the inbox, before anything is parsed or stored.
- Bad, because a receiver fetches one more author profile for each embedded act of another actor.
- Bad, because a test that delivers an activity embedding another actor's act must sign the embedded act as its author would.

## Validation

`test/adapters/driving/fastapi/test_embedded_act_proofs.py` sends a forged `Accept(Invite)` whose embedded `Invite` is signed only by the invitee and checks that the inbox refuses it.
`test/architecture/test_embedded_acts_as_sent.py` builds every embedding factory from a received, signed act and checks that its embedded act is the received JSON, proof included.

## Pros and Cons of the Options

### Embed a fresh serialization and trust the outer proof

- Good, because a sender needs no record of what it received or sent.
- Bad, because the outer proof shows only that the outer sender sent the copy, not that its author wrote it.
- Bad, because a serialization differs from what was sent, so no author's proof can cover it.

### Embed as sent, or by id, and verify every embedded proof

- Good, because every embedded act proves its own author.
- Good, because the receiver can always tell a genuine embedded act from a forged one.
- Bad, because the sender must keep the exact JSON of every act it may later embed, and of the act that carried every object it may later embed.

### Embed only ids, always

- Good, because nothing embedded can be forged.
- Bad, because the Actor Knowledge Model asks a reply to carry the act it answers inline (DL-06-004), and a receiver may not hold it.
- Bad, because a replica would have to fetch every relayed act from its author.

## More Information

Generated spec requirements: SIG-01-004 and SIG-03-006 in `specs/signing.yaml`.
Vocabulary: rehydration parses what was stored and computes nothing, retrieval fetches from the origin, and reconstruction derives data, which is the defect this decision rules out.
