---
status: accepted-provisional
date: 2026-11-18
created: 2026-11-18
updated: 2026-12-04
revision: 1
status_override: >-
  The maintainer approved this consolidated record on 2026-12-04, in the #6510
  epic run, after it was restated in positive form and Simplified Technical English.
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; ADR-0114, ADR-0116, ADR-0172 (the records this one
  consolidates); ADR-0199, ADR-0205 (live records whose parts on this lifecycle it
  restates); ADR-0203, ADR-0212 (the embargo-end notice); ADR-0093, ADR-0109,
  ADR-0121, ADR-0124; specs/case-management.yaml
  CM-10, CM-11, CM-17, CM-23, CM-24, CM-31; specs/rm-behavior.yaml RMB-14;
  specs/vultron-as2-mapping.yaml VAM-06;
  CONCERN-4006, CONCERN-2257, CONCERN-5574; issues #5661, #6295, #6465, #6511,
  #6697, #6934
informed: []
supersedes:
  - 0114-joining-a-case-stub-invite-inert-participant.md
  - 0116-removing-a-participant-withdraws-entitlement-not-membership.md
  - 0172-an-active-participant-is-not-closed.md
stakeholder_type: [project-contributor]
---

# How a Participant Joins, Becomes Active and Is Removed

## Context and Problem Statement

An actor goes from "invited" to "participating" in a case.
It can stop receiving case content, and the case can remove it and let it back in.
ADR-0114 decided how an actor joins: the stub Invite creates an inert participant record, entitlement to case content is an explicit check, and RM can close from *Received*.
ADR-0116 decided that the removal of a participant withdraws its entitlement and keeps its record.
ADR-0172 then made "active" exclude closed participants, and replaced one statement in each of those two records.
ADR-0199 replaced the removal and reinstatement messages of ADR-0116, and made the Case Owner's invitation its own Invite.
ADR-0203 replaced the embargo-change notices of ADR-0116, and ADR-0212 now states them.
ADR-0205 replaced the stub type of ADR-0114.
ADR-0114 and ADR-0116 also each had a dated in-place correction about the ledger entries from which a replica learns about a new participant.

Thus, a reader could get the full lifecycle only from six records together.
This record states the three decisions that it supersedes as one decision.
It also restates the parts of ADR-0199 and ADR-0205 that apply to the lifecycle.
Those two records stay live for their other decisions.
This record decides nothing that those records did not decide.

How does an actor become a participant, what makes a participant entitled to case content, and what does the removal of a participant change?

## Decision Drivers

- **The CASE_MANAGER tracks an invitee from the time of its Invite**: it knows if the invitee was told, if it answered, and how.
- **Case content goes only to entitled actors**: an entitled actor joined and, while an embargo is in force, is a party to that embargo.
  Many cases have no embargo in force, so entitlement cannot be only "is a signatory".
- **A participant's status is its own declaration** (ADR-0121): no other party writes a judgement that the participant did not make, and a timeout never stands in for one.
- **Removal is a decision that the case makes about a participant.**
  Consent is a statement that the participant makes about itself, so removal is not a consent state.
- **Every change to the case is a message in the ledger**, and a replica copies only what each entry carries (ADR-0124).
- **A receiver classifies an activity by its shape**, so two messages with different meanings have different shapes.
- **A term means what rule authors understand it to mean**: "active" means "can still act and receive new case content", with no qualifier.
- **An embargo binds a participant until the embargo ends**, however the participant stopped receiving case content.
  So the participant must be able to learn when that obligation ends.

## Considered Options

1. **The Invite creates the record; a participant is active only while it has joined, is not removed, is not closed, and is a signatory to an embargo in force; removal is a stored fact that withdraws entitlement.**
2. **Create the record when the invitee accepts, and add recipient filters only.**
3. **As option 1, but delete the record when the invitee declines.**
4. **Delete a removed participant's record, and ledger the deletion.**
5. **Record removal as a `REVOKED` embargo-consent state that only the CASE_MANAGER sets.**
6. **Keep "active" broad, including closed participants, and coin or lint a separate term for "active and not closed".**

## Decision Outcome

Chosen option: **option 1**, because it tracks every invitee from its Invite and makes entitlement one explicit check.
It also records only the judgements that the participant made, and keeps the history of a removed participant in the case.

### Decision details

1. **The Case Owner decides whom to invite, and the CASE_MANAGER's stub Invite creates the participant record.**
   The Case Owner sends the CASE_MANAGER its own `Invite(<case preview>)[target=<invitee>]`, which names the roles of the invitee (CM-17-007, CM-17-027, ADR-0199).
   The CASE_MANAGER admits an Invite only from the Owner (CM-17-026).
   It refuses an Invite that names the CASE_MANAGER or the Owner, and an Invite that names an invitee that joined, is at `CLOSED` or was removed (CM-17-026).
   For a refused Invite, it sends a refusal notice and commits nothing (CM-17-026).
   It commits an admitted Invite as one ledger entry.
   Then it sends the invitee its own stub Invite with the same `object`, `target` and roles, `attributedTo` the Owner and `inReplyTo` the Owner's Invite (CM-17-018, CM-17-019, CM-24-002, CM-24-020).
   When the Owner accepts a participant's suggestion of an actor, the CASE_MANAGER makes the stub Invite from the Owner's `Accept` of the suggestion (CM-17-008, ADR-0199).
   An Owner that holds the CASE_MANAGER role sends the stub Invite itself, as its own act, without `attributedTo` or `inReplyTo` (CM-17-017, CM-24-021).
   When the CASE_MANAGER sends a stub Invite, it creates the invitee's `CaseParticipant` in the same step (CM-11-006).
   The record holds the roles that the Invite names, RM `RECEIVED`, VF `v` for the VENDOR role, and an `INVITED` consent row when an embargo is in force (CM-11-026).
   The Invite names at least one role, and the CASE_MANAGER adds no default role (CM-11-019, CM-11-048 to CM-11-050).
   This is the only place where a vendor participant has `v`.

2. **Every change has a ledger message, and a replica copies it.**
   The ledger holds the wire messages that the actors exchange.
   One trigger can make several entries.
   The Owner's Invite is the entry for the Owner's decision (detail 1).
   The stub Invite is the CASE_MANAGER's `invite_actor_to_case` entry.
   The CASE_MANAGER commits it when the Invite is in its outbox, and a replica applies nothing from it (CM-17-006).
   The CASE_MANAGER seats the record with its own `add_case_participant_to_case` entry.
   This entry is an `Add(CaseParticipant)` with the case as its `target`, and it carries the full record as stored.
   A replica stores the record exactly as the entry carries it, in the list that the `target` names (CM-11-023 to CM-11-025, CLP-07-021).
   The invitee's `Accept` and `Reject` are the entries for their own effects.
   A vendor's VF change is its own status entry.
   A replica applies each entry through the functions that the CASE_MANAGER uses.
   When a replica replays an older entry over a seed, it moves a record only forward (CM-31-037 to CM-31-039).

3. **A participant is active when four conditions are true, and inert otherwise.**
   The conditions are these: it joined, nobody removed it, the case's ledger records no closure for it, and, while an embargo is in force, it is a signatory to that embargo (CM-10-004).
   A participant joins when case initialization seats it (CM-14-001) or when it accepts its stub Invite.
   One case-level check computes the answer from stored facts on demand, and no participant-level property computes part of it under a name that reads as "active" (CM-31-002, CM-31-018, CM-31-019).
   A participant record cannot see if an embargo is in force, because that is case state.
   That is why the check belongs to the case.
   The check runs only in the shared recipient selection that every case-content send uses (CM-10-007).
   Roster membership is not entitlement (CM-17-005).
   A participant becomes inert again when its consent lapses under a newly activated embargo, and active again when it consents (ADR-0093).
   To act on a case, a participant must be active.
   The CASE_MANAGER gets its authority from its role.
   The closure condition comes from ADR-0172, and #5661 builds it.
   Until #5661 lands, CM-10-004 and CM-31-002 state the check with three conditions, and each recipient selection and sender check applies the closure filter itself (CM-23-004, CM-23-018).

4. **Invites reach an inert participant; case content does not.**
   An inert participant receives no ledger entries, case announcements, status broadcasts or embargo announcements.
   The stub Invite and an embargo Invite are not case content.
   They go to an inert participant because it is not yet active, and they reach it unless it was removed (CM-10-009).

5. **The case publishes who is active.**
   The case's `activeParticipants` collection holds exactly the active participants (CM-31-003).
   The `case_participants` collection stays the full roster, which role resolution reads.
   A receiver accepts the collection as a known key and recomputes it (CM-31-020).
   It refuses a supplied value that contradicts its own result (CM-31-021).
   The case publishes no collection of invited, removed or closed participants.
   The roster and the ledger hold that history.

6. **A closed participant is inert, and is owed three deliveries only.**
   It receives the ledger entries that record its own closure, chosen by their subject, and only if it was entitled apart from its closure (CM-23-031).
   It takes its `CLOSED` only from those entries (CM-23-032).
   The CASE_MANAGER answers a `Reject(CaseLedgerEntry)` from it with a replay that holds only those entries (CM-23-048).
   As a signatory, it receives the notice when the embargo that binds it ends or becomes shorter (detail 15).
   It receives only these deliveries, and it can act only on them.

7. **The stub Invite has two replies, and either one shows awareness.**
   `Accept` joins the case and consents to the embargo in force.
   After an `Accept`, RM stays `RECEIVED`, and VF becomes `V` for the VENDOR role.
   When an embargo is in force, the consent row becomes `AGREED`, so the participant is a signatory.
   The CASE_MANAGER records no RM transition from the `Accept` (CM-11-001, PCR-08-012).
   `Reject` is a firm no: RM becomes `CLOSED`, VF becomes `V` for the VENDOR role, and the consent row becomes `DECLINED` when an embargo is in force.
   The record stays, inert (CM-11-007).
   The CASE_MANAGER refuses a `TentativeReject` of a stub Invite (CM-11-028).
   The invitee has seen only the preview, and its judgement of the case answers the full-case Invite (ADR-0121).
   The CASE_MANAGER refuses a reply for an invitee that has no record, reports the reason, and writes nothing (CM-11-018, CM-11-021, CM-11-052).

8. **An unanswered stub Invite expires; the participant does not change.**
   A stub Invite has a reply deadline (CM-11-014).
   When the deadline passes, the Invite closes as an expired ask.
   The record stays inert at `RECEIVED`, and its consent row stays `INVITED`.
   This records the truth: the invitee was told and never answered (CM-11-039, CM-11-040).
   A case-wide "all participants closed" check counts only joined participants (CM-11-041).
   The CASE_MANAGER can re-invite on the same record with a new deadline, and names the earlier Invite in `inReplyTo`.
   It re-invites only a participant that has not joined and is not at `CLOSED` (CM-11-015, CM-11-042, CM-11-043).

9. **A stub Invite outstanding across an embargo change is re-issued.**
   An embargo change is the activation, revision or termination of the embargo in force.
   When an embargo change occurs while a stub Invite is outstanding, the CASE_MANAGER re-issues the stub Invite on the same record.
   The new Invite has the current terms and a new deadline, and names the superseded Invite in `inReplyTo` (CM-11-016, CM-11-044).
   The CASE_MANAGER refuses an `Accept` of a superseded stub Invite, and names the replacement in the refusal.
   It honours a `Reject` of a superseded stub Invite (CM-11-045, CM-11-046).
   Thus, nobody joins on terms that no longer apply, and the superseded Invite needs no `Undo`.
   A revision proposal is not an embargo change of this kind.
   It reaches the invitee as an embargo Invite, and the answer to that Invite records consent and does not join the case (EP-09-002).

10. **Joining starts the ledger replay.**
    When the CASE_MANAGER processes an `Accept` of the stub Invite and the participant is active, it sends `Announce(VulnerabilityCase)` to the participant.
    It also replays the ledger to the participant immediately, with no readiness signal from the participant (CM-11-008, PCR-02-002).
    It relays every open embargo proposal to the joiner (EP-09-011).
    It commits a vendor's VF entry after the case announcement and the backfill (CM-31-041).

11. **The stub Invite's object is the case's preview.**
    Its object is a typed reference that names the case by the case's own id.
    The `preview` of that reference is the case's `CasePreview` (CM-11-013, ADR-0205).
    The preview carries only a summary and, while an embargo is in force, the embargo terms (CM-17-010).
    A receiver tells the stub Invite from the full-case Invite only by the form and type of the object (CM-11-038, MV-10-008).
    ADR-0205 decides how every Invite uses the AS2 slots.

12. **RM closes from *Received*, and every closure is ordinary transitions.**
    The RM transition function permits `R → C`, `I → C`, `A → C` and `D → C`, and it forbids closure from *Valid* (RMB-14-004, RMB-14-008).
    The case records a `Leave` from *Valid* as `V → D → C`.
    Every closure uses only permitted transitions, with no override of the table.
    Each transition is its own status entry, and a replica applies each one as the entry states it (RMB-14-005, RMB-14-009, CM-23-022, CM-23-038).
    A status update never creates a participant: an on-behalf assertion targets an existing participant (ADR-0121).

13. **Removal is a stored fact on a kept record.**
    To remove a participant, the case records a removal fact on its record.
    Removal keeps the record, its status history and the entries that it authored (CM-31-001, CM-31-015, CM-31-016).
    Every actor treats a removed participant as inert (CM-31-017).
    Removal changes no consent row, so a removed signatory stays bound by the embargo that it accepted (CM-31-008).
    A participant that wants to stop taking part leaves the case instead (CM-23).

14. **The Case Owner decides removal and reinstatement, and sends the act itself.**
    The Owner sends the CASE_MANAGER `Remove(<Actor>, origin=<case>)` or `Add(<Actor>, target=<case>)`, which names the actor as a typed reference (CM-31-004, CM-31-011, VAM-06-006, VAM-06-007, ADR-0199).
    An Owner that also holds the CASE_MANAGER role sends the act to itself.
    Ordinary outbox delivery brings the act to its own inbox, and the same received tree admits or refuses it (ADR-0199).
    Each actor has one participant record per case.
    So a reinstatement uses that record again, and keeps the history and consent of the participant.
    The CASE_MANAGER admits an act only from the Owner, and refuses an act that names the CASE_MANAGER, the Owner or an actor that is not a participant.
    It reinstates only a removed participant that joined, so reinstatement is never a way around the stub Invite (CM-31-004, CM-31-036, CM-31-043).
    A refused reinstatement commits nothing, and the CASE_MANAGER answers it with a refusal notice.
    The CASE_MANAGER skips a second removal of a removed participant, and it removes a participant only when the Owner decides it (CM-31-022, CM-31-023).
    The admitted act is the only ledger entry for the change, and a removal gets no `Accept` or `Remove` of its own (CM-31-005, CM-31-024, CM-31-025, CM-31-044).
    The fan-out of the removal entry includes the removed party.
    That entry is the last entry that the removed party receives until a reinstatement (CM-31-027, CM-31-028).
    Then the CASE_MANAGER sends its own `Announce` of the act only to the actor that the act names.
    The `Announce` carries the act inline, names the act in `inReplyTo`, and has an id derived from the act.
    The `Announce` is not ledgered (CM-31-006, CM-31-026, CM-31-044, VAM-06-008, ADR-0199).
    A replica applies the change only from the entry (CM-31-007, CM-31-029, CM-31-045).
    A reinstatement clears the removal fact and does not ask the participant to accept again (CM-31-034, CM-31-035).

15. **Catch-up follows the active check, and a bound participant hears when its embargo ends.**
    Whenever the active check changes from false to true, for any reason, the CASE_MANAGER backfills every entry that the participant did not get, in log order (CM-10-006).
    A removed participant gets no stub, full-case or embargo Invite (CM-31-013).
    A participant reinstated into a case whose embargo in force it has not accepted gets the Invite for that embargo (CM-31-040).
    The ledger fan-out does not reach a signatory that is removed or closed.
    When the embargo that binds such a signatory ends or becomes shorter, the CASE_MANAGER tells it with a notice that carries no other case content (CM-31-009, CM-31-030, CM-31-031).
    ADR-0212 decides what the notice is.
    Every message is point to point: each such signatory receives its own notice, addressed only to it (CM-31-009, CM-31-030).
    A participant whose stream is paused applies such a notice only when it comes from the CASE_MANAGER.
    A later replay of the matching entry changes nothing (CM-31-010, CM-31-032, CM-31-033).
    A termination notice can carry a revision that the paused replica holds but never activated.
    In that case, the replica activates the revision and then terminates it (CM-31-042).
    This notice is the only channel exception to the rule that a participant takes case state from the ledger (RSH-08-003).

### Consequences

- Good, because the CASE_MANAGER sees every invitee from its Invite, including the invitees that decline or never answer.
- Good, because entitlement to case content is one explicit check that every send uses, so a roster change cannot leak content by accident.
- Good, because a rule that says "active participant" excludes participants that left, and the rules that require the deliveries to a closed participant name those deliveries.
- Good, because a removal reaches every replica through the ledger, and the case keeps a complete record of who took part and when.
- Good, because the Case Owner's decision is the ledger entry, so the record shows both who decided and who applied the decision.
- Good, because every closure is an ordinary RM transition.
- Bad, because roster membership no longer means "accepted", and every roster consumer that read it that way had to change.
- Bad, because the RM model gains `R → C`, so it no longer matches the model of the original CERT MPCVD protocol paper.
- Bad, because a participant whose stream is paused receives direct notices that the ledger does not carry, so the tests must check idempotence between the two channels.
- Bad, because the serialized case carries a computed collection that must round-trip, and the collection changes whenever a participant closes.

## Validation

- `test/core/use_cases/triggers/test_actor_triggers.py` covers the Case Owner's Invite, its refusals, and the stub Invite that the CASE_MANAGER makes from it.
- `test/core/use_cases/received/test_stub_invite_replay.py` and `test/core/behaviors/case/test_accept_invite_tree.py` cover the record that the stub Invite creates, its seating entry, and the replies.
- `test/core/use_cases/received/test_invite_resend.py` covers re-invites and re-issue across an embargo change.
- `test/architecture/test_active_participant_recipient_selection.py` and `test/core/behaviors/sync/nodes/test_active_participant_fanout.py` make every case-content send use the shared active check.
- `test/core/states/test_rm_close_from_received.py` covers `R → C` and the absence of `V → C`.
- `test/core/use_cases/received/test_participant_removal.py`, `test/core/use_cases/received/test_participant_reinstatement.py` and `test/core/behaviors/sync/nodes/test_participant_removal_effect.py` cover removal, reinstatement and their replica effects.
- CM-10, CM-11, CM-17, CM-23, CM-31, RMB-14 and VAM-06 carry each rule with its verification.

## Pros and Cons of the Options

### The Invite creates the record; active is computed; removal withdraws entitlement

- Good, because every invitee is tracked, entitlement is one shared check, and removal holds with or without an embargo.
- Bad, because it changes what roster membership means, and many consumers had assumed the old meaning.

### Create the record at acceptance, and add filters only

- Good, because the roster keeps its old meaning.
- Bad, because the case has no record of an invitee before it answers, which is the tracking gap that CONCERN-4006 found.
- Bad, because an on-behalf `v→V` can target only a participant that it mints.

### Delete the record when the invitee declines

- Good, because after a decline the roster holds only actors that joined.
- Bad, because it discards the record that the actor was told and said no.

### Delete a removed participant's record, and ledger the deletion

- Good, because it keeps the literal ActivityStreams sense of `Remove`.
- Bad, because the case loses the participant's history, and its ledger entries name an actor that the roster no longer holds.
- Bad, because reinstatement becomes rejoining, so a participant that never withdrew must accept again.

### A `REVOKED` consent state

- Good, because the content gate already reads consent.
- Bad, because consent gates content only while an embargo is in force, so a revoked participant would receive content again on a case with no embargo.
- Bad, because consent is the participant's own statement, and a case decision on the same state machine makes it easy to confuse `DECLINED` with `REVOKED`.

### Keep "active" broad

- Good, because nothing on the wire changes.
- Bad, because the shorter, more natural term is the wrong one for most rules, and a lint can find the phrase but cannot tell what the author meant.
- Bad, because the published `activeParticipants` would continue to list participants that left.

## More Information

This record supersedes these three records completely:

- [ADR-0114](archived/0114-joining-a-case-stub-invite-inert-participant.md): the record created by the Invite is detail 1, its ledger entries detail 2 (as its 2026-10-09 correction left them), inert and active details 3 and 4, the replies detail 7, expiry and re-invite detail 8, re-issue detail 9, the replay detail 10, the stub detail 11, and `R → C` and on-behalf status detail 12.
- [ADR-0116](archived/0116-removing-a-participant-withdraws-entitlement-not-membership.md): removal as a stored fact is detail 13, the Owner's decision and its entry detail 14, the published collection detail 5, and catch-up and bound participants detail 15.
- [ADR-0172](archived/0172-an-active-participant-is-not-closed.md): "active" excluding closed participants is detail 3, the published collection following it detail 5, and a closed participant's deliveries detail 6.

These parts do not carry forward, because a later record replaced each one before this record:

- ADR-0114's `create_case_participant` entry, `Create(CaseParticipant)`: the seating entry is `add_case_participant_to_case`, `Add(CaseParticipant)` with the case as `target` (CM-11-023, #6295).
- ADR-0114's stub with its own type, id and `caseId`: the stub Invite's object is the case's previewed reference (ADR-0205).
- ADR-0116's `Remove(CaseParticipant)`/`Add(CaseParticipant)` with the case as `target`, and the CASE_MANAGER's separate unledgered notice: the Owner's act names the actor and is announced (ADR-0199).
  ADR-0116's rule that an Owner that is also the CASE_MANAGER posts to its own inbox stays, as ADR-0199 restates it (detail 14).
- ADR-0116's notice table, `Remove(EmbargoEvent)` for a termination and `Announce(EmbargoEvent)` for a shorter revision, with no notice on expiry: the notice is an `Announce` of the act that made the change, sent on every end (ADR-0212).
- ADR-0116 and ADR-0114's statement that RM `CLOSED` is not part of the active check (ADR-0172).

These records stay live for their other decisions.
This record restates only their parts on this lifecycle:

- [ADR-0199](0199-an-actor-sends-the-decision-it-makes-and-offers-only-what-another-decides.md) decides who sends each decision on a case: the Owner's Invite and the stub Invite the CASE_MANAGER makes from it are detail 1, and the Owner's removal and reinstatement acts and their `Announce` detail 14.
- [ADR-0205](0205-invites-use-as2s-slots-and-the-stub-is-the-cases-preview.md) decides how every Invite uses AS2's slots.

Related:

- [ADR-0121](0121-joined-participant-judges-the-case-by-full-case-invite.md) decides how a joined participant judges the case through the full-case Invite, and scopes on-behalf status to existing participants.
- [ADR-0212](0212-how-embargo-status-and-participant-consent-are-recorded.md) decides embargo status and consent, and how an embargo's end reaches a signatory the ledger fan-out does not reach (detail 15).
- [ADR-0093](0093-signatory-declined-pec-transition.md) decides embargo consent and its lapse.
- [ADR-0089](0089-one-participant-status-writer.md) decides the single participant-status writer.
- [ADR-0124](0124-case-is-a-projection-of-its-ledger.md) decides that a replica copies its ledger.
- [ADR-0085](0085-case-lifecycle-boundaries.md) decides the case's lifecycle boundaries.
- `notes/case-joining.md` describes the join model for readers who know the old model.

Generated spec requirements: `case-management.yaml` CM-06, CM-09, CM-10, CM-11, CM-16, CM-17, CM-21, CM-23, CM-25, CM-31 and CM-32; `participant-case-replica.yaml` PCR-02, PCR-06 and PCR-08; `rm-behavior.yaml` RMB-14; `vultron-as2-mapping.yaml` VAM-04 and VAM-06; `embargo-policy.yaml` EP-09; `em-behavior.yaml` EMB-19; `message-validation.yaml` MV-10; `participant-role-management.yaml` PRM-06; `received-status-handling.yaml` RSH-08; `sync-ledger-replication.yaml` SYNC-02 and SYNC-17; `case-bootstrap-trust.yaml` CBT-04; `actor-knowledge-model.yaml` AKM-02; `behavior-tree-integration.yaml` BT-10; `behavior-tree-node-design.yaml` BTND-05; `protocol-asks.yaml` ASK-03; `multi-actor-demo.yaml` DEMOMA-27.
