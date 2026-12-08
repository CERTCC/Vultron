---
title: "Draft: Vultron Ledger Replication Specification"
version: "2026.08.26"
status: draft
description: >
  External-facing companion document specifying the ledger replication
  mechanics for the Vultron protocol: hash-chaining, gap detection and
  recovery, ordering guarantees, and the single-hub / single-writer +
  fan-out model. Normative requirements are grounded in
  specs/sync-ledger-replication.yaml (SYNC-01 through SYNC-15).
stakeholder_type: [platform-developer]
level: 400
page_type: reference
subject: protocol
---

# Draft: Vultron Ledger Replication Specification

!!! warning "Working Draft — not ready for external circulation"
    This document is under active development. Requirements marked [N] are
    normative; text marked [I] is informative. Where this document and the
    implementation disagree, the implementation is currently authoritative.

---

## Abstract

Vultron is a federated, log-centric protocol for coordinated vulnerability
disclosure. Every shared case is backed by an append-only, hash-chained
canonical ledger owned by one authoritative CASE_MANAGER. This document
specifies the mechanics by which that ledger is maintained and replicated to
all Participant Actors: the hash-chain construction, replication transport,
conflict handling, gap detection and recovery, ordering guarantees, and the
normative single-hub / single-writer + fan-out architecture.

These mechanics are scoped to a companion document by design. The
[Vultron Protocol Specification](vultron-spec/index.md) states the
normative obligation — Case Hosting capability set implementations MUST replicate
the canonical ledger via `Add(CaseLedgerEntry)` — and delegates the
mechanical specification to this document. See ADR-0077 for the rationale
behind that boundary.

---

## 1. Introduction [I]

### 1.1 Scope

This document specifies the ledger replication sub-protocol of Vultron. It
covers:

- **Hash-chain construction** — the append-only, content-addressed structure
  that gives each log entry a unique, verifiable identity and links it to its
  predecessor.
- **Replication transport** — how the CASE_MANAGER delivers entries to
  Participant Actors via `Add(CaseLedgerEntry)` activities.
- **Conflict handling and recovery** — the reject-and-replay protocol that
  re-synchronises a diverged replica.
- **Gap detection and ordering guarantees** — the receiver-side holding area
  that makes convergence independent of delivery order.
- **Commit discipline** — the invariant that external messages are emitted
  only after a ledger entry is committed.
- **Normative replication architecture** — the single-hub / single-writer +
  fan-out model as the baseline.

Distributed consensus for multi-node Case Actor clusters (a future extension)
is out of scope for this version of the document.

### 1.2 Relationship to Other Documents

| Document | Role |
|---|---|
| [Vultron Protocol Specification](vultron-spec/index.md) | Parent specification; states the normative obligation to replicate and delegates mechanics here |
| `specs/sync-ledger-replication.yaml` | Internal normative requirements source (SYNC-01 through SYNC-15); every requirement in this document is traceable to a SYNC spec ID |
| `notes/sync-ledger-replication.md` | Design rationale, implementation notes, and the internal architecture reference |
| `docs/adr/0077-ledger-replication-companion-spec.md` | Records the decision to scope mechanics to this companion document and the rationale for the normative replication model |

### 1.3 Document Conventions

Key words in this document (MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT,
SHOULD, SHOULD NOT, RECOMMENDED, MAY, OPTIONAL) are to be interpreted as
described in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) and
[RFC 8174](https://www.rfc-editor.org/rfc/rfc8174).

Normative requirements are indexed to their source SYNC spec IDs in
[§12 (Normative Requirements Reference)](#12-normative-requirements-reference).

---

## 2. Normative Architecture: Single-Hub Fan-Out [N]

### 2.1 The Single-Writer Model

**The normative replication model for Vultron is single-hub / single-writer + fan-out.** One CASE_MANAGER holds exclusive write authority over the canonical case ledger. It is the sole authorised source of `CaseLedgerEntry` records for its cases. All Participant Actors receive ledger entries from the CASE_MANAGER; they do not write to it. (SYNC-01-004, SYNC-13-005)

This model is a degenerate single-node Raft cluster. The CASE_MANAGER is
permanently the leader; no leader election is required or performed in
single-node deployments. In single-node deployments the CASE_MANAGER MUST be
treated as the permanent replication leader with exclusive write authority.
(SYNC-06-003)

Distributed consensus across multiple Case Actor instances (for
high-availability write authority) is a planned future extension and is
outside the scope of this version of the specification. (SYNC-06-004)

### 2.2 Write-Ownership Boundary

The write-ownership boundary is not merely a design preference — it is the
foundation on which idempotency guarantees rest. The presence of a
`CaseLedgerEntry` in a participant's local store is defined to mean "this
participant's core has committed the entry and applied its effects." That
semantic only holds if no other code path — adapter, wire parser, ingress
handler — ever writes a `CaseLedgerEntry` to the DataLayer. (SYNC-13-001)

Adapter, wire, transport, and message-parsing code MUST NOT create, save, or
otherwise persist a `CaseLedgerEntry` to the DataLayer. Ingress code delivers
the message; it does not write the ledger. (SYNC-13-002)

Participants MUST obtain replica `CaseLedgerEntry` records solely via the
`Add(CaseLedgerEntry)` receive behavior, which applies domain effects
before persisting. (SYNC-13-006)

---

## 3. The Append-Only Hash Chain [N]

### 3.1 Log Structure

The canonical case ledger is append-only. (SYNC-01-001)

Each log entry MUST carry:

- A **monotonically increasing index** (`log_index`) scoped to its case, with
  no gaps or duplicates. (SYNC-01-002)
- A **content hash** (`entry_hash`) — a cryptographic hash of the entry's own
  content. (SYNC-01-003)
- A **predecessor hash** (`prev_log_hash`) — the `entry_hash` of the
  immediately preceding entry. (SYNC-01-007)

The predecessor hash of the first entry (the genesis entry) is derived
deterministically from the `VulnerabilityCase` object at creation time. This
genesis hash anchors the chain; a participant that has seeded the case can
reconstruct the genesis hash without receiving the genesis entry first.

These three fields form a forward-linked hash chain (Merkle chain style). Any
modification to a committed entry breaks the chain from that point forward,
making tampering detectable during replication. (SYNC-00-006)

### 3.2 Immutability

Log entries are immutable once committed. (SYNC-00-005,
SYNC-08-001)

### 3.3 Canonical Serialization

A canonical serialization form — specifying deterministic key ordering, explicit field inclusion/exclusion, and no optional whitespace — MUST be established before cryptographic signatures are added to log entries.
Changing the serialization after entries are signed would invalidate existing hash chains.

[RFC 8785 — JSON Canonicalization Scheme (JCS)](https://www.rfc-editor.org/rfc/rfc8785) fixes the byte form: a log entry's hash is computed over the JCS serialization of the fields SYNC-01-003 covers (SYNC-01-008).

The hash-chain entry format MUST be designed to be forward-compatible with a
future Merkle Tree implementation; the hash-chain fields (`entry_hash`,
`prev_log_hash`, `log_index`) serve as the leaf-node structure. (SYNC-01-005)

### 3.4 System Invariants for the Hash Chain

The following invariants MUST hold under normal operation and partial failure:

1. **Append-only integrity** — log entries MUST be immutable once committed
   and MUST be uniquely identified by their content hash. (SYNC-08-001, SYNC-08-006)
2. **Deterministic projection** — given an identical canonical recorded log
   prefix, all compliant implementations MUST derive identical state.
   (SYNC-08-002)
3. **Idempotent replay** — reprocessing any canonical log prefix, including
   duplicates, MUST NOT change the resulting state. (SYNC-08-003)

---

## 4. Replication Transport [N]

### 4.1 Wire Envelope

Log replication between the CASE_MANAGER and Participant Actors MUST use
ActivityStreams `Add` activities as the transport envelope.
Specifically, each replicated entry is delivered as
`Add(CaseLedgerEntry)`. (SYNC-02-001)

Each `Add(CaseLedgerEntry)` activity:

- MUST carry the `CaseLedgerEntry` itself as its `object`, inline or by reference, with every field the recipient needs to validate the hash chain (`prev_log_hash`, `entry_hash`). (SYNC-02-004)
  The reference implementation embeds the full entry inline and never sends a URI-only reference (SYNC-02-005); that is a shortcut of the prototype, not a protocol rule.
- MUST identify the sender, the target recipient, the log entry hash, and the
  predecessor hash. (SYNC-02-002)

### 4.2 Replication Origin

Replication MUST originate from the replication leader — the actor holding
the `CASE_MANAGER` role — and MUST be sent to each Participant Actor
individually, not broadcast. (SYNC-02-003)

### 4.3 Semantic Routing on First Delivery

A receiver MUST treat an inbound `Add(CaseLedgerEntry)` as the announcement of a ledger entry on first delivery, without needing any stored record of the entry (SYNC-13-004).
The reference implementation resolves the log-entry semantic from the typed inline object obtained during parsing, without a DataLayer round-trip (SYNC-13-007).
Message ingress MUST NOT use the canonical ledger store as a scratch or lookup cache for routing, rehydration, or classification of an inbound announce. (SYNC-13-003)

---

## 5. Conflict Handling and Recovery [N]

### 5.1 Reject on Hash Mismatch

A receiver MUST reject a replication message whose predecessor hash
(`prev_log_hash`) does not match the receiver's current log tail hash.
The receiver sends `Reject(CaseLedgerEntry)` stating its ledger position, the last entry its case has incorporated, as its `ledgerPosition`; that position is the recovery signal. (SYNC-03-001, SYNC-08-005, SYNC-08-007, SYNC-18-001)
The `Reject` names in `inReplyTo` the inbound activity that prompted it: the `Add(CaseLedgerEntry)` it could not apply, or the `Announce(VulnerabilityCase)` whose copy is ahead of its chain. (RF-08-004)

Before that check, a receiver MUST recompute the entry's hash from its content and compare it with the stated `entry_hash`. (SYNC-03-006)
An entry that states no hash, or whose content does not reproduce it, MUST be refused and logged, and is not buffered, applied or stored.
It is not answered with `Reject(CaseLedgerEntry)`, because a replay would resend the same entry. (SYNC-03-012)
The receiver MUST instead send `Create(ProcessingFault)` with failure class `LedgerEntryRefused/HashMismatch` to the CASE_MANAGER, naming the refused `Add(CaseLedgerEntry)` by reference, and the fault's id is derived from that `Add` and the failure class. (SYNC-03-007, SYNC-03-013)
A CASE_MANAGER that receives that fault from an active participant of the case MUST NOT send anything because of it, not even a fresh case copy (§5.5), and MUST NOT record replication state for it, since a replay or a fresh copy would resend the same content. (SYNC-03-008)
From any other sender it MUST refuse the fault. (SYNC-03-014)

### 5.2 Sender Retry

On receiving a rejection, the sender MUST retry replication starting from the
entry following the last accepted hash reported by the receiver. (SYNC-03-002)

### 5.3 Idempotency

Replication MUST be idempotent. Repeated delivery of the same log entry MUST
NOT produce duplicate entries in the receiver's log. (SYNC-03-003)

When a participant receives a `CaseLedgerEntry` that is already present in its
local ledger, the participant MUST skip both domain effect application and
persistence — both were already performed on first delivery. (SYNC-12-003)

### 5.4 Reject/Replay Rate Bound

The reject-and-replay recovery path is susceptible to amplification.
A participant that cannot anchor its hash chain Rejects every entry replayed to it, and each Reject triggers a full-suffix replay, so the exchange can sustain itself.

The CASE_MANAGER SHOULD bound the rate at which it replays entries to a peer whose acknowledged replication position has not advanced. (SYNC-15-003)

The CASE_MANAGER MAY decline to answer a `Reject(CaseLedgerEntry)` with `last_accepted_hash=""` whose rejected entry was included in a replay from genesis it sent the same peer within a bounded interval.
Declining sends neither the case nor any entry. (SYNC-15-019)
Such a Reject asks for nothing that replay did not already send, and a host that handles queued Rejects late would otherwise send the whole ledger once per Reject.

A rate limit is never a stop.
Once a bounded interval has passed since an actor's rate limit last let through a replay, or a replay request, about the same case and position, that limit MUST let the next one through. (SYNC-15-018)
This keeps recovery possible for a participant whose replay was lost.

When the CASE_MANAGER does answer a genesis Reject with a replay, it MUST first send `Announce(VulnerabilityCase)` to the rejecting peer, so the peer can anchor its hash chain before the entries arrive. (SYNC-15-015)

How the CASE_MANAGER bounds the rate, and which records it keeps for that, are implementation choices, not protocol requirements.
The reference implementation records each peer's last non-empty replay position, time and count, doubles a short cooldown per replay from an unchanged position up to a ceiling, and declines a genesis Reject the last genesis replay already answered until that ceiling has passed.
`specs/sync-ledger-replication.yaml` carries those rules and their current values as `project` requirements.

### 5.5 Divergence Recovery

A participant can refuse an entry whose predecessor it already holds, because the entry's starting state does not match its case.
An entry whose content is invalid in itself takes its own fault instead: an impossible participant status takes `StatusAssertionRefused/ImpossibleState` (RSH-09-013), and an entry whose content does not reproduce its hash takes `LedgerEntryRefused/HashMismatch` (SYNC-03-007).
No replay fills that gap: the participant's case has diverged from the CASE_MANAGER's, and a replay resends the same refused entry.

- The participant MUST send `Create(ProcessingFault)` with failure class `LedgerEntryRefused/CaseDiverged` to the CASE_MANAGER, and MUST keep holding the refused entry. (SYNC-16-001, SYNC-16-009)
- The fault MUST NOT be committed to the case ledger by either side: it reports on replication, as `Reject(CaseLedgerEntry)` does. (SYNC-16-002)
- The CASE_MANAGER MUST answer the fault from an active participant with `Announce(VulnerabilityCase)` of its current case, and MUST refuse it from any other sender. (SYNC-16-003, SYNC-16-010, SYNC-16-011)
- The CASE_MANAGER MUST bound the rate at which it re-seeds a peer. (SYNC-16-004)

Each case stores its **ledger position**: the index and hash of the last entry its case file reflects, or index -1 and the genesis hash before any. (SYNC-16-005)
Committing or storing an entry moves the position to that entry in the same transaction, and a case copy carries its position on the wire. (SYNC-16-015, SYNC-16-016, SYNC-16-018)
The case is a projection of the ledger, so a participant's case never reflects an entry its chain does not store.
A participant compares a copy's position with its own chain, and with any copy it already holds. (SYNC-16-006, SYNC-16-020, SYNC-16-021, SYNC-16-022)

- If its chain is already past the position, or it already holds a copy past it, the copy is stale and the participant leaves its case unchanged.
- If it holds a different entry at the position's index, or holds a copy that names another, the chains conflict and the participant leaves its case unchanged.
- If its chain is at the copy's position, it adopts the copy as its case.
- Otherwise the copy is ahead of its chain.
  The participant holds it, as the `Announce(VulnerabilityCase)` that carried it, until its chain reaches the copy's position, and sends `Reject(CaseLedgerEntry)` with its own position to ask for the entries between them. (SYNC-16-007)
  It stores each entry at or before the copy's position, replayed or drained from its holding area, without applying it, and the entry that brings the chain to the copy's position adopts the copy. (SYNC-16-023)

Storing an entry the held copy reflects leaves the case's position where it is, because the case has not incorporated it; adopting the copy sets the position to the copy's. (SYNC-16-024)
A participant refuses an entry at the held copy's position whose hash differs from the one that position names, and logs the conflict as an error, because that entry belongs to a different chain from the copy. (SYNC-16-025, SYNC-16-026)
A participant first seeded from a copy does the same: it holds the copy, anchors its chain on the copy's genesis hash, and adopts the copy once its chain reaches it. (PCR-02-003, SYNC-16-023)

[I] In this implementation, the position travels as the `ledgerPosition` property of the case object, with `logIndex` and `entryHash` members.
A received case with no owner or no `ledgerPosition` is refused when it is parsed, so every copy a replica judges names a position.
The copy carries each participant and report as the CASE_MANAGER's store holds it when it sends the copy, because a replica that takes the copy replaces its own with them.
The CASE_MANAGER receives its own announcement as a participant and skips it, because its case is the copy's source.
A replica already past the position that holds a different entry at the position's index reports the conflict, not a stale copy, because the chains disagree.
The replica's own position is its chain's tail, and it holds one copy per case, the newer, so a copy older than the one it holds is stale too.
A copy at the held copy's position replaces it and asks again for the entries, under the same request, so a lost request is made again when the CASE_MANAGER sends its copy again.
A re-delivery of the same announcement is judged the same way: current while the replica is still at the copy's position, stale once its chain is past it.
A replica stores an entry the held copy reflects without applying it, but still stores each record the entry carries that the copy names by id only, such as a note, a case status or a proposed embargo.
The `Reject(CaseLedgerEntry)` names the last entry the replica's chain stores, and states as its `ledgerPosition` the last entry its case has incorporated, from which the CASE_MANAGER replays (SYNC-18-001).
A replica whose chain stores no entry has none to name, so it states its position instead, with `Read(<case>/ledger)` at `logIndex` -1 (§5.6); the CASE_MANAGER answers it by replaying every entry. (SYNC-16-027, SYNC-16-029)
A `Reject` that names no object is refused when it arrives. (SYNC-16-028)

A divergence fault for an entry the last re-seed already reflected, from a participant whose acknowledged position is at or past that re-seed's position, with a claimed `published` time after the time the participant claimed for that acknowledgement, means the CASE_MANAGER's case disagrees with its own ledger, and the CASE_MANAGER SHOULD log it as an error. (SYNC-16-008)
Without that acknowledgement the copy may have been lost or may still be in flight, so the CASE_MANAGER SHOULD log the fault below error and leave it to the rate-bounded re-seed. (SYNC-16-008)
A fault whose claimed `published` time is at or before the time the participant claimed for that acknowledgement was sent before the copy arrived and delivered late, so the CASE_MANAGER SHOULD log it below error too. (SYNC-16-008)
A tie counts as recovery because a participant may claim `published` at whole seconds, so a fault and the acknowledgement that follows it can share a second.
Both times are the participant's own claims, so they share its clock.

### 5.6 Position Statements

The reject-and-replay loop repairs a lost entry only when a later entry arrives with a gap.
When the last `Add(CaseLedgerEntry)` before a quiet period is lost, no later entry arrives, so the participant sends no `Reject` and stays behind.
A participant closes that gap by stating its position.

- A participant MAY send the case's CASE_MANAGER `Read(<case>/ledger)`, whose `object` is the case's ledger and whose `ledgerPosition` is the last entry it has applied. A participant that has applied no entry states `logIndex` -1 with the case's genesis hash, which asks for every entry. (SYNC-17-001)
- The CASE_MANAGER MUST act on a stated position only when the sender is an active participant; from any other sender it MUST record no replication state, send nothing and report `REFUSED`. The Invite resend of §5.7 is no answer to the position and runs apart from this check. (SYNC-17-002, SYNC-17-009)
- When it acts on a position its ledger holds, it MUST record the position's hash as the sender's acknowledged position. (SYNC-17-003)
- When that position is behind its ledger tail, it MUST send the sender every entry after it, in log order, as `Add(CaseLedgerEntry)`, under the replay rate bound of §5.4 and the outbox de-duplication; at the tail it MUST send nothing. (SYNC-17-004, SYNC-17-010)
- A position naming an entry its ledger does not hold, an index at which its entry has a different hash, or `logIndex` -1 with a hash other than the case's genesis hash, MUST be logged at WARNING, with no replication state recorded and nothing sent. (SYNC-17-005)
- The CASE_MANAGER MUST NOT commit a ledger entry for a `Read(<case>/ledger)` or its answer. (SYNC-17-006)
- Once an `Announce(VulnerabilityCase)` has seeded a participant's replica of a case it did not hold, the participant SHOULD send the case's CASE_MANAGER one `Read(<case>/ledger)` stating the position the seeded case is at. The replica stores no entry yet, but the seeded case reflects every entry up to that position, and the statement tells the CASE_MANAGER the replica is ready. (SYNC-17-008)

[I] In this implementation, the `Read`'s `object` is the `OrderedCollection` `<case>/ledger` given by its `id` and `type` alone, it names the case as its `context`, and it carries the position as its `ledgerPosition`, with `logIndex` and `entryHash` members.
The reference participant sends one for each case it holds after every restart, and on a configurable interval that is off by default (§10). (SYNC-17-007, SYNC-17-011)

### 5.7 Resending Unanswered Invites

An Invite can be lost before its addressee can answer it: one that reaches a joiner before its case copy is dropped when the pre-bootstrap queue's window ends, and any Invite can be lost in delivery.
A position statement tells the CASE_MANAGER the replica holds the case, which is when a resent Invite can be answered.

- When a participant on the roster that is not removed and not closed states a position the CASE_MANAGER's ledger holds, in `Read(<case>/ledger)` or as an activity's `ledgerPosition`, the CASE_MANAGER MUST resend each Invite that participant owes an answer to, whether the participant is active or inert. (SYNC-20-001)
- An Invite is owed while its answer can still count: an `Invite(EmbargoEvent)` for a proposed or active embargo whose consent row is `INVITED` and whose RSVP deadline has not passed, and the full-case Invite until the participant's reply is ledgered. Only the last Invite sent for an embargo is owed, and the Invite the stating activity answers is not. (SYNC-20-002)
- A resent Invite MUST be the activity as first sent, from its sealed body, with the same id, `ledgerPosition` and RSVP deadline. (SYNC-20-003)
- The CASE_MANAGER MUST NOT resend an Invite whose earlier send is still pending in its outbox. (SYNC-20-004)
- Each consecutive resend of one Invite to one participant MUST double the cooldown before the next, up to a fixed ceiling. (SYNC-20-005)
- A resend MUST NOT be ledgered and MUST NOT change the outcome of the activity that stated the position. (SYNC-20-007)
- The CASE_MANAGER MUST NOT resend an Invite to a sender off the roster, removed, or whose closure the case records. (SYNC-20-008)

---

## 6. Ordering Guarantees and Out-of-Order Delivery [N]

### 6.1 No Ordering Guarantee at the Transport Layer

`Add(CaseLedgerEntry)` activities are delivered over a transport with no
guaranteed ordering. A participant replica can therefore receive an entry
before its hash-chain predecessor has arrived. Dropping such an entry and
relying solely on the reject/replay round-trip does not converge under
adversarial reordering, because replay re-announces entries individually over
the same unordered transport.

### 6.2 Receiver-Side Holding Area

When a participant receives a valid `Add(CaseLedgerEntry)` whose `prev_log_hash` does not match its current chain tail, but whose `log_index` is strictly greater than `tail_index + 1` (a forward gap), the participant MUST NOT permanently discard the entry.
It MUST retain the `Add(CaseLedgerEntry)` that carried it, as the body that arrived, in a non-ledger holding area, keyed by the entry's `prev_log_hash`, pending arrival of its predecessor. (SYNC-14-001)
It MUST NOT retain the entry apart from that `Add`. (SYNC-14-010)

A forward-gap entry whose `Add` is held MUST still trigger resynchronization: the participant MUST send `Reject(CaseLedgerEntry)` stating its ledger tail as its `ledgerPosition`, so the CASE_MANAGER can replay entries that are genuinely lost (not merely reordered). (SYNC-14-002)

### 6.3 Drain on Predecessor Commit

After a participant commits a `CaseLedgerEntry`, it MUST drain the holding area.
For each newly committed tail, the participant MUST locate the held `Add` (if any) whose entry's `prev_log_hash` equals the new tail's `entry_hash`, apply and persist that entry via the same apply-then-persist path as in-order delivery, starting from the received `Add`, and repeat, cascading until no held `Add` extends the current tail. (SYNC-14-003, SYNC-14-008)

[I] In this implementation, each drained entry is its own inbox delivery.
When a commit makes a held entry appliable, the participant replays the `Add(CaseLedgerEntry)` it received for that entry through its own inbox, parsed again from the body held for it.
It never builds an `Add` of its own, so nothing is attributed to a sender that did not send it.
The participant does not apply the entry inside the delivery that made it appliable.
That delivery's commit replays the next `Add`, so the cascade follows from in-order delivery itself. (SYNC-14-009)

Draining a held entry MUST apply domain effects before persisting it. (SYNC-14-004)

The drain path MUST NOT re-apply effects for an entry already present in the
local ledger. (SYNC-14-007)

### 6.4 Holding Area Bounds

The out-of-order holding area MUST NOT be the canonical ledger: it MAY keep the held `Add` in the receiver's DataLayer only as records of its own kind, never as a `CaseLedgerEntry`. (SYNC-14-005, SYNC-14-011)
A held entry MUST NOT be persisted as a `CaseLedgerEntry` until it is drained (i.e. until its predecessor is present), so that presence of a `CaseLedgerEntry` in the DataLayer continues to mean "committed and effects applied." (SYNC-14-012, SYNC-13-001)

The holding area SHOULD be bounded in size per case. (SYNC-14-006)
When full it SHOULD evict the held `Add` whose entry is farthest ahead of the current gap (highest `log_index`), body and all, and log a warning, or decline to hold the new one when its entry is itself the farthest ahead.
Eviction is recoverable because the Reject required by §6.2 was already sent, so eviction MUST NOT be relied on to trigger recovery by itself. (SYNC-14-013, SYNC-14-014)

### 6.5 Monotonic Visibility

Participants MUST NOT regress their acknowledged log position. (SYNC-08-004)

### 6.6 Catch-Up Freshness Gate

After actor process restart or recovery, an actor with case state in scope
MUST re-establish case-ledger freshness with the CASE_MANAGER before taking new
protocol-significant case actions. (SYNC-10-001)

While catch-up freshness is not established, the actor MUST block or defer
new protocol-significant case actions and surface an explicit
stale-or-catching-up condition. (SYNC-10-002)

The catch-up gate MUST require a contiguous canonical log prefix from genesis
through the actor's currently acknowledged tip. Any gap in that prefix MUST
block protocol-significant case actions. (SYNC-10-004)

The catch-up gate MUST NOT require the actor's acknowledged tip to equal the
CASE_MANAGER's current ledger tip. Lagging behind the leader tip is permitted if
the actor's own acknowledged prefix is contiguous from genesis. (SYNC-10-005)

---

### 6.7 Eventual Consistency and Arrival-Order Independence

Eventual consistency is the ordering guarantee this protocol makes.
Every active participant's replica that receives the CASE_MANAGER's committed entries, in any order, MUST reach the CASE_MANAGER's case file through hash-chain apply and gap repair. (SYNC-19-002)
A message the CASE_MANAGER sends outside `Add(CaseLedgerEntry)` MUST NOT leave a replica in a final state that the entries it relates to do not determine. (SYNC-19-004)

A coordination decision MUST NOT depend on an arrival order that the ledger does not define.
The CASE_MANAGER's observation order is the case's causal order, so its ledger records the order in which it takes concurrent assertions from different senders.
Every other decision MUST be the same whatever order its messages arrive in.
That covers a participant's handling of a direct message and the entries it relates to.
It also covers the CASE_MANAGER's record of two assertions that one sender sent before the first was committed. (SYNC-19-001)

Per-recipient delivery order MUST NOT be a protocol guarantee.
An implementation MAY deliver in order per recipient as an optimization, but neither a sender nor a receiver may rely on it. (SYNC-19-007, SYNC-19-003, SYNC-19-005, SYNC-19-006)

## 7. Commit Discipline [N]

### 7.1 Commit Semantics

A log entry is committed when it has been durably written to the authoritative
log and its content hash has been recorded. An entry that has not met these
conditions MUST NOT be applied to the case state machine. (SYNC-09-001, SYNC-09-005)

In a single-node Case Actor deployment, every append is an immediate commit.
No replication quorum is required.

### 7.2 Commit-After-Send Invariant

A node MUST commit the `CaseLedgerEntry` that records a Vultron message it sends only after the message has been written to its own outbox, and MUST NOT commit it before that write.
`Add(CaseLedgerEntry)` is the one message sent after its commit: it delivers a committed entry. (SYNC-09-002)

This ensures that every entry records an act that has happened.
A retry after a send whose commit failed rebuilds the activity under its first id, so the outbox does not send it twice. (OX-06-002)

### 7.3 Effects-Before-Persist Invariant

A participant MUST apply all domain effects derived from a `CaseLedgerEntry`
(embargo teardown, participant-status update, note attachment, invite
acceptance) BEFORE persisting the entry to its local ledger. If any effect
fails, the entry MUST NOT be persisted. (SYNC-12-001, SYNC-12-004)

The presence of a `CaseLedgerEntry` in a participant's local ledger MUST
imply that all domain effects for that entry were successfully applied.
(SYNC-12-002)

### 7.4 Behavior-Tree Execution Gate

The CASE_MANAGER's behavior tree execution MUST be gated on holding the
replication leadership role. (SYNC-09-003) In single-node deployments this
gate is trivially satisfied. In multi-node deployments it prevents a deposed
leader from continuing to write to the ledger after a new leader is elected.

---

## 8. Pre-Genesis Delivery Window [N]

A `Add(CaseLedgerEntry)` activity may arrive at a participant before the
`Create(VulnerabilityCase)` or `Announce(VulnerabilityCase)` has been
processed — a delivery-order race. When this occurs, the participant cannot
reconstruct the per-case genesis hash and MUST NOT proceed normally.

### 8.1 Reject as Loss Backstop

When a participant receives an `Add(CaseLedgerEntry)` but cannot reconstruct the per-case genesis hash because the `VulnerabilityCase` is not yet present in its local store, the participant MUST NOT silently discard the entry.
It MUST send a `Reject(CaseLedgerEntry)` with `last_accepted_hash = ""` to the CASE_MANAGER so that the CASE_MANAGER replays all entries from the beginning once the case is delivered. (SYNC-15-001)

One such Reject asks for the case and its whole ledger, so the participant sends one per wait, not one per early entry.
After it sends one for a case it still does not hold, it SHOULD NOT send another for that case until a bounded interval has passed. (SYNC-15-016)
The participant still holds each early entry it withholds a Reject for (§8.2); one the holding area's size bound drops (§6.4) is recovered by the whole-ledger replay the earlier Reject asked for.

The first early entry for the missing case that arrives after the interval MUST send a Reject again. (SYNC-15-017)
That Reject MUST be a new activity with an id of its own, not a redelivery of the earlier Reject, because the CASE_MANAGER drops an activity whose id it already knows. (SYNC-15-017)

How the participant measures the interval, and which records it keeps for that, are implementation choices, not protocol requirements.
The reference implementation sets the interval to the ceiling of the CASE_MANAGER's replay cooldown (§5.4), 600 seconds.
It records, per missing case, when it last sent such a Reject, so the interval holds across a restart, and deletes that record when it seeds the case, so a later wait for the same case asks at once.
`specs/sync-ledger-replication.yaml` carries those rules and their current values as `project` requirements.

A `CaseLedgerEntry` received when the per-case genesis hash is unavailable
MUST NOT be persisted (SYNC-15-002), MUST NOT be treated as committed
(SYNC-15-006), and its domain effects MUST NOT be applied (SYNC-15-007).

### 8.2 Pre-Genesis Hold and Drain

The participant MUST NOT rely solely on the reject/replay round-trip for pre-genesis entries.
It MUST retain the `Add` that carried the entry, as received, in the same non-ledger holding area used for forward gaps (§6.2), keyed by the entry's `prev_log_hash`, pending arrival of the case seed. (SYNC-15-004)

After a participant seeds the `VulnerabilityCase` (via `Create` or `Announce(VulnerabilityCase)`), which anchors the deterministic per-case genesis hash, it MUST drain the holding area for that case: it MUST locate the held `Announce` (if any) whose entry's `prev_log_hash` equals the per-case genesis hash, replay it so its entry is applied and persisted via the same path as in-order delivery, and cascade in hash-chain order until no held `Announce` extends the current tail. (SYNC-15-005)

[I] The seed replays the first held `Add` through the participant's own inbox, as §6.3 describes for a commit. (SYNC-14-009)

---

## 9. Per-Peer Replication State [N]

The replication leader MUST track per-peer state including at minimum the
last acknowledged log entry hash for each peer. (SYNC-04-001)

Per-peer replication state MUST be persisted so that it survives a leader
restart. (SYNC-04-002)

Every activity about a case whose ledger its sender holds, from any sender, MUST state the sender's ledger tail as the activity's `ledgerPosition`: the `logIndex` and `entryHash` of the last entry it had committed or stored when it built the activity. (SYNC-18-001)
The position MUST be the tail when the sender builds the activity, and a resend MUST carry the position it was first sent with. (SYNC-18-002, SYNC-18-009)
Only `vultron.wire.as2.factories` produces it. (SYNC-18-008)
An activity sent before its sender holds the case's ledger, an activity whose object states its own position (`Add(CaseLedgerEntry)`, `Announce(VulnerabilityCase)`, `Create(VulnerabilityCase)`, `Update(VulnerabilityCase)`), and `Create(ProcessingFault)` carry none. (SYNC-18-017)
A receiver MUST refuse an activity in that scope whose `ledgerPosition` is missing or does not parse. (SYNC-18-015)
The stamp lets the CASE_MANAGER see that a participant is behind without waiting for an explicit sync request.

The CASE_MANAGER MUST NOT refuse, hold or defer an activity because its `ledgerPosition` is behind its own ledger tail, and MUST log such a lag at DEBUG; a reply to the full-case Invite is the one exception, judged against its Invite's floor. (SYNC-18-004, SYNC-18-010)
A `ledgerPosition` that names an entry the CASE_MANAGER's ledger holds is answered as a position stated in `Read(<case>/ledger)` is: for an active participant, the CASE_MANAGER MUST record it as the sender's acknowledged position and replay the entries after it, rate-bounded; from any other sender it MUST record and send nothing. (SYNC-18-007, SYNC-18-014)
The Invite resend of §5.7 is no answer to the position and runs apart from that check. (SYNC-20-001)
A `ledgerPosition` that names an index the CASE_MANAGER's ledger holds with another hash, or an index past its tail, means the sender's chain has split: the activity MUST be judged as it would be without the position, the split MUST be logged at ERROR, and an active participant MUST be sent `Announce(VulnerabilityCase)` under the re-seed rate bound, and no other sender may be re-seeded for it. (SYNC-18-005, SYNC-18-011, SYNC-18-012, SYNC-18-013)
Neither the record, the replay nor the re-seed changes the activity's own outcome.

---

## 10. Retry and Backoff [N]

The replication sender SHOULD implement retry with exponential backoff on
delivery failure. (SYNC-05-001)

Retry and backoff parameters SHOULD be configurable. (SYNC-05-002) Default
values for retry and backoff parameters MUST be documented. (SYNC-05-003)

The per-recipient HTTP POST timeout MUST be a configurable parameter of the
delivery adapter with a documented default value. (SYNC-05-004) The default MUST be set high
enough to tolerate a recipient that is briefly busy under normal protocol load.
A value of 5 seconds or less is insufficient under multi-actor load. (SYNC-05-005)

[I] In this implementation, a participant states its ledger position (§5.6) after every restart, and also every `ledger.position_statement_interval_seconds` when that is set.
The interval defaults to off (`None`), because a periodic check costs traffic a deployment should choose. (SYNC-17-011)

[I] The CASE_MANAGER's resend of an unanswered Invite waits `ledger.invite_resend_cooldown_seconds` (30 seconds by default) after the first resend, doubling with each further resend of the same Invite to the same participant up to `ledger.invite_resend_max_cooldown_seconds` (600 seconds by default). (SYNC-20-005, SYNC-20-006)
[I] The CASE_MANAGER holds a participant's activity that arrives past a gap in the sender's `senderSequence` for `ledger.sender_sequence_hold_seconds` (120 seconds by default), and ends the hold sooner when the sender has `ledger.sender_sequence_hold_cap` activities (16 by default) held for the case. (SYNC-21-021)

---

## 11. Participant-Local Pending Assertion Suppression [N/I]

!!! note "Informative: Participant-side deduplication"
    The requirements in this section describe an OPTIONAL optimisation. They
    are included for implementers who want to avoid duplicate near-term
    re-emits of the same assertion while a round-trip is pending.

A participant actor SHOULD maintain an actor-local, in-memory pending-assertion
store that records outbound assertion activities emitted toward the CASE_MANAGER
but not yet confirmed by a canonical `Add(CaseLedgerEntry)` round-trip.
The suppression window is configurable; zero disables suppression. (SYNC-11-001)

After a participant successfully enqueues an assertion activity toward the Case
Actor, the participant SHOULD record the `(case_id, semantic_type, activity_id)`
triple in its pending-assertion store so that duplicate near-term re-emits of
the same assertion are suppressed while the round-trip is pending. (SYNC-11-002)

When a participant receives a matching `Add(CaseLedgerEntry)` whose
`log_object_id` equals a pending assertion's `object_id`, the participant
SHOULD clear the matching entry so that future re-emits are no longer
suppressed. (SYNC-11-003)

A pending assertion that exceeds its configured timeout window SHOULD be
marked timed-out and SHOULD no longer suppress future re-emits, allowing
operator retry or the catch-up gate to resubmit the assertion. (SYNC-11-005, SYNC-11-006)

The CASE_MANAGER MUST NOT use the pending-assertion store for its own ledger
commits; the Case Actor's DataLayer idempotency check already guards against
duplicate commits by the single authoritative writer. (SYNC-11-004)

---

## 12. Normative Requirements Reference

This section maps the normative requirements in this document to their
authoritative source identifiers in `specs/sync-ledger-replication.yaml`.

| SYNC ID | Section in this document | Summary |
|---|---|---|
| SYNC-00-005 | §3.2 | Each entry MUST be immutable once committed |
| SYNC-00-006 | §3.1 | Each entry MUST be cryptographically linked to its predecessor |
| SYNC-01-001 | §3.1, §3.2 | Canonical ledger MUST be append-only |
| SYNC-01-002 | §3.1 | Each entry MUST carry a monotonically increasing, gapless index |
| SYNC-01-003 | §3.1 | Each entry MUST include its content hash |
| SYNC-01-007 | §3.1 | Each entry MUST reference its predecessor's hash |
| SYNC-01-004 | §2.1 | Entries MUST be written through the CASE_MANAGER's write path |
| SYNC-01-005 | §3.3 | Hash-chain format MUST be forward-compatible with Merkle Tree |
| SYNC-02-001 | §4.1 | Replication MUST use `Add` activities |
| SYNC-02-002 | §4.1 | Each replication message MUST identify sender, recipient, hashes |
| SYNC-02-003 | §4.2 | Replication MUST originate from the CASE_MANAGER |
| SYNC-02-004 | §4.1 | `Add(CaseLedgerEntry)` MUST carry the entry, inline or by reference |
| SYNC-03-001 | §5.1 | Receiver MUST reject on predecessor hash mismatch |
| SYNC-03-002 | §5.2 | Sender MUST retry from last accepted hash after rejection |
| SYNC-03-003 | §5.3 | Replication MUST be idempotent |
| SYNC-03-006 | §5.1 | Receiver MUST recompute an entry's hash before buffering, applying or storing it |
| SYNC-03-012 | §5.1 | Receiver MUST refuse an entry whose content does not reproduce its hash |
| SYNC-03-008 | §5.1 | CASE_MANAGER MUST change nothing for a hash-mismatch fault from an active participant |
| SYNC-03-014 | §5.1 | CASE_MANAGER MUST refuse a hash-mismatch fault from any other sender |
| SYNC-04-001 | §9 | Leader MUST track per-peer last acknowledged hash |
| SYNC-04-002 | §9 | Per-peer state MUST be persisted across leader restart |
| SYNC-05-001 | §10 | Sender SHOULD retry with exponential backoff |
| SYNC-05-002 | §10 | Retry parameters SHOULD be configurable |
| SYNC-05-003 | §10 | Default retry parameters MUST be documented |
| SYNC-05-004 | §10 | Per-recipient timeout MUST be configurable with documented default |
| SYNC-05-005 | §10 | The default timeout MUST tolerate a briefly busy recipient (over 5 seconds) |
| SYNC-06-003 | §2.1 | Single-node CASE_MANAGER MUST be permanent replication leader |
| SYNC-06-004 | §2.1 | Multi-node cluster is a future extension, out of scope |
| SYNC-06-005 | §2.1, §13 | The cluster SHOULD NOT be conflated with participant replication |
| SYNC-08-001 | §3.4 | Append-only integrity: entries MUST be immutable once committed |
| SYNC-08-006 | §3.4 | Content-hash identity: entries uniquely identified by content hash |
| SYNC-08-002 | §3.4 | Deterministic projection: identical log prefix → identical state |
| SYNC-08-003 | §3.4 | Idempotent replay: reprocessing MUST NOT change state |
| SYNC-08-004 | §6.5 | Monotonic visibility: participants MUST NOT regress position |
| SYNC-08-005 | §5.1 | Reject-on-divergence: an entry that does not extend the chain MUST be rejected |
| SYNC-08-007 | §5.1 | A rejected entry MUST trigger resynchronisation |
| SYNC-09-001 | §7.1 | Entry MUST be durably written before being treated as committed |
| SYNC-09-005 | §7.1 | An uncommitted entry MUST NOT be applied to case state |
| SYNC-09-002 | §7.2 | A sent message MUST be committed only after its outbox write |
| SYNC-09-003 | §7.4 | BT execution MUST be gated on replication leadership |
| SYNC-10-001 | §6.6 | After restart, actor MUST re-establish freshness before new actions |
| SYNC-10-002 | §6.6 | While catching up, actor MUST block protocol-significant actions |
| SYNC-10-004 | §6.6 | Catch-up gate MUST require contiguous prefix from genesis |
| SYNC-10-005 | §6.6 | Catch-up gate MUST NOT require actor tip to equal leader tip |
| SYNC-11-001 | §11 | Participant SHOULD maintain pending-assertion store |
| SYNC-11-002 | §11 | Participant SHOULD record assertion triple after enqueuing |
| SYNC-11-003 | §11 | On matching Add, SHOULD clear pending entry |
| SYNC-11-004 | §11 | CASE_MANAGER MUST NOT use pending-assertion store for its own commits |
| SYNC-11-005 | §11 | Pending assertions SHOULD be marked timed-out after their window |
| SYNC-11-006 | §11 | Timed-out pending assertions SHOULD NOT suppress re-emits |
| SYNC-12-001 | §7.3 | Apply domain effects BEFORE persisting entry |
| SYNC-12-004 | §7.3 | An entry whose effect fails MUST NOT be persisted |
| SYNC-12-002 | §7.3 | Persisted entry MUST imply all effects were applied |
| SYNC-12-003 | §5.3 | Already-stored entry: skip effects and persist |
| SYNC-13-001 | §2.2 | Entry in DataLayer means "committed and effects applied" |
| SYNC-13-002 | §2.2 | Adapter/wire code MUST NOT write CaseLedgerEntry to DataLayer |
| SYNC-13-003 | §4.3 | Ingress MUST NOT use ledger store as scratch for routing |
| SYNC-13-008 | §4.3 | Ingress MUST carry the inline entry forward in memory |
| SYNC-13-004 | §4.3 | First delivery MUST be recognized without a stored record of the entry |
| SYNC-13-009 | §4.3, §5.3 | Only the already-stored check MUST tell first from repeat delivery |
| SYNC-13-005 | §2.1 | Only the CASE_MANAGER MUST author CaseLedgerEntry records |
| SYNC-13-006 | §2.2 | Participants MUST obtain entries only via Add receive behavior |
| SYNC-14-001 | §6.2 | Forward-gap entry's received Add MUST be retained in non-ledger holding area |
| SYNC-14-010 | §6.2 | A forward-gap entry MUST NOT be held apart from its Add |
| SYNC-14-002 | §6.2 | Held forward-gap entry MUST still trigger Reject |
| SYNC-14-003 | §6.3 | After commit, MUST drain holding area in hash-chain order |
| SYNC-14-004 | §6.3 | Drain MUST apply effects before persisting |
| SYNC-14-005 | §6.4 | Holding area MUST NOT be the canonical ledger |
| SYNC-14-011 | §6.4 | Holding area MAY keep held Adds in the DataLayer as records of their own kind |
| SYNC-14-012 | §6.4 | A held entry MUST NOT be persisted as a ledger entry until drained |
| SYNC-14-006 | §6.4 | Holding area SHOULD be bounded per case |
| SYNC-14-013 | §6.4 | On overflow, the holding area SHOULD drop the farthest-ahead Add |
| SYNC-14-014 | §6.4 | Eviction MUST NOT be relied on to trigger recovery |
| SYNC-14-007 | §6.3 | Drain MUST NOT re-apply effects for already-committed entry |
| SYNC-14-008 | §6.3 | Drain path MUST be the same apply-then-persist path as in-order delivery |
| SYNC-14-009 | §6.3, §8.2 | Drain MUST replay each appliable held Add through the receiver's own inbox as its own delivery |
| SYNC-14-015 | §6.3 | The replay MUST be the received Add, parsed again from its held body |
| SYNC-14-016 | §6.3 | A participant MUST NOT replay an Add it built or misattributes |
| SYNC-15-001 | §8.1 | Pre-genesis entry MUST NOT be silently dropped; MUST send Reject |
| SYNC-15-002 | §8.1 | Participant MUST NOT persist entry when genesis hash unavailable |
| SYNC-15-003 | §5.4 | CASE_MANAGER SHOULD bound replay rate for non-advancing peer |
| SYNC-15-004 | §8.2 | Pre-genesis entry's Add MUST be held pending case seed |
| SYNC-15-005 | §8.2 | After case seed, MUST drain the pre-genesis holds |
| SYNC-15-006 | §8.1 | Pre-genesis entry MUST NOT be treated as committed |
| SYNC-15-007 | §8.1 | Pre-genesis entry domain effects MUST NOT be applied |
| SYNC-15-015 | §5.4 | On a genesis-Reject replay, CASE_MANAGER MUST first send Announce(VulnerabilityCase) to the peer |
| SYNC-15-016 | §8.1 | Participant SHOULD NOT send a second genesis Reject for a still-missing case within the interval |
| SYNC-15-017 | §8.1 | After the interval, participant MUST send a new genesis Reject for the first early entry it receives |
| SYNC-15-018 | §5.4 | Rate limit MUST let through once a bounded interval has passed for the same case and position |
| SYNC-15-019 | §5.4 | CASE_MANAGER MAY decline a genesis Reject if its entry was already covered by a recent genesis replay |
| SYNC-16-001 | §5.5 | Participant MUST report a refused entry that extends its chain as a divergence fault |
| SYNC-16-009 | §5.5 | Participant MUST keep holding the refused entry |
| SYNC-16-002 | §5.5 | A fault about applying an entry MUST NOT be ledgered |
| SYNC-16-003 | §5.5 | CASE_MANAGER MUST re-seed an active participant that reports divergence |
| SYNC-16-010 | §5.5 | CASE_MANAGER MUST refuse the divergence fault from any other sender |
| SYNC-16-011 | §5.5 | A refused divergence fault MUST NOT be answered or recorded |
| SYNC-16-004 | §5.5 | CASE_MANAGER MUST bound the re-seed rate per peer |
| SYNC-16-012 | §5.5 | CASE_MANAGER MUST record the time and tail of each peer's last re-seed |
| SYNC-16-005 | §5.5 | A case MUST store the ledger position it is a projection of |
| SYNC-16-015 | §5.5 | Storing an entry MUST move the position atomically |
| SYNC-16-016 | §5.5 | Storing an entry the position is past MUST leave it |
| SYNC-16-017 | §5.5 | A case snapshot in an entry MUST be at the position before it |
| SYNC-16-018 | §5.5 | The position MUST travel with the case on the wire |
| SYNC-16-019 | §5.5 | A received case without a position MUST be refused |
| SYNC-16-006 | §5.5 | Participant MUST compare a copy's position with its own |
| SYNC-16-020 | §5.5 | A stale copy MUST leave the case file unchanged |
| SYNC-16-021 | §5.5 | A conflicting copy MUST be refused |
| SYNC-16-022 | §5.5 | Any other copy MUST be adopted once the chain is at its position |
| SYNC-16-007 | §5.5 | A copy ahead of the chain MUST be held, not adopted, while the participant backfills to it |
| SYNC-16-023 | §5.5 | A participant holding a copy ahead of its chain MUST store each entry at or before the copy's position without its effects |
| SYNC-16-024 | §5.5 | Storing such an entry MUST NOT move the case's position |
| SYNC-16-025 | §5.5 | An entry at the held copy's position with another hash MUST be refused |
| SYNC-16-026 | §5.5 | That conflict MUST be logged at ERROR |
| SYNC-16-027 | §5.5 | A chain that stores no entry MUST state `Read(<case>/ledger)` at -1 |
| SYNC-16-028 | §5.5 | A receiver MUST refuse a `Reject` that names no object |
| SYNC-16-029 | §5.5 | CASE_MANAGER MUST answer the empty-chain `Read` by replaying every entry |
| SYNC-16-008 | §5.5 | CASE_MANAGER SHOULD log divergence after an acknowledged re-seed as an error |
| SYNC-17-001 | §5.6 | Participant MAY state its position with `Read(<case>/ledger)` |
| SYNC-17-002 | §5.6 | CASE_MANAGER MUST refuse a stated position from a sender that is not active |
| SYNC-17-009 | §5.6 | A refused position MUST NOT be recorded or answered |
| SYNC-17-003 | §5.6 | CASE_MANAGER MUST record a stated position as the acknowledged position |
| SYNC-17-004 | §5.6 | CASE_MANAGER MUST replay the entries after a lagging position, rate-bounded |
| SYNC-17-010 | §5.6 | A position at the tail MUST be answered with nothing |
| SYNC-17-005 | §5.6 | A position the ledger does not hold MUST be logged and answered with nothing |
| SYNC-17-006 | §5.6 | A `Read(<case>/ledger)` and its answer MUST NOT be ledgered |
| SYNC-17-007 | §5.6, §10 | Reference participant SHOULD state positions after restart |
| SYNC-17-011 | §5.6, §10 | Reference participant SHOULD support an optional interval, off by default |
| SYNC-17-008 | §5.6 | Participant SHOULD state its position once a case copy seeds its replica |
| SYNC-18-001 | §9 | Every case activity MUST state its sender's ledger tail as `ledgerPosition` |
| SYNC-18-017 | §9 | An activity outside that scope MUST NOT carry a position |
| SYNC-18-002 | §9 | The position MUST be the tail when the activity is built |
| SYNC-18-008 | §9 | Only `vultron.wire.as2.factories` MUST produce the position |
| SYNC-18-009 | §9 | A resend MUST keep its first position |
| SYNC-18-003 | §9 | A receiver MUST parse `ledgerPosition` at the parse edge |
| SYNC-18-015 | §9 | A receiver MUST refuse a case activity whose `ledgerPosition` is missing or malformed |
| SYNC-18-016 | §9 | A `Reject(CaseLedgerEntry)` that names an entry MUST NOT be refused for a missing position |
| SYNC-18-004 | §9 | CASE_MANAGER MUST NOT refuse an activity whose `ledgerPosition` lags |
| SYNC-18-010 | §9 | CASE_MANAGER MUST log a lag at DEBUG |
| SYNC-18-005 | §9 | An activity with a split `ledgerPosition` MUST be judged without the position |
| SYNC-18-011 | §9 | A split position MUST be logged at ERROR |
| SYNC-18-012 | §9 | An active participant with a split position MUST be re-seeded |
| SYNC-18-013 | §9 | Any other sender MUST NOT be re-seeded for a split position |
| SYNC-18-007 | §9 | A held `ledgerPosition` MUST be recorded and a lag replayed, for an active participant |
| SYNC-18-014 | §9 | Any other sender's position MUST NOT be recorded or answered |
| SYNC-19-001 | §6.7 | A coordination decision MUST NOT depend on an arrival order the ledger does not define |
| SYNC-19-002 | §6.7 | Eventual consistency is the guarantee; every replica reaches the CASE_MANAGER's case file |
| SYNC-19-004 | §6.7 | A direct message MUST NOT leave a final state the ledger does not determine |
| SYNC-19-003 | §6.7 | Per-recipient delivery order MUST NOT be a protocol guarantee |
| SYNC-19-005 | §6.7 | A receiver MUST NOT rely on delivery order |
| SYNC-19-006 | §6.7 | A sender MUST NOT rely on its own ordered delivery |
| SYNC-19-007 | §6.7 | An implementation MAY deliver in order per recipient as an optimization |
| SYNC-20-001 | §5.7 | A stated position MUST resend the Invites its sender owes, inert senders included |
| SYNC-20-002 | §5.7 | An Invite is owed only while its answer can still count |
| SYNC-20-003 | §5.7 | A resent Invite MUST be the activity as first sent |
| SYNC-20-004 | §5.7 | An Invite still pending in the outbox MUST NOT be resent |
| SYNC-20-005 | §5.7 | Each resend of one Invite to one participant MUST double the cooldown, up to a ceiling |
| SYNC-20-006 | §10 | The resend cooldown base and ceiling MUST be configurable, with documented defaults |
| SYNC-20-007 | §5.7 | A resend MUST NOT be ledgered or change the stating activity's outcome |
| SYNC-20-008 | §5.7 | A removed, closed or unlisted sender MUST NOT be resent an Invite |

---

## Appendix A: Design Rationale [I]

### A.1 Why a Companion Document

The replication mechanics specified here were scoped to this companion
document rather than included inline in the parent RFC. The rationale is
recorded in ADR-0077: the replication mechanics are technically precise and
lengthy; including them inline would make the RFC too long and operationally
focused for its intended audience of external protocol reviewers. The
Case Hosting capability set's obligation to replicate (`Add(CaseLedgerEntry)`)
is stable and belongs in the RFC regardless of where the mechanics are
specified; this document supplies the "how."

### A.2 Why Single-Hub / Single-Writer

The single-hub fan-out model was chosen as the normative baseline over
distributed consensus because it is simpler to implement correctly, sufficient
for the current deployment topology (one Case Actor service per container, managing many cases), and
explicitly forward-compatible with a future multi-node Raft cluster without
requiring changes to the wire format or the participant replication path.
The two tiers — CaseActor cluster replication and participant replication —
share the same `Add(CaseLedgerEntry)` wire format, but serve different
purposes and MUST NOT be conflated. (SYNC-06-005)

### A.3 Why Hash Chain Rather Than Sequence Numbers

Hash-based synchronisation state was preferred over sequence-number-based
synchronisation for two reasons:

1. **Self-verifying**: a receiver can check that a received entry matches its
   stated hash before accepting it, without a separate verification step.
2. **Decoupled from numbering**: synchronisation position is communicated as
   a hash, which decouples it from any particular numbering scheme and
   simplifies replay after log compaction or migration.

### A.4 Why Receiver-Side Buffering for Out-of-Order Entries

The reject/replay round-trip alone does not converge under adversarial
reordering (ADR-0037). Replay re-announces entries individually over the same
unordered transport; they can reorder again and be dropped. Receiver-side
buffering keyed on `prev_log_hash` makes convergence independent of delivery
order: a held entry is applied only when an entry whose `entry_hash`
equals the held entry's `prev_log_hash` is committed, so a fork/rewrite
cannot masquerade as the predecessor.
