!!! warning "Open question: what does a deployment sign and encrypt?"

    The prototype signs each activity that it sends and verifies the proof on each activity that it receives, but it does not encrypt its messages.
    Activities move as plaintext AS2 JSON on HTTP.
    The adapter for signed remote delivery is a stub (OX-10).
    The prototype is a demonstration of coordination logic, not a service for deployment.
    Concern [#509](https://github.com/CERTCC/Vultron/issues/509) records that HTTP-level authentication of who makes each inbox or outbox request is still open; the object proofs below do not resolve it.

    Encryption has a design.
    `specs/encryption.yaml` (ENC-01 through ENC-03) gives each actor a key pair.
    It publishes the public key in the actor profile.
    It also puts decryption in the inbox handler, before semantic extraction.
    Each handler thus continues to receive typed and validated activities.

    Most requirements in that file have `scope: production`.
    These requirements apply to a deployment, and the prototype is not a deployment.
    Two requirements also apply to the prototype.
    ENC-01-002 publishes the public key in the actor profile, and ENC-01-007 keeps each private key out of logs and out of the responses that the actor sends on HTTP.

    Signing has a design.
    The prototype has the module that makes and checks proofs, and each actor profile publishes its public key as a `Multikey` under `assertionMethod`.
    The outbox of each actor signs each activity before it seals the body, so the delivered body and the ledger snapshot carry the same proof.
    Before it signs the activity, the outbox also signs each object that the actor wrote, so a receiver can check the object outside the activity that carries it.
    The prototype can also find the key that a proof names.
    It always fetches the author's profile from the author's own URL, and it never reads a key from a stored copy or from an actor profile that a received activity embeds.
    The inbox of each actor verifies the proof on each activity before it parses the activity.
    It also checks the proof of each act and each object that a received activity embeds, such as the `Invite` inside an `Accept` or the report inside a case, against the key of the author that signed it ([ADR-0222](../../adr/0222-an-embedded-act-travels-exactly-as-its-author-sent-it-or-by-its-id.md)).
    An activity that embeds the act or the object of another actor carries it exactly as its author signed it, or names it by its id only.
    An act or object without its own proof is covered by the proof of the signed level around it, so it must be by the same author.
    `specs/signing.yaml` (SIG-01 through SIG-05) puts a proof inside each activity that an actor sends ([ADR-0164](../../adr/0164-actors-sign-content-with-object-level-proofs-from-seeded-keys.md)).
    The proof uses the FEP-8b32 `eddsa-jcs-2022` form.
    It thus stays in the activity when the CASE_MANAGER relays the activity or records it in the case ledger.

    A relayed activity carries two proofs.
    The inner proof comes from the Participant that originated the activity.
    The outer proof comes from the CASE_MANAGER that relayed it.
    A recipient can thus verify the source and the relay position independently.
    A reply works the same way: the proof of the replier covers the reply, and the proof of the original author stays on the act that the reply embeds.

    A receiver gets each key from the actor profile of the author, and it refuses an activity without a valid proof.
    The prototype calculates each key pair from a fixed seed, so its keys make no security claim.
    HTTP Message Signatures, which Request for Comments (RFC) 9421 defines, are work for a production deployment ([#1184](https://github.com/CERTCC/Vultron/issues/1184)).

    Three points are open.
    First, the project has not selected the requirements that apply to a deployment that claims Vultron conformance.
    Second, per-recipient encryption (ENC-02-002) can be sufficient for a case that has many Participants, or a multi-recipient envelope format can be necessary.
    Third, key material applies to an actor identity, not to a case.
    The quantity of cases that one CASE_MANAGER actor holds thus sets the separation between the keys of those cases.
    Epic [#1156](https://github.com/CERTCC/Vultron/issues/1156) records this work, and the actor identity model is open ([#2841](https://github.com/CERTCC/Vultron/issues/2841)).
