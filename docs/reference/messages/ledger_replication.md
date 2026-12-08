---
stakeholder_type: [platform-developer, project-contributor]
level: 400
page_type: reference
subject: protocol
description: >
  The SYNC substrate that replicates the case ledger (ADR-0077).
---

# Ledger Replication Messages

The Vultron SYNC substrate copies the case event log to all active participants.
This keeps each participant's local DataLayer consistent with the canonical log that the CASE_MANAGER holds.
[ADR-0077](../../adr/0077-ledger-replication-companion-spec.md) describes the mechanism.

These messages are **infrastructure**, not protocol messages in the 28-shorthand sense.
They carry other protocol messages as ledger entries, and are not a Vultron protocol step themselves (see [ADR-0083](../../adr/0083-formal-message-set-and-as2-vocabulary-are-different-shapes.md)).

[Faults and Acknowledgments](faults_and_acknowledgements.md) gives the acknowledgment semantics.

## How replication works

1. The CASE_MANAGER commits a new log entry and sends it to each participant as `Add(CaseLedgerEntry)`.
   The `Add` adds the entry to the case's ledger, `<case>/ledger`, which is its `target`; its `context` is the case ([ADR-0204](../../adr/0204-the-case-ledger-and-status-histories-are-named-ordered-collections.md), SYNC-02-006).
   The ledger is an ordered collection whose items are the case's entries in `logIndex` order, and its id is an identity only: no route serves it.
   The `Add` names the act the entry commits in `inReplyTo`, so it is also that act's positive acknowledgment to its sender, and it carries no `result` (SYNC-02-007, SYNC-02-009, MSM-05-009).
2. A participant first recomputes the entry's hash from its content.
   An entry that does not reproduce its `entry_hash` is refused and logged, with no `Reject` (SYNC-03-012, CLP-04-008).
   The participant sends the CASE_MANAGER a `Create(ProcessingFault)` with failure class `LedgerEntryRefused/HashMismatch` instead (SYNC-03-007).
   The CASE_MANAGER sends nothing back for it, because a replay would resend the same content (SYNC-03-008).
3. A participant whose local `prev_log_hash` matches the incoming entry's `prev_log_hash` accepts it and sends nothing.
   An unbroken hash chain is the implied positive acknowledgment (MSM-05-002).
4. A participant whose hashes do not match sends `Reject(CaseLedgerEntry)` whose `ledgerPosition` is its ledger tail, the last entry it accepted.
   From that position, the CASE_MANAGER can replay the gap (SYNC-03-001, SYNC-03-002).
   Its `inReplyTo` names the `Add(CaseLedgerEntry)` that carried the entry (RF-08-004).
5. A participant that wants to check its ledger is current states its position: `Read(<case>/ledger)`, a `Read` of the case's ledger whose `ledgerPosition` is the last entry it applied, or index -1 when it holds none.
   The CASE_MANAGER records that position and replays every entry after it (SYNC-17-001, SYNC-17-004).

Every case message a participant or the CASE_MANAGER sends also states how far its sender's ledger had got.
The sender puts its ledger tail in the activity's `ledgerPosition`, the same property and shape a case copy carries (SYNC-18-001, SYNC-16-005).
The position is the tail when the sender built the message, and a resend keeps it (SYNC-18-002, SYNC-18-009).
A receiver refuses a case message that carries no position or one that does not parse (SYNC-18-015).
The position is part of the received body, so the ledger entry for the message records it (SYNC-18-006).
`Add(CaseLedgerEntry)` and `Announce(VulnerabilityCase)` carry none, because the entry and the case state their own positions.
`Create(ProcessingFault)` carries none either: any receiver sends one, about an activity it could not process.

A participant also numbers each case message it sends the CASE_MANAGER that carries a `ledgerPosition`, in the activity's `senderSequence` (SYNC-21-001, [ADR-0178](../../adr/0178-a-participant-numbers-its-case-activities-and-the-case-manager-applies-them-in-that-order.md)).
The number is 1 for its first message on the case and one more than the last for each next one (SYNC-21-002).
A resend keeps its number, as it keeps its position (SYNC-21-003).
`Read(<case>/ledger)` and `Reject(CaseLedgerEntry)` carry no number, because they ask about the ledger rather than state a case event, and the CASE_MANAGER numbers none of its own messages.
A participant that lost its count resumes past the highest of its own numbers in the ledger it holds (SYNC-21-006).
A refusal notice that names an `expectedSenderSequence` moves the participant's count up, so its next message for the case is numbered no lower (SYNC-21-007).

The CASE_MANAGER judges each sender's numbered messages in number order (SYNC-21-008).
For each sender and case it keeps the next number it expects: one more than the highest it judged or skipped.
Before it has judged any, that is one more than the highest of the sender's numbers in its ledger, or 1 (SYNC-21-009).
A message refused on its merits still counts as judged.
A message numbered past a gap is held, as the body that arrived, until the missing numbers arrive (SYNC-21-010).
It is then judged as a delivery of its own.
The hold ends when its wait has passed, whether or not anything else arrives, or when the sender has 16 messages held for the case (SYNC-21-011, SYNC-21-012).
The CASE_MANAGER then skips the missing numbers, logging each at WARNING, and judges the held messages in number order (SYNC-21-013, SYNC-21-022).
The wait is `ledger.sender_sequence_hold_seconds` (120 seconds by default), and the cap is `ledger.sender_sequence_hold_cap` (SYNC-21-021).
A message numbered below the next expected one, one that reuses the number of a held message, and one that carries no valid number are refused with the [refusal notice](faults_and_acknowledgements.md#refusal-notice), which names the next expected number as `expectedSenderSequence` (SYNC-21-014, SYNC-21-015, SYNC-21-017).
A refused message changes no case state and is never inserted into the ledger's history (SYNC-21-024).
A repeat of a held or judged message is found by its id first and gets no notice (SYNC-21-018).
Before the CASE_MANAGER role passes to another actor, the outgoing CASE_MANAGER judges every message it holds for the case, skipping the gaps (SYNC-21-025).

The CASE_MANAGER reads the position on every case message it receives.
Apart from a reply to the full-case Invite, which must not be behind the Invite's own position (CM-11-012), the position never changes how it judges the message.
A position behind its ledger tail is normal while entries are still on their way, so the CASE_MANAGER logs the lag at DEBUG and applies or refuses the message on its own merits (SYNC-18-004, SYNC-18-010).
A position at or behind the tail is also the sender's statement of how far it has got, so the CASE_MANAGER answers it as it answers a `Read(<case>/ledger)`.
It records the position as the sender's acknowledged position and, when the position lags, replays every entry after it under the same rate bound and outbox de-duplication (SYNC-18-007).
A position that names an entry the CASE_MANAGER's ledger holds with a different hash, or an index past its tail, means the sender's chain has split from the canonical ledger.
The CASE_MANAGER logs the split at ERROR and sends the sender `Announce(VulnerabilityCase)` of its current case, at most once per re-seed cooldown (SYNC-18-011, SYNC-18-012, SYNC-16-004).
It answers only an active participant: a removed or unconsented participant's position is not recorded, and nothing is replayed or re-seeded to it (CM-10-004).
A held position from any participant still on the roster also has the CASE_MANAGER resend each Invite that participant owes an answer to, as [Resending unanswered Invites](#resending-unanswered-invites) describes (SYNC-20-001).

A participant's replica of the case is the replay of its ledger.
It is the case as it stood when the replica was seeded, plus every ledger entry since, applied in ledger order ([ADR-0124](../../adr/0124-case-is-a-projection-of-its-ledger.md), CM-23-016).
A replica applies an entry by copying the objects it carries.
Applying an entry mints no id, reads no clock or local policy, and runs no lifecycle logic.
So two replicas at the same ledger position hold identical case files.

Each entry records one activity with its object.
An embargo act's entry carries its whole step on the embargo register.
A termination's entry also cancels every open proposal.
An activation's entry also supersedes the embargo it replaces.

When an act causes the CASE_MANAGER to change a consent row, that change is its own entry after the act's entry.
That entry is a CASE_MANAGER `Create(EmbargoConsent)` or `Update(EmbargoConsent)`.
A replica copies that row and does not decide the change itself (CLP-07-013, EP-09-007).

The same holds for participants.
Some acts move a participant's RM state, such as a report verdict, an engagement decision or a Leave.
Such an act is followed by an `add_participant_status_to_participant` entry for each status the CASE_MANAGER wrote.
A record the CASE_MANAGER brings into the case is its own `Add(CaseParticipant)` entry, whose `target` is the case.
A replica copies each of these, ids and times included (CLP-07-013, CM-23-016).

The replica does not patch over an embargo or consent entry whose starting state does not match the replica's case.
It holds the `Add` that carried that entry as a `HeldLedgerAnnounce`.
When that entry extends the replica's chain and the case is not already past it, the replica's case has diverged.
The replica then sends the CASE_MANAGER a `Create(ProcessingFault)` with failure class `LedgerEntryRefused/CaseDiverged` (SYNC-16-001).
From an active participant, the CASE_MANAGER answers that fault with `Announce(VulnerabilityCase)` of its current case, which names its ledger position, so the replica can replace its case and store the held entry (SYNC-16-003).
It re-seeds one peer at most once per cooldown, so a replica that refuses several entries in a row gets one copy, and a later fault still gets another (SYNC-16-004).
Neither fault is committed to a case ledger, by the replica or by the CASE_MANAGER (SYNC-16-002).

## Occasions

{% include-markdown "./_occasions/lookup-ledger_replication.md" %}

---

{% include-markdown "./_occasions/sections/add-case-ledger-entry.md" %}

- **Triggering transition:** triggered internally after any event is recorded to the log — not a protocol shorthand.
- **Spec:** SYNC-09-002.
- **Pattern:** `AddLogEntryToLedgerPattern` in `vultron/wire/as2/extractor/_instances.py`.
- **Factory:** `add_log_entry_activity` in `vultron/wire/as2/factories/sync.py`.
- **Example artifact:** [add_case_ledger_entry.json](../examples/add_case_ledger_entry.json).

Each entry carries a content hash and the hash of its predecessor, forming a chain.
A participant checks the chain when an entry arrives.
It holds the `Add` of any entry that arrives before its predecessor as a `HeldLedgerAnnounce`.
It replays that `Add` when the predecessor arrives (ADR-0037, SYNC-14-009).

---

{% include-markdown "./_occasions/sections/reject-case-ledger-entry.md" %}

- **Context:** the case.
- **`ledgerPosition`:** the participant's ledger position, the `logIndex` and `entryHash` of the last entry its case has incorporated, so the CASE_MANAGER can determine which entries to replay (SYNC-03-002, SYNC-18-001).
  A participant that does not hold the case yet has no tail, sends no `ledgerPosition`, and is answered with the case and a replay from genesis (SYNC-15-015), unless the last replay from genesis already sent the rejected entry, in which case the CASE_MANAGER may send nothing (SYNC-15-019).
- **Triggering transition:** triggered by hash-chain mismatch detection — not a protocol shorthand.
- **Spec:** SYNC-03-001, SYNC-03-002, SYNC-03-005.
- **Pattern:** `RejectLogEntryPattern` in `vultron/wire/as2/extractor/_instances.py`.
- **Factory:** `reject_log_entry_activity` in `vultron/wire/as2/factories/sync.py`.
- **Example artifact:** [reject_case_ledger_entry.json](../examples/reject_case_ledger_entry.json).

A participant that holds no entry has none to reject.
If it holds a case copy ahead of its chain, a first seed's among them, it states its position instead, with [`Read(<case>/ledger)`](#read-case-ledger) at `logIndex` -1, which asks for every entry (SYNC-16-027, SYNC-16-029).
Every `Reject` names an object: one that names none is refused when it is parsed (SYNC-16-028, [ADR-0204](../../adr/0204-the-case-ledger-and-status-histories-are-named-ordered-collections.md)).

Buffering takes priority over rejection (ADR-0037).
A participant sends a `Reject` only for an entry that is really missing from the chain, never for one that is only out of order.
So an out-of-order delivery does not start a reject-and-replay cycle.

The CASE_MANAGER acts on a `Reject(CaseLedgerEntry)` only when its sender is an active participant in the case (SYNC-03-005, CM-10-004).
From any other sender it reports `REFUSED`, records no replication state, and replays no entry and announces no case to that sender.
The check runs before any write, so a stranger cannot obtain case content by sending a `Reject` that states no position.

---

{% include-markdown "./_occasions/sections/read-case-ledger.md" %}

- **Object:** the case's ledger, `<case>/ledger`, an `OrderedCollection` given by its `id` and `type` alone: the ledger is an identity, and no route serves it (ADR-0204).
- **Context:** the case.
- **`ledgerPosition`:** the participant's tail, the `logIndex` and `entryHash` of the last entry it applied, so the CASE_MANAGER can tell a lag from a position its ledger does not hold (SYNC-17-001).
  A participant that holds no entry states `logIndex` -1 with the case's genesis hash.
  This is the same `ledgerPosition` every case activity carries (SYNC-18-001).
- **Triggering transition:** a case copy seeding the participant's replica (SYNC-17-008), and otherwise the participant's own policy, not a protocol shorthand. The reference participant also sends one for each case it holds after every restart, and on `ledger.position_statement_interval_seconds` when that is set, which is off by default (SYNC-17-007).
- **Spec:** SYNC-17-001 through SYNC-17-008; the Invite resend, SYNC-20-001 through SYNC-20-008.
- **Pattern:** `ReadLedgerPattern` in `vultron/wire/as2/extractor/_instances.py`.
- **Factory:** `read_ledger_position_activity`, or `read_ledger_at_entry_activity` for the position of an entry the sender holds, in `vultron/wire/as2/factories/sync.py`.
- **Example artifact:** [read_case_ledger.json](../examples/read_case_ledger.json).

`Read(<case>/ledger)` is the participant's position statement, in one form for every position ([ADR-0204](../../adr/0204-the-case-ledger-and-status-histories-are-named-ordered-collections.md)).
`Read` states how far the sender has read the ledger, so it claims no refusal, where a `Reject` would.
The CASE_MANAGER replays what follows the stated position, so a position behind its tail asks for a replay, and one at index -1 asks for the whole ledger.
It covers the case the `Reject` loop cannot: when the last `Add(CaseLedgerEntry)` before a quiet period is lost, no later entry arrives with a gap, and no `Reject` is ever sent ([ADR-0155](../../adr/0155-a-participant-states-its-ledger-position-and-the-case-manager-answers-a-lag.md)).
A participant whose case is still at the empty ledger's position states index -1:

```json
{
  "type": "Read",
  "object": {"id": "<case>/ledger", "type": "OrderedCollection"},
  "context": "<case>",
  "ledgerPosition": {"logIndex": -1, "entryHash": "<the case's genesis hash>"}
}
```

A participant also states its position once `Announce(VulnerabilityCase)` seeds its replica of a case (SYNC-17-008).
Its chain stores no entry yet, but the seeded case reflects every entry up to the copy's position, so the `Read` states that position.
The statement tells the CASE_MANAGER that the replica is ready, so the CASE_MANAGER can resend an Invite the participant dropped before the copy arrived ([ADR-0163](../../adr/0163-the-case-manager-resends-an-unanswered-invite-when-its-addressee-states-a-ledger-position.md)).
A copy that replaces a case the participant already holds sends no `Read`.
If that send fails after the seed, the reference participant's next restart statement states the same position while its chain still stores no entry, because such a replica states its case's position (SYNC-17-007).

The CASE_MANAGER's answer is the one it gives a `Reject`.
It records the stated position's hash as the sender's acknowledged position (SYNC-17-003).
When that position is behind its ledger tail, it sends the sender every entry after it, in log order, as `Add(CaseLedgerEntry)`, under the same replay rate bound and outbox de-duplication as a `Reject`-triggered replay (SYNC-17-004).
At index -1 that is every entry (SYNC-16-029).
At the tail it sends nothing.

It answers only an active participant (SYNC-17-002, CM-10-004).
A removed, unconsented or closed participant's `Read` is `REFUSED`, with no replication state recorded and no entry replayed.
An unconsented participant that is still on the roster is still resent the Invites it owes an answer to (SYNC-20-001).
A position the CASE_MANAGER's ledger does not hold, an index at which its entry has a different hash, or index -1 with a hash other than the case's genesis hash, is logged at WARNING and answered with nothing (SYNC-17-005).
A `Read` and its answer are never ledgered: stating a position changes nothing in the case file (SYNC-17-006).

### Resending unanswered Invites

A position statement tells the CASE_MANAGER that the participant's replica holds the case, so the participant can now answer an Invite it lost.
An Invite that reached a joiner before its case copy waits in the joiner's pre-bootstrap queue, and is dropped when the queue's window ends (CBT-03-003).
Any Invite can also be lost in delivery.
So when a participant states a position the CASE_MANAGER's ledger holds, in `Read(<case>/ledger)` or as any case activity's `ledgerPosition`, the CASE_MANAGER resends each Invite that participant owes an answer to ([ADR-0163](../../adr/0163-the-case-manager-resends-an-unanswered-invite-when-its-addressee-states-a-ledger-position.md), SYNC-20-001).

The resend runs apart from the active-participant check.
Any participant still on the roster is resent its Invites, even an inert one that has not consented to the embargo in force, because an Invite is how it is asked to consent.
A resent Invite is one the participant was already sent, so it carries no withheld case content (CM-10-009).
A removed participant is asked nothing (CM-31-013), and a closed one is sent nothing (SYNC-20-008).
For an inert sender the rest of the answer is unchanged: nothing is replayed, no replication state is recorded, and its `Read` is still `REFUSED` (SYNC-17-002, SYNC-17-009).

An Invite is owed while its answer can still count (SYNC-20-002):

- an `Invite(EmbargoEvent)` whose embargo is still a proposal or is the embargo in force, whose consent row for the participant is `INVITED`, and whose RSVP deadline has not passed;
- the full-case Invite, until the CASE_MANAGER's ledger records the participant's reply to it (CM-11-010).

The Invite that the stating activity itself answers is not owed, and of several Invites for one embargo only the last one sent is owed.

A resend is the Invite as first sent: the same id, `ledgerPosition` and RSVP deadline, from the body sealed when it was first sent (SYNC-20-003, SYNC-18-009).
A receiver that already handled it treats it as a redelivery and does nothing, and a receiver that dropped it handles it as new.
A resend never extends a deadline, and the full-case Invite's ledger floor is unchanged, so a reply at or beyond it is still accepted (CM-11-035).

Resends are rate-bounded per Invite and participant.
The CASE_MANAGER does not resend an Invite whose earlier send is still pending in its outbox (SYNC-20-004).
Each consecutive resend of one Invite to one participant doubles the cooldown before the next, from `ledger.invite_resend_cooldown_seconds` (30 seconds by default) up to `ledger.invite_resend_max_cooldown_seconds` (600 seconds by default) (SYNC-20-005, SYNC-20-006).
A resend commits no ledger entry, because the Invite's emission was ledgered when it was first sent, and it does not change the outcome of the activity that stated the position (SYNC-20-007).

---

## Case seeding

A participant whose replica starts for the first time receives `Announce(VulnerabilityCase)`, not a ledger entry.
This happens after it accepts an `Invite`, or after a `Create(CaseProposal)` is accepted.
The participant holds any `Add(CaseLedgerEntry)` that arrives before the seed as a `HeldLedgerAnnounce`, keyed by `prev_log_hash`.
It replays that `Add` when it can compute the genesis hash from the seeded case (ADR-0059).
While it waits, it sends the CASE_MANAGER one `Reject(CaseLedgerEntry)` with an empty `last_accepted_hash` per case, not one per held entry, and another, under a new id, only for an entry that arrives once 600 seconds have passed (SYNC-15-016, SYNC-15-017).
It records the time of the last one as a `GenesisRejectRecord` and deletes that record when it seeds the case (SYNC-15-021, SYNC-15-023).
A report submitter's replica is seeded by the report receiver's `Create(VulnerabilityCase)` instead (CBT-01-001), and that seed replays the held `Add` the same way (SYNC-15-005).
The report receiver's own seed, the CASE_MANAGER's `Create(VulnerabilityCase)`, replays held entries the same way too.
The receiver and the CASE_MANAGER are separate senders, so the CASE_MANAGER's entries often arrive before that `Create`.
After an `Announce(VulnerabilityCase)` seed, the participant states its position in the seeded case with `Read(<case>/ledger)` ([Read case ledger](#read-case-ledger), SYNC-17-008).
A `Create(VulnerabilityCase)` seed sends no such statement, because SYNC-17-008 covers only the `Announce(VulnerabilityCase)` seed.

- **Pattern:** `AnnounceVulnerabilityCasePattern` in
  `vultron/wire/as2/extractor/_instances.py`.
- **Factory:** `announce_vulnerability_case_activity` in
  `vultron/wire/as2/factories/case/content.py`.
- **Spec:** SYNC-09-001.

Each `Announce(VulnerabilityCase)` carries the case with its `ledgerPosition`: the `logIndex` and `entryHash` of the last ledger entry its case file reflects (SYNC-16-005).
A participant that already holds the case judges the copy by that position.
The participant skips a copy it is already past, or one behind a copy it already holds.
It refuses a copy that names a different entry at an index the participant holds.
A copy at the participant's chain tail replaces the case, position included (SYNC-16-022).

A copy ahead of the participant's chain is held, as the `Announce(VulnerabilityCase)` that carried it, until the chain reaches the copy's position (SYNC-16-007).
Meanwhile the participant sends `Reject(CaseLedgerEntry)` stating the last entry its case has incorporated, to ask for the rest.
Its `inReplyTo` names the `Announce(VulnerabilityCase)` that carried the copy (RF-08-004).
It stores each entry the copy already reflects without applying it, and its case's position stays until it adopts the copy (SYNC-16-023, SYNC-16-024).

The activity and its rendered example are documented under [Announce vulnerability case](case_management.md#announce-vulnerability-case).

---

## See also

- [Case Ledger Synchronization](../../topics/case_lifecycle/case_ledger_sync.md) —
  why the ledger is ordered this way and what the buffering guarantees
- [ADR-0037 — Buffer Out-of-Order Ledger Entries](../../adr/0037-buffer-out-of-order-ledger-entries.md)
- [ADR-0059 — Buffer Pre-Genesis Ledger Entries](../../adr/0059-buffer-pre-genesis-ledger-entries.md)
- Spec: `specs/sync-ledger-replication.yaml` (SYNC-09, SYNC-10, SYNC-14, SYNC-15, SYNC-17)
