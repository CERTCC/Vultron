---
title: Joining a Case — Stub Invite, Inert Participant, Full-Case Invite
status: active
kind: guidance
description: >
  Rules for how an actor goes from invited to participating: the stub-Invite
  flow, the one "active participant" predicate, authority to act, edge cases
  (expiry, refusals, re-invite, supersede), and removal and reinstatement, which
  withdraw and restore entitlement without touching membership (ADR-0213).
related_specs:
  - specs/case-management.yaml
  - specs/participant-role-management.yaml
  - specs/rm-behavior.yaml
  - specs/vultron-as2-mapping.yaml
  - specs/participant-case-replica.yaml
  - specs/sync-ledger-replication.yaml
  - specs/received-status-handling.yaml
  - specs/case-ledger-processing.yaml
  - specs/embargo-policy.yaml
  - specs/handler-protocol.yaml
  - specs/case-bootstrap-trust.yaml
  - specs/semantic-extraction.yaml
related_notes:
  - notes/case-communication-model.md
  - notes/case-ledger-authority.md
  - notes/embargo-lifecycle.md
  - notes/participant-embargo-consent.md
  - notes/participant-role-management.md
  - notes/sync-ledger-replication.md
  - notes/stub-objects.md
  - notes/wire-core-boundary.md
  - notes/received-status-authorization.md
  - notes/case-state-model.md
  - notes/participant-case-replica.md
  - notes/demo-ci-scenario-coverage.md
  - notes/activitystreams-semantics.md
  - notes/protocol-event-cascades.md
relevant_packages:
  - vultron/core/participants/recipients
  - vultron/core/participants/stub_reply.py
  - vultron/core/models/case/
  - vultron/core/models/case_participant/
  - vultron/core/models/actor_recommendation_record.py
  - vultron/core/behaviors/case/nodes/invite_participant.py
  - vultron/core/behaviors/case/nodes/on_behalf_guards.py
  - vultron/core/behaviors/case/case_participant_received_tree.py
  - vultron/core/behaviors/sync/nodes/participant_removal_effect.py
  - vultron/core/behaviors/case/nodes/participant_reinstatement.py
  - vultron/core/behaviors/embargo/nodes/reinvite.py
  - vultron/core/behaviors/sender_entitlement/
  - vultron/core/states/rm.py
  - vultron/wire/as2/factories/case/
  - vultron/core/models/events/case_context.py
---

# Joining a Case — Stub Invite, Inert Participant, Full-Case Invite

Decisions: ADR-0213 (joining, inert participants, removal and reinstatement),
ADR-0121 (judging the case). The participant-facing flow is in
`docs/reference/vultron-spec/_participant-lifecycle.md`.

## The flow

| Step | Message | RM | VF (vendor) | Embargo consent | Inert? |
|---|---|---|---|---|---|
| 1 | CASE_MANAGER sends `Invite(VulnerabilityCase preview)[target=Actor]`; record created | `RECEIVED` | `v` | `INVITED` if an embargo is active | yes |
| — | optional on-behalf `v→V` by the Case Manager or Case Owner | — | `V` | — | yes |
| 2a | `Accept(Invite(VulnerabilityCase preview)[target=Actor])` — join, and consent to the active embargo | `RECEIVED` | `V` | `AGREED` if an embargo is active, unless `DECLINED` | **no** |
| 2b | `Reject(Invite(VulnerabilityCase preview)[target=Actor])` — hard no | `CLOSED` | `V` | `DECLINED` if an embargo is active | yes, permanently |
| 3 | CASE_MANAGER sends `Announce(VulnerabilityCase)` and replays the ledger | — | — | — | no |
| 4 | CASE_MANAGER sends `Invite(whole VulnerabilityCase)[target=Actor]` with its ledger position | — | — | — | no |
| 5a | `Accept(Invite(whole VulnerabilityCase)[target=Actor])` (RV) | `VALID` | — | — | no |
| 5b | `TentativeReject(Invite(whole VulnerabilityCase)[target=Actor])` (RI) | `INVALID` | — | — | no |
| 5c | `Reject(Invite(whole VulnerabilityCase)[target=Actor])` (RC) | `CLOSED` | — | — | stops receiving |
| 6 | `Join(VulnerabilityCase)` (RA) / `Ignore(VulnerabilityCase)` (RD) | `ACCEPTED` / `DEFERRED` | — | — | no |

A stub Invite has two replies, not three: accepting a stub is not a judgement of the
case, so there is no `TentativeReject` handler for it.

### One predicate decides "active"

A participant is **active** when it was seated by case initialization (Case Owner,
CASE_MANAGER, reporter — never sent a stub) or accepted the stub Invite, is not
removed, and — only while an embargo is active — is a signatory to it. Many
cases have no active embargo, so "inert until a signatory" is wrong.

- The one check is `VulnerabilityCase.is_active_participant()`, read from the
  replicated `CaseParticipant` record and the case's `active_embargo`, so a replica
  answers as the CASE_MANAGER does. It is computed, never stored (CM-31-002,
  CM-31-018): a stored "joined" property would read as "active" at a send site.
- Every case-content send picks recipients through
  `vultron/core/participants/recipients/` (`case_content_recipients()`,
  `invitation_recipients()`), never at the send site (CM-10-004, CM-10-005). A roster
  entry whose record cannot be read gets nothing (CM-10-007).

### RM `CLOSED` ends content delivery (CM-23-004)

A `CLOSED` participant's replication is assumed to have exited, so it is sent no case
content, except the entries that record its own closure (CM-23-031): it receives every
step up to the one that reaches `CLOSED` and waits for them rather than writing
`CLOSED` itself. Later entries, the CASE_MANAGER's own closure included, reach
only participants not yet closed. The exception never widens entitlement, and the
CM-31-009 embargo notice is the only other message a closed participant gets.
Verify "all participants closed" in the CASE_MANAGER's store
(`vultron/demo/helpers/closure.py`), and check each departing actor's replica only for
its own closure. Closed-skipping is not an option: the one ledger fan-out
(`FanOutLogEntryNode`) uses `ledger_entry_recipients()`, which adds back only the closed
participant the entry is about (`entry_records_own_closure()`), and a replay answering a
closed peer's `Reject(CaseLedgerEntry)` stops at `closed_participant_ledger_cutoff()`.

## Authority to act

Acting on a case — suggest an actor, add a note, change the roster — requires an
*active* participant: no actor acts on content it may not see. An inert participant may
only reply to the Invites addressed to it. A `CLOSED` participant may act on nothing
further, except the two acts below, and is sent no Invites (CM-11-015). The
CASE_MANAGER is held to the predicate as a recipient; its authority to *commit* comes
from its role (CLP-09).

- **A sender at RM `CLOSED` is refused, not just unsent-to (CM-23-018).** The
  `ACTIVE_PARTICIPANT` standing is "active and closure not recorded", asked through
  one shared predicate, `may_act_on_case()` in `core/participants/recipients/`, by
  every guard node for that kind. The bare active check is
  not enough: it leaves `CLOSED` out on purpose, because recipients need it.
  A closed participant would otherwise write to a case it can no longer see
  (CM-23-004), and CM-23-013 stops writes only once the case is fully closed.
- **Two acts stay open to a closed sender.** `Reject(CaseLedgerEntry)` gets a replay
  capped at its own closure entries (`closed_participant_ledger_cutoff()`). Its guard
  stays the bare active check (SYNC-03-005), so its use case declares the
  `LEDGER_PEER` kind, never `ACTIVE_PARTICIPANT`. A repeat of an act that would
  close it again (`Leave`, a `Reject` of its Invite) is `SKIPPED`, with no entry,
  whatever its activity id: the closed-sender door guard asks `closure_recorded()`
  after the post-close boundary (the factory's `closed_sender` argument, with
  `closes=True`), and the handler reads it with `closed_sender_reader`. The Case
  Owner's `Leave` is the exception until the case is fully closed: it closes the
  case too, so a Case Owner whose closure another act recorded still closes an
  open case with its `Leave`
  (`case_owner_completes=True`, CM-23-002). A failed owner `Leave` keeps none of
  its closure (CLP-07-015), so no redelivery has a half-done closure to finish.
  Any other invitee reply from it is `REFUSED` at the same door, which declares
  the refusal (`closes=False`), before its `INVITEE` guard runs. A
  `Reject(Offer(VulnerabilityReport))` on a case is refused from every sender,
  closed or not (CM-23-019).
- **A closed Case Owner holds no `CASE_OWNER` standing.** The factory composes the
  closure check ahead of the role check for that kind (`_case_owner_node()`), and
  leaves `SenderIsCaseOwnerNode` asking the role alone, since the Leave, status,
  suggest-actor and embargo trees read it to pick an arm (CM-23-018). The one
  exception is the owner's `Leave`, whose repeat finishes the case's closure: its
  context sets `closing_case_owner`, so the kind asks the role alone and the
  closed-sender door guard decides the repeat.
- **A repeat is decided by its effect, not its id (ID-05-003).** An act whose effect
  is already in place is a no-op, even under a new activity id: you cannot leave
  twice.

## Edge cases

- **Unanswered stub Invite.** Its `Invite.end_time` is stamped as for a relayed embargo
  Invite (CM-28-012). Expiry is read (`now >= end_time`, on the CASE_MANAGER's copy),
  never recorded: the Invite closes as an expired ask, the record stays inert at
  `RECEIVED`, consent stays `INVITED`, and no entry is written (CM-11-040). The
  `TIMED_OUT` rule (CM-18-002) is for embargo Invites only. Expiry is *stale*
  (ASK-03-002): a late `Accept` still joins and a late `Reject` still closes.
  "All participants closed" counts only participants that joined.
- **Duplicate Accept (CM-17-012).** A stub-Invite `Accept` from a participant whose
  record is joined (seated at case creation, or already accepted) or removed is an
  idempotent skip: no entry, no record or consent change, nothing queued
  (`CheckInviteeNotAlreadyParticipantNode`). Decide it from the participant record
  alone, never from `VultronReplicationState`: the embargo pause and ledger sync
  write that too. A joined participant consents to a later embargo only through that
  embargo's Invite.
- **Refusals (nothing written).** A stub Invite with no roles or no stub summary
  (CM-11-019, CM-17-010); an `Accept` or `Reject` of a stub from an invitee with no
  participant record (CM-11-018, CM-11-021) — never a silent no-op, never creates a
  participant; a full-case Invite reply from a participant that has not joined
  (CM-11-012).
- **No roles means refuse, never default to VENDOR (CM-11-048, CM-11-050).** The
  trigger refuses an Owner's Invite with none, the CASE_MANAGER refuses one that
  arrives (`OwnerInviteRolesAreGrantableNode`), and
  the seating node (`_SeatInertInviteeBase`) enforces the same rule.
- **The Owner's Invite is the decision; the stub Invite is the ask (ADR-0199).** The
  Case Owner sends its own `Invite(<case preview>)[target=<invitee>]` to the
  CASE_MANAGER only (CM-17-007). Both share one wire shape, so the received tree tells
  them apart by path: at the CASE_MANAGER an Invite is the Owner's; anywhere else it is
  the stub. The CASE_MANAGER ledgers the Owner's Invite and makes the stub with
  `attributedTo` = the Owner and `inReplyTo` = the Owner's Invite (CM-17-018), through
  `owner_decided_stub_invite`, which an Owner holding the CASE_MANAGER role runs from
  its trigger with neither field (CM-17-017). Refused with a notice: a sender without
  `CASE_OWNER`, a `target` that is the CASE_MANAGER or the Owner, a removed, joined or
  closed invitee, or no role (CM-17-026). The Owner's `Offer(Actor)` is refused too
  (CM-17-027), so a recommendation is only ever a suggestion.
- **Re-invite.** Same record, fresh stub Invite and deadline, `inReplyTo` the earlier
  stub (CM-11-044 wins over CM-24-020). Refused for a `CLOSED` participant (no rejoin,
  ADR-0085) and for one already joined, before anything is queued or committed
  (`not_invitable_refusal`, CM-11-043). The re-invite arm comes first in
  `owner_decided_stub_invite`, because an inert record is on the roster and needs no
  second one.
- **Embargo changes during the invitation window (CM-11-016).** The CASE_MANAGER
  re-issues an *outstanding* stub (unanswered, unexpired) with current terms, naming
  the one it supersedes. `Accept` of a superseded stub is refused with the replacement
  named; `Reject` of it is honoured. The check compares each stub's embargo with the
  one a new stub would carry, so it runs after any step that may change the embargo,
  and does nothing while a proposal is open. Retracting with `Undo` was rejected
  (ADR-0213).
- **Joining while a proposal is open (EP-09-011).** The admission ends by inviting the
  joiner to each open proposal, attributed to the proposer and ledgered; otherwise a
  longer revision lapses the joiner unasked.
- **Visibility.** An invitee's record is born in a ledger entry, so active participants
  see every invitee, declined or silent ones included.

## Removal and reinstatement

Removal withdraws entitlement; it does not delete the record (ADR-0213, CM-31).

| Step | Message | Ledger | Effect |
|---|---|---|---|
| 1 | Case Owner sends its own `Remove(<Actor>, origin=<case>)` to the CASE_MANAGER (`remove-participant` trigger) | the received `Remove` is the one entry | removal fact set; participant leaves `activeParticipants` |
| 2 | CASE_MANAGER sends the removed actor `Announce(<the Owner's Remove>)` | not ledgered | notice only; the replica records it and writes nothing |
| 3 | Removal entry fans out, the removed party included | — | each replica applies the fact by replay; it is the removed party's last entry |
| 4 | Embargo terminated or shortened while it is removed | not sent to it | `Announce(<the termination or activating Update>)`; its paused replica applies it (ADR-0212) |
| 5 | Case Owner sends its own `Add(<Actor>, target=<case>)` (`reinstate-participant` trigger, CM-31-011) | the received `Add` is the one entry | fact cleared; backfill from the removal entry on (CM-10-006); `Announce(<the Owner's Add>)` to the actor |

- **Only the Case Owner decides, and names the actor.** The act names the actor as a
  typed reference, never its record (ADR-0199); the CASE_MANAGER finds the record
  through `actor_participant_index` (CM-19-003). It refuses anyone else, and a move
  naming itself or the Case Owner; it sends no `Accept`, makes no act of its own, and
  never removes on its own. Self-removal is `Leave(VulnerabilityCase)`.
- **Consent is untouched.** A removed or departed signatory stays bound and gets the
  direct embargo-ending notices (CM-31-009).
- **Removal is not deletion and not a consent state.** Keep the record in
  `case_participants`; never model removal as a PEC value — an embargo reset would
  erase it, and with no embargo the content gate ignores consent.
- **The fact is `CaseParticipant.removal_activity`** (written by `record_removal`,
  cleared only by `clear_removal`). `VulnerabilityCase.active_participants` applies the
  predicate to inline records; the AS2 dump omits it while any roster entry is a bare
  reference, and persistence never stores it.
- **Removal and reinstatement share one frame.** Both received trees
  (`create_remove_case_participant_received_tree`,
  `create_add_case_participant_received_tree`) declare the manager path alone, so
  any other receiver refuses the act at the path stage (HP-01-038). They run the
  sender guard (Case Owner only, HP-01-008), the admission guards, the guarded
  commit, then the effects and the `Announce`, built on `ParticipantMoveGuardNode`
  / `ParticipantMoveEffectNode` / `EmitAnnounceAdmittedActNode`. The named actor
  is the `/participant_actor_id` key the runner seeds (BT-25-007). A guard failure
  is `REFUSED` with a refusal notice, except a repeat of an `Add` the ledger
  already records, which `ActivityNotYetLedgeredNode` skips first. The replica
  records the `Announce` (`ANNOUNCE_ADMITTED_ACT`) and writes nothing; the entry is
  replayed by the apply nodes, which resolve the record by the actor.
- **A reinstatement request never seats a member** (CM-31-036). It is refused for
  a participant not removed or never joined. An acceptance of a stub Invite adds no
  record (CM-31-012): the record was added when the Invite went out (CM-11-023), and
  replicas learn of the new member from the entries for the messages exchanged
  (ADR-0213).
- **Catch-up follows the active check.** The reinstatement entry is withheld while the
  participant is still removed and recorded in its pause (`embargo_paused_from_index`);
  `BackfillAdmittedParticipantsNode` then sends every entry from that index, so the
  chain has no gap. A participant reinstated without consent to the active embargo
  stays inert and is re-invited to it (EMB-17-003).
- **A removed participant is asked nothing.** `invitation_recipients` omits it; the
  re-invite and reinstatement Invites check their recipient; both suggest-actor trees
  refuse it before the commit; a replayed `Accept(Invite)` from it is a silent skip
  (CM-17-012).
- **Embargo-ending notices.** The decision is `embargo_ending_notice`: every
  termination, the end time included, owes `Announce(<the Update>)` to
  `embargo_end_recipients`; a revision ending no later owes `Announce(<the activating
  Update>)` to `embargo_ending_notice_recipients`; a longer revision owes nothing
  (ADR-0212). Every CASE_MANAGER path that ends or replaces the embargo brackets its
  EM write with the `embargo_ending_notice_nodes` pair, under the manager gate. One
  `Announce` per act and recipient, addressed to that recipient alone (every message
  is point to point), its id derived from both, never ledgered. A withheld replica
  bound by no embargo records the `Announce` and applies nothing.

### Entries on the stub Invite path

| What happens | Entry | A replica |
|---|---|---|
| the CASE_MANAGER admits the Case Owner's Invite | `invite_actor_to_case`, the Owner's Invite | applies nothing |
| the CASE_MANAGER sends the stub Invite | `invite_actor_to_case`, its own Invite | applies nothing |
| the CASE_MANAGER creates the inert record and adds it to the case | `add_case_participant_to_case`, `Add(CaseParticipant)` with the case as `target` | stores the record carried in the case `target` names |
| the invitee sends `Accept(Invite(VulnerabilityCase preview)[target=Actor])`: consent signed, joined | `accept_invite_actor_to_case`, the Accept itself | applies the same writes, `updated` = the Accept's `published`; fails if it holds no record |
| VF to `Vf` (VENDOR role only) | `add_participant_status_to_participant` | stores the status |
| the invitee sends `Reject(Invite(VulnerabilityCase preview)[target=Actor])`: consent `DECLINED` | `reject_invite_actor_to_case`, the Reject itself | applies the same write |
| the record closes (RM `CLOSED`, vendor `Vf`) | `add_participant_status_to_participant` | stores the status |
| expiry | none | nothing changed (CM-11-040) |

- The CASE_MANAGER and the replica apply the same writes
  (`core/participants/stub_reply.py`), storing what the entry carries; the replica
  derives nothing (ADR-0103, CLP-15-007). The consent row each reply states
  (`joiner_agreement`, `joiner_decline`) is written through the one apply function,
  never by a consent transition on the replica's own row (CM-23-016, #4718).
- Entries are built from the objects the CASE_MANAGER stored, so ids and times match.
- The Accept's VF status is committed after the announce and backfill, so it reaches
  the invitee after its case seed (#2898). The seed waits for its chain, so replay from
  genesis is stored before it (SYNC-16-023); each write still moves forward only
  (CM-31-038).
- VF is vendor-only: no other role's record, status or entry carries one.
- Who recommended whom on the `Offer(Actor)[target=VulnerabilityCase]` path is not on
the case and
  has no entry: it is case bookkeeping, an `ActorRecommendationRecord` in the
  CASE_MANAGER's own store, so no replica holds it (CLP-07-014, #4448).

## Vocabulary: `Offer` versus `Invite`

`Offer` means "take this" (`Offer(VulnerabilityCase)` is ownership transfer); `Invite`
means "take part in this". AS2 defines `Invite` as a specialization of `Offer`. Keep the
distinction in new messages: we accept offers and invitations, never bare objects.

## Pitfalls

- **A joined participant judges the case only by answering the full-case Invite**,
  never the original `Offer(VulnerabilityReport)` or the report triggers (CM-11-020,
  ADR-0121). The check keys on `joined`, not on embargo consent (CM-11-036).
- **A status update never creates a participant.** An on-behalf assertion about a
  non-participant is refused before any write (PRM-06-006).
- **Do not hold the ledger replay until the full-case Invite is accepted.** The history
  is part of what the participant judges, and an `INVALID` participant keeps receiving
  updates (`INVALID` is not `CLOSED`). No readiness handshake: the Accept is the signal,
  and buffering (SYNC-14, SYNC-15) covers the rest.
- **A full-case Invite that arrives before the Announce waits at the inbox.** It is
  case-scoped, so the defer check holds it until the Announce creates the replica
  and the inbox replays the held messages, or until the hold expires (CBT-03-003);
  the CASE_MANAGER then resends it (SYNC-20-001). So its tree must not declare the
  no-case path (CM-11-033, HP-01-041). The stub-Invite trust anchor decides only
  whether the Announce may create the replica (PCR-03-004). Do not exempt a message
  from deferral to let the anchor judge its sender: it is the stub Invite's alone
  (#5793). Only the Announce creates the replica: a full-case Invite never does,
  whatever its `object` carries once Invites use AS2's slots (#6244).
- **The full-case Invite's ledger position is a floor, not a pin.** The reply carries
  the participant's own position, at or beyond it; pinning would make every reply on a
  busy case stale. The CASE_MANAGER reads the floor from its own stored Invite.
- **A reply's RM move follows the shared declaration rule (RSH-06-006).** Forward moves
  are recorded, backward moves refused before the receipt commit, restatements
  `SKIPPED`; see [received-status-authorization](received-status-authorization.md).
- **The full-case Invite's position is its `ledgerPosition`** (VAM-04-011,
  SYNC-18-001); its `object` is the whole case and its `target` the participant
  (ADR-0205). The extractor refuses
  a missing or non-parsing one (SYNC-18-015). A stored stub Invite states the
  CASE_MANAGER's tail too, but sets no floor (`stored_invite_floor`). An empty ledger
  is `logIndex` -1 with the case's `genesisHash` (CLP-08-004).
- **Resolve the case from the Invite's `object` id, never from the stub.** Both case
  Invites name the case in `object` and the invitee in `target` (ADR-0205): a reply
  reads the nested Invite's `object` id and `target`. Stub-Invite reply patterns
  match only the previewed-reference form (`object_form=PREVIEWED_REFERENCE`),
  full-case ones only the whole case (`WHOLE_OBJECT`, SE-01-009).
