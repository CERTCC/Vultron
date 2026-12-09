---
stakeholder_type: [platform-developer]
level: 400
page_type: reference
subject: protocol
description: >
  Wire activities for the Embargo Management message types EP, ER, EA, EV, EJ, EC, ET, EK, and EE, a participant's consent to a proposal, the Case Owner's decision on a proposal, and a participant's withdrawal from the embargo in force.
---

# Embargo Management (EM) Messages

The EM process is global to the case.
A Participant emits an EM message when the case's EM state changes.
The AS2 wire vocabulary **collapses** the revision-negotiation shorthands onto their initial-negotiation counterparts: `EV` is sent as `EP`, `EJ` as `ER`, and `EC` as `EA`.
The EM state context, not a payload field, discriminates them (MSM-02).
`EA`, `EC`, `ER`, and `EJ` are the Case Owner's decision on a proposal (see [The Case Owner's Decision](#the-case-owners-decision)).
A participant's `Accept` or `Reject` of an embargo Invite is that participant's consent, so it carries no shorthand (MSM-02-010).

An embargo is a Vultron `EmbargoEvent`, a subtype of AS2 `Event`, and is sent as `"type": ["EmbargoEvent", "Event"]` ([ADR-0201](../../adr/0201-an-embargoevent-is-a-vultron-extension-type-and-a-subtype-of-event.md), VM-03-005).
A receiver reads that list, in either order, or `"EmbargoEvent"` alone, as an embargo, and does not read a plain `Event` as one (VM-03-006).

An embargo stores its own state beside its terms ([ADR-0212](../../adr/0212-how-embargo-status-and-participant-consent-are-recorded.md)).
Its `status` is one of `PROPOSED`, `ACTIVE`, `REJECTED`, `SUPERSEDED`, `CANCELLED` and `TERMINATED`, and every embargo starts `PROPOSED`.
An activated revision names the embargo it replaced in `replaces`.
A `TERMINATED` embargo holds its `termination`: the `cause`, and a `summary` when one is given (EMB-13-010).
The case's `embargoRegister` is its ordered list of embargoes, each with its own `status`.
An activated revision in a register reads:

```json
{
  "type": ["EmbargoEvent", "Event"],
  "id": "https://example.org/cases/1/embargoes/2",
  "context": "https://example.org/cases/1",
  "published": "2026-03-01T00:00:00Z",
  "endTime": "2026-06-01T00:00:00Z",
  "status": "ACTIVE",
  "replaces": "https://example.org/cases/1/embargoes/1"
}
```

An embargo proposal carries its `EmbargoEvent` inline on the `Invite` that proposes it.
The protocol names `Invite(EmbargoEvent)` as the one form.
A received `Create(EmbargoEvent)` is not a protocol message, and its receiver must not change the case file because of it ([ADR-0137](../../adr/0137-case-records-are-attached-by-one-message-never-created-first.md), VAM-01-019).
The inbox of this implementation recognizes a `Create(EmbargoEvent)`, reports "no use case found" and changes nothing (VAM-01-018).

## Occasions

{% include-markdown "./_occasions/lookup-em.md" %}

{% include-markdown "./_occasions/sections/embargo-proposal.md" %}

- **Triggering transition:** None or Proposed → Proposed ({N,P} → P).
- **Wire form:** `Invite(EmbargoEvent)[target=Actor, context=VulnerabilityCase]`, and no other (MSM-02-001).
- **Invitee:** the Invite's `target` names the invitee, the one actor it is addressed to, as ActivityStreams 2.0 places an Invite's invitee ([ADR-0205](../../adr/0205-invites-use-as2s-slots-and-the-stub-is-the-cases-preview.md), EP-09-010).
  A proposal goes to the CASE_MANAGER alone, so its `target` names the CASE_MANAGER.

{% include-markdown "./_occasions/sections/relay-embargo-proposal.md" %}

- **Recipient:** one Invite per participant other than the proposer, each addressed to that participant alone and naming it in `target`, so its answer names the Invite it received (EP-09-002, EP-09-010).

{% include-markdown "./_occasions/sections/announce-embargo-termination.md" %}

- **Recipient:** every active participant other than the CASE_MANAGER, and every signatory of the ended embargo that no longer receives ledger entries (removed, or at Report Management (RM) `CLOSED`) (EMB-19-003, CM-31-009).
  Each recipient gets its own `Announce`, addressed to it alone, so no recipient learns who else was told.
- **When:** after the termination `Update(EmbargoEvent{status: TERMINATED})` commits, on every termination: the Case Owner's early end, the end time, and a threat signal ([ADR-0212](../../adr/0212-how-embargo-status-and-participant-consent-are-recorded.md)).
- **Object:** the ledgered `Update`, inline exactly as it was ledgered, its author's proof included.
  The `Announce` names that `Update` in `inReplyTo`, and its id is derived from the `Update` and the recipient.
- **Receiver:** a participant that the ledger still reaches takes the end from the ledger entry and changes nothing.
  A signatory that the ledger no longer reaches applies the end from the `Announce`, and only when the CASE_MANAGER sent it (CM-31-010, CM-31-032).

{% include-markdown "./_occasions/sections/announce-embargo-revision.md" %}

- **Recipient:** each signatory of the replaced embargo that no longer receives ledger entries (CM-31-030), each in its own `Announce` addressed to it alone.
- **When:** after a revision that ends no later than the embargo it replaces goes into force.
  A revision that ends later causes no such notice, because those participants never agreed to it.
- **Object:** the ledgered `Update(EmbargoEvent{status: ACTIVE})` that activated the revision, inline exactly as it was ledgered.

{% include-markdown "./_occasions/sections/refuse-embargo-proposal.md" %}

- **Triggering transition:** none in EM.
  The sender's consent to those terms moves to `DECLINED` (MSM-07-004).
- **Who decides:** a participant's `Reject` of the Invite is its own refusal of those terms, the Case Owner's included.
  This `Reject` changes no embargo on the case (see [The Case Owner's Decision](#the-case-owners-decision)).
- **Refusal on a public case:** a receiver answers an `EP` with a `Reject` of the Invite when the case is public, an exploit is public, or attacks are observed (EMB-01-002).
  The `Reject` names the Invite by id.
  The receiver therefore sends the `Reject` even when the Invite named its terms only by URI.
  A receiver sends one `Reject` per Invite and skips a re-delivered Invite.
- **Malformed Invite:** an `EP` that names no `to` recipient, or several, or whose `target` names an actor other than its recipient (EP-09-026).
  The receiver does not answer such an `EP` with a `Reject`.
  The `EP` is received but not understood, so the receiver sends `Create(ProcessingFault)` to the sender.
  An `EP` with no `target` matches no embargo Invite form, so its receiver does not recognize it as an `EP` at all.

{% include-markdown "./_occasions/sections/abandon-embargo-proposal.md" %}

- **Triggering transition:** Proposed → None (P → N) with the last open proposal (EMB-16-001).
- **Why it is sent:** when the case becomes public, an exploit is public or attacks are observed while a proposal is open, the CASE_MANAGER rejects each proposal it received.
  That `Reject` cancels the proposal.
- **Not consent:** a replica distinguishes the CASE_MANAGER's `Reject` from a participant's `Reject` by the `actor` of the activity.
  The CASE_MANAGER never sends a `Reject` of an Invite as its own consent.
  A CASE_MANAGER with a stake in the embargo records its answer as an update of its own consent row.

{% include-markdown "./_occasions/sections/withdraw-embargo-invite.md" %}

- **Triggering transition:** Proposed → None (P → N) with the last open proposal, when the `Undo` withdraws the CASE_MANAGER's own proposal.
  In all other cases, none.
- **Order:** for each abandoned proposal, the cancel comes first: the CASE_MANAGER's `Reject` of a proposal it received, or its `Undo` of one it made itself.
  Then comes an `Undo` of each invitation that the CASE_MANAGER relayed for the proposal.
  These `Undo` activities change nothing more.
  The CASE_MANAGER commits all of them together, or commits none.
- **Who sends it:** only the CASE_MANAGER, which undoes only invitations it sent.
  No use case handles it on receipt.

{% include-markdown "./_occasions/sections/create-embargo-event.md" %}

- **Protocol role:** each embargo that the creation of a case writes, such as the default embargo, is its own ledger entry.
  This entry comes right after the genesis entry of the case and carries the embargo in full ([CLP-07-021](../vultron-spec/requirements/ledger-replication.md#clp-07-021)).
  A replica built from the ledger alone reads the embargo's start and end times from this entry.
- **Who commits it:** only the CASE_MANAGER, as a ledger entry.
  No use case handles it on receipt.
  Each replica stores the embargo from the ledger entry.

{% include-markdown "./_occasions/sections/create-embargo-consent.md" %}

- **Protocol role:** each consent row that the CASE_MANAGER creates is its own ledger entry.
  This entry comes after the act that caused the row and carries the row in full ([CLP-07-021](../vultron-spec/requirements/ledger-replication.md#clp-07-021)).
  A proposal writes an `UNINVITED` row for each participant this way.
- **Who sends it:** only the CASE_MANAGER.
  No use case handles it on receipt: each replica writes the row from the ledger entry.

{% include-markdown "./_occasions/sections/update-embargo-consent.md" %}

- **Protocol role:** each consent row that the CASE_MANAGER changes is its own ledger entry, which carries the changed row in full ([CLP-07-021](../vultron-spec/requirements/ledger-replication.md#clp-07-021)).
  An invitation whose deadline passes unanswered moves to `TIMED_OUT` this way.
  The CASE_MANAGER writes the rows carried over at activation the same way.
- **The CASE_MANAGER's own consent:** a CASE_MANAGER with a stake in the embargo records a change of its own consent as this `Update`, never as a `Reject` of the Invite (MSM-07-017).
- **Who sends it:** only the CASE_MANAGER.
  No use case handles it on receipt: each replica writes the row from the ledger entry.

{% include-markdown "./_occasions/sections/agree-to-embargo-proposal.md" %}

- **Triggering transition:** none in EM.
  The sender's consent to those terms moves to `AGREED` (MSM-07-003).
- **Who decides:** an `Accept` of the Invite is always the sender's own consent to those terms, the Case Owner's included.
  This `Accept` changes no embargo on the case (see [The Case Owner's Decision](#the-case-owners-decision), MSM-07-011).
- **The embargo in force:** an `Accept` or `Reject` may answer an Invite for the embargo already in force, while the sender's consent to that embargo is `INVITED` or `TIMED_OUT` (EP-09-012).
  Examples are a proposal that was activated before the sender answered it, an invitation whose deadline has passed, and a re-invitation after a lapse.
  The answer names that Invite by id.

{% include-markdown "./_occasions/sections/embargo-revision-proposal.md" %}

- **Triggering transition:** Active → Revise (A → R).

{% include-markdown "./_occasions/sections/refuse-embargo-revision.md" %}

- **Triggering transition:** none in EM.
  The sender's consent to the revision moves to `DECLINED`, and its consent to the embargo in force does not change (MSM-07-015).
- **Who decides:** as for proposed terms, the `Reject` is the sender's own refusal (see [The Case Owner's Decision](#the-case-owners-decision)).

{% include-markdown "./_occasions/sections/agree-to-embargo-revision.md" %}

- **Triggering transition:** none in EM.
  The sender's consent to the revision moves to `AGREED`, which binds the sender to nothing new until the Case Owner activates the revision (MSM-07-003).
- **Who decides:** as for proposed terms, the `Accept` is the sender's own consent (see [The Case Owner's Decision](#the-case-owners-decision)).

## The Case Owner's Decision

The Case Owner decides each embargo proposal for the case, so it sends the decision as its own act (ADR-0199).
The proposal already put the embargo on the case's register, so each decision is an `Update` of the embargo that sets its `status`.
To activate a proposal, the Case Owner sends `Update(EmbargoEvent)` with `status` set to `ACTIVE`.
To reject a proposal, it sends `Update(EmbargoEvent)` with `status` set to `REJECTED`.
The object of each activity is the proposed `EmbargoEvent` itself, with its terms as proposed, not the Invite that proposed it.
Its `context` is the case.
Its `inReplyTo` names the proposer's own `Invite(EmbargoEvent)`, so a reader links the decision to the proposal it decides (RF-08-001).
The `inReplyTo` never names an Invite that the CASE_MANAGER relayed from the proposal.
When the CASE_MANAGER proposed the terms itself, the proposer's own Invite is the copy that the CASE_MANAGER sent the Case Owner.
The CASE_MANAGER refuses a decision whose `inReplyTo` is missing or does not name the proposal (MSM-07-040).
An id names the proposal when it is an Invite of the proposal that the CASE_MANAGER holds, or the request that a delegated Invite carries out (CM-24-020).
A participant's consent is an `Accept` of the Invite, so the activation and a consent differ by type.

An `Update` of an embargo changes only its register state: its status, and for an activation its start.
An embargo begins at the moment it is accepted (VP-05-003), so the activation carries the embargo starting at the `Update`'s own `published` time.
An activation whose embargo states no start starts at the `Update`'s `published` time.
The CASE_MANAGER refuses an activation whose embargo states another start, because that start contradicts the `Update`.
The terms of an embargo change only through a revision proposal, so the CASE_MANAGER refuses an `Update` that changes an end time or any other term.

Only the Case Owner may send either activity, and it sends them to the CASE_MANAGER.
The CASE_MANAGER refuses any other sender.
The CASE_MANAGER admits the Case Owner's act as the case ledger entry, and sends no `Accept` and no act of its own for it.
Every participant learns the decision from the ledger.

These two activities carry the shorthands `EA`, `EC`, `ER`, and `EJ`.
The EM state of the case tells them apart: a decision on a revision of the embargo in force is `EC` or `EJ` (MSM-02).
The `Accept` and `Reject` of each Invite record the consent of each participant and carry no shorthand (MSM-02-010).

{% include-markdown "./_occasions/sections/embargo-proposal-acceptance.md" heading-offset=1 %}

- **Triggering transition:** Proposed → Active (P → A), or Proposed → Revise (P → R) while another proposal stays open as a revision (EMB-18-005).

{% include-markdown "./_occasions/sections/embargo-revision-acceptance.md" heading-offset=1 %}

- **Triggering transition:** Revise → Active (R → A), or Revise → Revise (R → R) while another proposal stays open (EMB-18-005).

For both `EA` and `EC`, the activation supersedes the embargo in force, if there is one, in the same register step.
Any other open proposal stays open as a revision.

The Case Owner's own consent to the activated terms is recorded with the activation, as `AGREED`, when it had given no answer to them, or its invitation timed out (MSM-07-028).
A Case Owner that declined those terms cannot activate them.
It first accepts the invitation with `Accept(Invite(EmbargoEvent))`, and then activates the terms, so that each answer is recorded as it was given (MSM-07-037).

When the new terms end no later than the terms they replace, every participant that agreed to the old terms is carried over to the new terms.
When the new terms end later, a participant that has not agreed to them is no longer bound (MSM-07-020).

The CASE_MANAGER refuses an activation once the case is public, an exploit is public, or attacks are observed.
It also refuses an activation whose `EmbargoEvent` is not an open proposal of the case, whose `inReplyTo` does not name the proposal, or whose terms the Case Owner declined.

{% include-markdown "./_occasions/sections/reject-embargo-proposal.md" heading-offset=1 %}

- **Triggering transition:** Proposed → None (P → N), or Proposed → Proposed (P → P) while another proposal is open (EMB-18-005).

{% include-markdown "./_occasions/sections/embargo-revision-rejection.md" heading-offset=1 %}

- **Triggering transition:** Revise → Active (R → A), or Revise → Revise (R → R) while another proposal is open (EMB-18-005).
  On a public case it is Revise → eXited (R → X) instead, as described below (EMB-04-002).

After a rejection, an active embargo stays in force on its current terms (`EJ`), except as described below for a public case.
If no embargo was active, the case has no embargo (`ER`).
While another proposal is still open, the case stays in negotiation.
No participant's consent changes, the Case Owner's included.

If the case is public, an exploit is public, or attacks are observed when the Case Owner rejects the last open revision, the CASE_MANAGER also ends the embargo in the same act (`ET`).
The ledger then holds two entries: the Case Owner's `Update(EmbargoEvent{status: REJECTED})`, which leaves the revision rejected, and the CASE_MANAGER's own `Update(EmbargoEvent{status: TERMINATED})`, which leaves the embargo terminated.
If the CASE_MANAGER refuses the termination, it commits neither entry.

{% include-markdown "./_occasions/sections/embargo-termination.md" %}

- **Triggering transition:** Active or Revise → eXited ({A,R} → X).
  The same register step cancels every open proposal and writes no participant's consent (EP-08-004, MSM-07-025).
- **What it carries:** the embargo inline, with its terms unchanged, its `status` set to `TERMINATED`, and its `termination` (VAM-05-003, ADR-0212).
  The terminated embargo stores that `termination` (EMB-13-010, EMB-13-005).
- **Why it ended:** the `termination`'s `cause` gives the cause, and every termination `Update` names one.
  Its `kind` is `END_TIME_REACHED`, `THREAT_SIGNAL` (with the `signals` `P`, `X` or `A`), `FIX_READY` (with the `vendors` whose readiness made the quorum), `FIX_DEPLOYED`, or `OTHER` (whose account is the `summary`).
  `END_TIME_REACHED` means the embargo reached its end time.
  Every other cause means the embargo ended early (EMB-13-004, EMB-13-011).
  The `termination` also holds `summary`, a human-readable reason that the protocol does not read.
  It names no act: the ledgered `Update` is what ended the embargo, and its `inReplyTo` names the act that caused it (RF-08-005).
  For a `THREAT_SIGNAL` end, that is the status update that set P, X or A (EMB-13-018).
  A receiver does not read the activity's own `content` or `summary` as what ended the embargo (EMB-13-009).
  A receiver refuses an `Update` with no cause, an unknown `kind`, or a missing or malformed detail (EMB-13-012).
- **Who decides:** the Case Owner sends its own `Update` to the CASE_MANAGER.
  The CASE_MANAGER admits it as the ledger entry, with no `Accept` and no `Update` of its own (ADR-0199).
  The Case Owner's `Update` may name `FIX_READY`, `FIX_DEPLOYED` or `OTHER`.
  The CASE_MANAGER records the cause as given.
  Only the CASE_MANAGER's own `Update` may name `THREAT_SIGNAL`.
  A Case Owner reports public awareness, a public exploit or observed attacks as a case status update that sets `P`, `X` or `A`.
  The CASE_MANAGER then ends the embargo with the signals the case carries.
  Each replica copies the `termination` from the ledger entry onto the terminated embargo in its own register.
  A replica never derives a cause from its own case state.
- **At the end time:** when the end time of the embargo in force has passed, the CASE_MANAGER ends that embargo with `END_TIME_REACHED`.
  The CASE_MANAGER does this the next time it handles the case, or when an outside service such as a [Sentinel](../glossary.md) asks it to.
  Whichever of the two comes second finds the embargo already ended and sends nothing.
  An `Update` that claims `END_TIME_REACHED` before the embargo's end time is refused.
- **Who is told:** the CASE_MANAGER's own `Update` is addressed to nobody, because every replica learns of it from the ledger entry.
  After any termination commits, the CASE_MANAGER sends `Announce(<the Update>)` (see [Announce embargo termination](#announce-embargo-termination)).
- **Bound participants that are no longer active:** a signatory that was removed from the case, or that left it and is at RM `CLOSED`, stays bound by the embargo.
  Such a signatory no longer receives ledger entries, so the `Announce` is its only channel.
  It applies the end from the `Announce` only when the CASE_MANAGER sent it.
  A later replay of the ledger entry that carries the same `Update` changes nothing (CM-31-033).

{% include-markdown "./_occasions/sections/embargo-withdrawal.md" %}

- **Triggering transition:** none.
  The EM state of the case does not move.
  The sender's consent to the embargo in force moves from `AGREED` to `DECLINED` (MSM-07-010).
- **Who sends it:** a participant that agreed to the embargo in force.
  The participant sends it to the CASE_MANAGER.
  This `Leave` answers no Invite.
  A participant whose consent was recorded when the case was created, or when the participant joined, can therefore send it too.
- **Open revisions:** every open revision that the sender had agreed to is declined with the `Leave`, because each revision would replace the embargo that the sender left.
- **Refused:** a `Leave` of an embargo that is not in force, from a sender whose consent to it is not `AGREED`, or from the Case Owner, which ends an embargo by terminating it (`ET`).
- **Not a Reject:** a `Reject` of the Invite for the embargo in force, sent by a participant that agreed to it, is refused.
  Withdrawal is this activity (MSM-07-010, MSM-07-014).

## When the CASE_MANAGER Refuses a Message

When the CASE_MANAGER refuses an embargo message because the case cannot take it, the CASE_MANAGER commits nothing.
The CASE_MANAGER tells the sender why with the [refusal notice](faults_and_acknowledgements.md#refusal-notice) (CLP-02-005, CLP-05-001).
The notice is a `Refuse` whose `object` is the refused activity, inline, whose `inReplyTo` names that activity's id, and whose `summary` gives the reason.
The notice goes to the sender alone.
The sender closes its pending request when the notice arrives.

| Message | Refused, with the notice, when |
|---|---|
| `Invite(EmbargoEvent)` (`EP`, `EV`) | the embargo has ended (EM `EXITED`), which admits no proposal. The notice is a `Refuse` of the Invite, which the proposer reads as a refusal, not as a decline (ADR-0196). |
| `Accept(Invite(EmbargoEvent))` | the case held the `EmbargoEvent`, but it is no longer available: it was decided, replaced, canceled or terminated, or its end time has passed, on time or late (CM-18-003, MSM-07-012). When the case holds current terms, a fresh `Invite` to them goes with the notice (EMB-17-003). |
| `Reject(Invite(EmbargoEvent))` | the `EmbargoEvent` is neither the embargo in force nor an open proposal, or the sender agreed to the embargo in force, since withdrawal is `Leave(EmbargoEvent)` (MSM-07-014). |
| `Update(EmbargoEvent{status: ACTIVE})` (`EA`, `EC`) | the `EmbargoEvent` is not an open proposal of the case, or the `inReplyTo` is missing or does not name the proposal (MSM-07-040), or the `Update` changes a term of it (ADR-0199), or the case is public, an exploit is public, or attacks are observed (MSM-07-029, EMB-02-002), or the Case Owner declined the terms. The notice tells the Case Owner to accept the invitation first (MSM-07-037). |
| `Update(EmbargoEvent{status: REJECTED})` (`ER`, `EJ`) | the `EmbargoEvent` is not an open proposal of the case, or the `inReplyTo` is missing or does not name the proposal (MSM-07-040), or the `Update` changes a term of it (ADR-0199), or the termination the rejection would cause is refused (MSM-07-033, MSM-07-032). |
| `Update(EmbargoEvent{status: TERMINATED})` (`ET`) | it claims `END_TIME_REACHED` before the embargo's end time, or the sender is not the Case Owner, or a Case Owner's `Update` names a `THREAT_SIGNAL` cause (EMB-13-008, EMB-13-014). |
| `Leave(EmbargoEvent)` | no embargo is in force, the `EmbargoEvent` is not the embargo in force, the sender's consent to it is not `AGREED`, or the sender is the Case Owner (MSM-07-036). |

Some deliveries get no notice:

- A message that the sender has no standing to send gets the notice only when the sender is a participant of the case that has not left it (CLP-05-010); any other sender gets no answer (HP-01-006, CLP-05-006).
- An `Accept` of an embargo the case never held is answered with `Create(ProcessingFault)` instead, because the sender's view of the case is wrong (MSM-07-039, MSM-05-001).
- A repeat of an answer already recorded, under a new id or the same one, is skipped and gets no notice (CM-13-005).
- A repeated proposal of terms the case already holds is skipped and gets no notice (EP-09-032).
  Its end time equals that of a pending proposal, or, with no revision pending, that of the embargo in force.
  The CASE_MANAGER registers nothing, commits nothing and relays no `Invite`, whoever sent it and whatever its ids.
  The proposer's pending ask for it closes when its timeout window ends (SYNC-11-005).
- An `Invite` or `Accept` that arrives once the case is public, an exploit is public, or attacks are observed is answered with a `Reject` of the Invite instead (EMB-01-002, EMB-02-004).
  The CASE_MANAGER's `Reject` of an `Accept` reaches the participant.
  The participant then closes its pending `Accept`.
- A late `Accept` of an available embargo, the embargo in force or an open proposal before its end time, is recorded in the same way as an on-time `Accept` (EMB-17-002).
  An `Accept` of replaced terms, late or on time, gets the notice and a relayed invitation to the case's current terms — the embargo in force, or the earliest-expiring open proposal whose embargo has not ended when none is in force (EMB-17-003, EP-08-002).
  No invitation is sent when the accepting actor's row for those terms is already `INVITED` or `AGREED` (CM-18-003).
  In a case that holds no such terms, the notice is the only reply (EMB-17-004).
- A failure inside the CASE_MANAGER is not a refusal, and is never answered with a notice.

## Formal messages with no dedicated wire activity

### EK — Embargo Acknowledgment

- **Protocol role:** Acknowledges receipt of an EM message.
- **Triggering transition:** any valid EM message.
- **Wire activity:** none dedicated.
  Acknowledgment of ledger-replicated state is cumulative and implicit through hash-chain continuity.
  A per-message `EK` would be redundant ([ADR-0083](../../adr/0083-formal-message-set-and-as2-vocabulary-are-different-shapes.md)).
- **Formal definition:** [Message Types](../formal_protocol/messages.md#em-message-types).

### EE — Embargo Error

- **Protocol role:** Indicates that a Participant received an unexpected EM message.
- **Triggering transition:** any unexpected EM message.
- **Wire activity:** none dedicated.
  Faults are conveyed by `Create(ProcessingFault)`, `as:Reject`, or `Add(Note)`, partitioned by failure mode ([ADR-0083](../../adr/0083-formal-message-set-and-as2-vocabulary-are-different-shapes.md)).
- **Formal definition:** [Message Types](../formal_protocol/messages.md#em-message-types).
