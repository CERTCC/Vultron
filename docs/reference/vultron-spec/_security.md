## 16. Security Considerations [N/I]

### 16.1 Trust Model

**Actor identity.** The protocol uses actor URIs as process identifiers. An
actor URI is the identity anchor for all messages sent by that actor, and for
the canonical case ledger if the actor holds the CASE_MANAGER role.
Actor URI equality is identity equality:

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("OID-01-010"))
```

The rule states identity, not trust.
Whether a message really comes from the actor that it names is the work of the signatures below.

**Verification.** An actor signs each activity that it sends with a `proof` inside the activity, in the FEP-8b32 `eddsa-jcs-2022` form (SIG-01-001, SIG-01-002).
A receiver refuses an activity whose `proof` is missing or does not verify (SIG-03-002).
The receiver gets the key from the actor profile of the author, and from no other source (SIG-02-001).

The `proof` stays in the activity when the CASE_MANAGER relays it or records it in the case ledger.
A replica can thus check who wrote each ledger entry that it applies (SIG-04-001, SIG-04-002).
An activity that embeds another act, such as an `Accept` of an `Invite`, carries that act exactly as its author sent it, with the author's own `proof`, or names the act by its id only (SIG-01-004).
The same rule holds for an object that another actor wrote, such as a reporter's report: the activity carries the object exactly as the signed act that carried it had it, or names it by its id only.
A receiver checks the `proof` of each embedded act against the key of the act's own author, and refuses the whole activity when one fails (SIG-03-006).
So a reply proves both sides of an exchange: what the other actor sent, and that the replier answered it.
HTTP Message Signatures on each delivery are not required; a production deployment can add them to authenticate the server that delivers a request.
The reference implementation signs each activity that it sends, and its inbox refuses an activity whose `proof` is missing or does not verify.

**Case bootstrap as the trust establishment mechanism.**
The `Create(VulnerabilityCase)` message that the report receiver sends to the reporter as itself is the trust root for a case ([§10.3 Case Bootstrap and the Trust Root](interactions.md#103-case-bootstrap-and-the-trust-root)).
Late joiners receive a case snapshot and prior ledger entries from the CASE_MANAGER.
A late joiner trusts the CASE_MANAGER's delivery because it trusts the invitation that named the CASE_MANAGER.
This chain is the minimal trust model; cryptographic ledger integrity (hash-chaining) provides tamper detection.

!!! info "See also"
    - [§4.1 Rules Under Any Coordination Model](layers.md#41-rules-under-any-coordination-model) (messages that arrive before their case)
    - [§5.3 Transport](layers.md#53-transport-ni) (addressing and channels)

### 16.2 Embargo Integrity

**Protocol adherence.** An active embargo is an agreement, not a technical
enforcement. The protocol provides the signaling infrastructure — Participant Embargo Consent (PEC) state
tracks which participants have consented, [§9.5 Embargo Traffic Reaches Non-Signatories](tracking-models.md#95-embargo-traffic-reaches-non-signatories) ensures all participants receive
meta-protocol messages — but it cannot prevent a participant from disclosing
outside the protocol.

**Defection.** If a participant discloses publicly while an embargo is `ACTIVE`,
the `CP` (public awareness) message will trigger the embargo teardown cascade
([§11.3 Status Adoption: One Authorization Gate](interactions.md#113-status-adoption-one-authorization-gate)). The teardown is a state machine consequence, not a penalty mechanism.
The protocol has no built-in penalty for defection; enforcement is an
out-of-band organizational matter.

**Confidentiality gate.** Sensitive case content is gated on embargo consent ([§9.7 Gating Full Case Delivery](tracking-models.md#97-gating-full-case-delivery)).
While an embargo is in force, a participant that is not a signatory to it, because its consent row for that embargo is not `AGREED`, does not receive full case details.
This is the primary technical lever the protocol provides against inadvertent over-disclosure to non-consenting parties.

### 16.3 Replay and Idempotency

**Message deduplication.** Each ActivityStreams Activity carries a unique `id`, so a receiver can recognize a message it has already processed.
Duplicate delivery does not change state.

**Ledger idempotency.** The canonical case ledger is append-only and hash-chained.
A re-delivered `Add(CaseLedgerEntry)` adds no second entry, and replaying entries a receiver already holds changes nothing.
The ledger NAK path (`Reject(CaseLedgerEntry)`) and gap-fill replay provide recovery from missed entries.
A participant's `Read(<case>/ledger)` position statement recovers a missed last entry, which no later entry exposes as a gap; the CASE_MANAGER answers it only from an active participant ([SYNC-17-002](requirements/ledger-replication.md#sync-17-002)).
The one exception is the resend of the Invites a participant still on the roster owes an answer to: an Invite carries no withheld case content, so an inert participant is resent its Invites too ([SYNC-20-001](requirements/ledger-replication.md#sync-20-001)).

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("ID-01-001", "SYNC-03-003", "SYNC-08-003"))
```

### 16.4 Confidentiality

**In-transit protection.** The protocol does not currently mandate a specific
in-transit encryption mechanism. Transport Layer Security (TLS) is the expected transport protection for
HTTP delivery. A future version of this specification is expected to require TLS.

**Key management.** Each actor generates its own unique asymmetric key pair when its identity is first provisioned.
It publishes the public key in its actor profile and stores the private key securely.
The key pair lasts for the lifetime of the actor identity: the actor reuses it after a process restart and does not generate a new one.
A private key never appears in a log or an API response.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("ENC-01-001", "ENC-01-002", "ENC-01-004", "ENC-01-005", "ENC-01-006", "ENC-01-007"))
```

The rows on key generation, storage and persistence apply to a production deployment (ENC-01-001, ENC-01-004, ENC-01-005, ENC-01-006).
The reference implementation is a prototype: it publishes each actor's key and keeps private keys out of logs and API responses (ENC-01-002, ENC-01-007).
It does not yet generate, store or persist a key pair: it computes each actor's key pair from a seed tied to the actor id, which makes no security claim ([#1184](https://github.com/CERTCC/Vultron/issues/1184)).
[Known Gaps](known-gaps.md) lists the key management requirements that it does not yet meet.

**Per-message encryption.** A case participant can encrypt the messages it sends to the CASE_MANAGER.
The CASE_MANAGER is expected to encrypt each message that it sends to a case participant individually.
An encrypted message is encrypted to an encryption key that the recipient publishes in its actor profile.
This version does not choose an encryption scheme, so until a scheme is standardized the choice is implementation-defined.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("ENC-02-001", "ENC-02-002"))
```

The reference implementation does not encrypt messages yet ([#5388](https://github.com/CERTCC/Vultron/issues/5388)).

**Confidentiality from the CASE_MANAGER.** Content-level encryption that protects case details from the CASE_MANAGER itself, or that supports future multi-party computation, is not specified by this version.
The CASE_MANAGER can read all case content that it receives, so that content is accessible to whoever operates the CASE_MANAGER.

**Scope.** This section covers the security requirements of the protocol as specified, including the key management and per-message encryption requirements above.
Operational security practice beyond those requirements is out of scope.
Examples are the means a deployment uses to protect stored keys, key backup and recovery, access control, and incident response for actor compromise.

---
