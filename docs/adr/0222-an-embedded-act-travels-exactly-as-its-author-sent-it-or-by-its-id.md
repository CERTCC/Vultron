---
status: accepted-provisional
date: 2026-11-30
created: 2026-11-30
updated: 2026-12-07
revision: 3
status_override: >-
  The maintainer decided on 2026-12-02, in PR #6840 before this ADR was released,
  that it is rewritten in place to cover embedded objects as well as acts, and
  answered #6843's questions on 2026-12-03: who signs an object and each of its
  versions, how a composite carries other authors' objects, and that a carried-object
  index (not a store of copied bytes) records where each signed version is held. The
  maintainer approves this rewrite at review.
  The maintainer approved revision 3 on 2026-12-07, in the #6510 epic run, after the crypto review the ADR-0164 carve-out requires.
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; FEP-8b32 (Object Integrity Proofs); ADR-0164; ADR-0149;
  ADR-0146; ADR-0175; specs/signing.yaml SIG-01, SIG-03, SIG-04; specs/datalayer.yaml
  DL-06-004; issues #6830, #6843, #6819, #6510
informed: []
stakeholder_type: [project-contributor]
---

# An Embedded Act or Object Travels Exactly as Its Author Signed It, or by Its Id

## Context and Problem Statement

Many activities carry another act inside them.
An `Accept` carries the `Invite` it accepts, an `Announce` carries the act the CASE_MANAGER admitted, a refusal notice carries the refused act, and a ledger entry's `payloadSnapshot` carries the act the entry records.
The protocol asserts "I accepted the thing that you offered", and both halves of that sentence must be provable.

ADR-0164 puts a `proof` inside every activity an actor sends, and a proof covers the exact JSON as sent (SIG-01-003).
A parsed copy has no `proof`, and a re-serialized parsed or stored copy is a different JSON text: a dropped key, a default or an alias change breaks the author's proof even when one is added back.
So an embedded copy rebuilt from what the sender parsed or stored proves only that the outer sender sent *something*.
A forged embedded act, signed only by the outer sender, cannot be told from the real one.

Activities also carry objects that other actors wrote, such as a reporter's report inside a case snapshot.
A copy rebuilt from the parsed or stored object is the relaying actor's version of it, not its author's.
And an object that is covered only by the proof of the act that first carried it proves nothing once it is lifted out of that act.

Only the ledger's `payloadSnapshot` had a rule (SIG-04-001, SIG-04-002).
Three questions are open.
Which JSON may an activity embed when it carries another actor's act or object?
Who signs an object, and who signs each new version of it?
What does a receiver check?

## Decision Drivers

- A reply must prove both sides of an exchange: that the other actor sent exactly this act, and that the replier answered it.
- The rule must hold for every activity that embeds another actor's act or object, not only for `Accept(Invite)` or the ledger.
- Objects must be verifiable outside the activities that carry them, and activities must be verifiable too (FEP-8b32 "signed activity with embedded signed object").
- The signer of a proof must be the actor that wrote what it signs (FEP-8b32).
- Embedding must be rehydration (parse what was stored, compute nothing) or a reference.
  Reconstruction (derived data) is never allowed.
- A receiver must be able to check an embedded act or object without trusting the actor that relayed it.

## Considered Options

- Embed a fresh serialization of the sender's parsed or stored copy, and trust the outer proof.
- Embed the act or object exactly as its author signed it, its author's proof included, or name it by its id; verify every embedded proof on receipt.
- Embed only ids, always.

## Decision Outcome

Chosen option: "embed the act or object exactly as its author signed it, or by its id; verify every embedded proof on receipt".
Only the author's own proof on the exact JSON shows what the author said.
This option also keeps one rule for every activity that embeds another actor's act or object.

- **Each signed level is vouched for by its own signer.**
  An act or object that carries a proof is vouched for by the actor whose key its proof names.
  For an act, that is its `actor` (SIG-05-005).
  For an object, that is the actor whose profile lists the key.
  An act or object that carries no proof is vouched for by the nearest signed level around it.
  So when Alice invites Bob to an embargo Alice wrote and did not sign, Alice's proof on the `Invite` shows Alice wrote both.
  When Alice invites Bob to Carl's embargo, Carl's proof on the embargo and Alice's on the `Invite` say so.
- **Who an object's author is.**
  On a report, a note and a case proposal, `attributedTo` names the actor that wrote the object.
  On these types the signer must be that `attributedTo`, which names one author by id.
  Such an object stays an object when it also names an `actor`, so its author is always its `attributedTo`.
  On other types `attributedTo` names a subject, such as a participant record's participant, a consent row's participant or a case's Case Owner.
  Such a record is signed by the actor that writes it, such as the CASE_MANAGER for a participant record.
  Each field keeps its meaning.
- **As signed, or by id.**
  An activity that embeds another actor's act or object carries the JSON its author signed, proof included, or only its id.
  For a received act, that JSON is the body the receiver holds as received (ADR-0149).
  For an act the sender wrote itself, it is the body its own outbox sealed, its own proof included.
- **Every object carries its author's proof.**
  Before an actor's outbox signs an activity, it signs each object at the activity's own level that the actor wrote.
  So each object can be lifted out and checked on its own.
  An object inside a signed object of the same author is vouched for by that object's proof.
  A receiver also accepts an unsigned object of the signer of the level around it, because that level's proof vouches for it (SIG-03-006).
- **Versions.**
  A new version of an object is signed by the actor that wrote it, the owner or the updater.
  For example, the Case Owner signs the embargo it activates, and the CASE_MANAGER signs the item it revised.
  A CASE_MANAGER that copies another actor's parameters makes its own new object, signed by itself.
  That object is never presented as the original author's.
  As an alternative, the CASE_MANAGER sends a new act that names the original by id.
- **Composites.**
  A case, or a case snapshot, carries its sub-objects inline (AKM-02-004, CBT-01-007).
  Each sub-object another actor wrote carries that author's proof.
  A sub-object whose author is the case's signer may travel unsigned inside the case.
- **Derived objects.**
  An object the CASE_MANAGER derives, such as a stub or a projection, is its own and is signed by itself.
  It is never shaped as another author's object.
- **Actor profiles.**
  An inline profile of another actor is the sender's assertion, vouched for by the sender's proof.
  A verifier takes keys only from the profile at the actor's own URL (SIG-02-003, SIG-02-004).
- **Where the signed bytes live.**
  The exact signed bytes of each version stay where they already are: in the received record's body (ADR-0149) or the outbox's sealed body.
  A carried-object index has one row for each version of a report, a note or a case proposal that its author signed.
  The row names the message whose body carries that version, the kind of record that holds the body, and the version's slot in that body.
  The maintainer approved this persistence addition on 2026-12-03.
  A version is the digest of the object's fields, so a new version gets its own row.
  The store writes each row in the same transaction as the body's first save (ADR-0146).
  The first message that carries a version keeps its row while it holds its body.
  When a refused delivery keeps only a receipt stub, the next message that carries the version takes the row.
  The outbox's finder reads the rows, and the shared embed helper reads the object from the body at that slot.
  The embed helper uses a copy only if it is the same version and its author's proof is on it.
  The object models stay as they are.
- **One way to embed.**
  The activity factories take the act or object they embed through one shared helper, which yields the exact JSON as signed.
  Every factory embeds through it.
- **Verify every embedded proof.**
  A receiver verifies the proof of every act and object embedded in a delivery, at any depth, by the key of its own signer.
  It refuses the whole delivery when an embedded proof fails, when an object's proof is by another actor than the author it names, or when an embedded act or object another actor wrote carries no proof.
  A bare id is accepted.
  The receiver resolves it from a record it holds or by fetching it from its origin.
- **The ledger rule is a case of this one.**
  A ledger entry's `payloadSnapshot` is an embedded act, kept as received (SIG-04-001).
  It still needs a proof of its own whoever wrote it (SIG-04-002).

This decision changes which JSON is embedded and signed, and which proofs are verified.
The proof form, the seeded keys and key discovery stay as ADR-0164 sets them.
Production key handling stays with #1184.

### Consequences

- Good, because a receiver of `Accept(Invite)` can check that the Owner sent exactly that `Invite` and that the invitee accepted it.
- Good, because a relayed act or object keeps its author's proof through any number of relays.
- Good, because a reporter's report inside a CASE_MANAGER's case snapshot verifies against the reporter's key, and a forged copy is refused.
- Good, because a forged embedded act or object is refused at the inbox, before anything is parsed or stored.
- Bad, because a receiver fetches one more author profile for each embedded act or object of another actor.
- Bad, because a test that delivers an activity embedding another actor's act or object must sign it as its author would.
- Bad, because a store saved before the carried-object index has no rows, so the other authors' objects it holds go out unsigned and are refused.
  Such a store is recreated (ADR-0175).

## Validation

`test/adapters/driving/fastapi/test_embedded_act_proofs.py` sends a forged `Accept(Invite)` whose embedded `Invite` is signed only by the invitee, and a case snapshot whose report is forged, and checks that the inbox refuses each.
`test/architecture/test_embedded_acts_as_sent.py` builds every embedding factory from a received, signed act and checks that its embedded act or object is the received JSON, proof included.
`test/adapters/driven/trigger_activity_adapter/test_objects_as_carried.py` checks that a CASE_MANAGER's case snapshot carries the reporter's report as the reporter signed it, and that the index finds only a copy its author signed.
The trigger adapter's sealed-body audit checks that every body it seals carries each other author's object with that author's proof.

## Pros and Cons of the Options

### Embed a fresh serialization and trust the outer proof

- Good, because a sender needs no record of what it received or sent.
- Bad, because the outer proof shows only that the outer sender sent the copy, not that its author wrote it.
- Bad, because a serialization differs from what was sent, so no author's proof can cover it.

### Embed as signed, or by id, and verify every embedded proof

- Good, because every embedded act and object proves its own author.
- Good, because the receiver can always tell a genuine embedded act or object from a forged one.
- Bad, because the sender must keep the exact JSON of every act it may later embed, and must index where each signed object version it may later embed is held.

### Embed only ids, always

- Good, because nothing embedded can be forged.
- Bad, because the Actor Knowledge Model asks a reply to carry the act it answers inline (DL-06-004), and a receiver may not hold it.
- Bad, because a replica would have to fetch every relayed act and every case sub-object from its author.

## More Information

Generated spec requirements: SIG-01-004, SIG-01-005, SIG-01-006 and SIG-03-006 in `specs/signing.yaml`.
Vocabulary: rehydration parses what was stored and computes nothing, retrieval fetches from the origin, and reconstruction derives data, which is the defect this decision rules out.
