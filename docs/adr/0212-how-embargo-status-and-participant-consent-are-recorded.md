---
status: accepted-provisional
date: 2026-11-18
created: 2026-11-18
updated: 2026-12-08
revision: 3
status_override: >-
  The maintainer approved this consolidated record on 2026-12-04, in the #6510
  epic run, and on the same day asked for its text to be restated in positive
  form and Simplified Technical English, with no change in meaning. Revision 2
  edits it in place, not superseded, for Idea #6615 (PR #6646, ADR-0215), whose
  decision the maintainer approved on 2026-11-18: consent is a table on each
  participant status, and the register gives "not asked".
  The maintainer approved the re-applied text of this revision on 2026-12-07, in the #6510 epic run.
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; ADR-0122, ADR-0130, ADR-0180, ADR-0202, ADR-0203 (the records
  this one consolidates); ADR-0113, ADR-0116, ADR-0124, ADR-0152, ADR-0175,
  ADR-0199, ADR-0201, ADR-0222, ADR-0224; specs/case-management.yaml CM-10,
  CM-18, CM-31; specs/message-semantics-mapping.yaml MSM-07;
  specs/embargo-policy.yaml EP-05, EP-08, EP-09; specs/em-behavior.yaml EMB-13, EMB-16, EMB-17, EMB-18, EMB-19;
  issues #6481, #6482, #6483, #6510, #6625, #6626, #6421, #6663; Idea #6615 and
  ADR-0215 (for revision 2)
informed: []
supersedes:
  - 0122-per-embargo-participant-consent.md
  - 0130-em-is-computed-from-the-embargo-register-under-the-em-transition-table.md
  - 0180-the-case-owner-adds-an-embargo-to-the-case-and-answers-a-proposal-by-pointing-at-it.md
  - 0202-an-embargo-stores-its-own-status-and-the-register-is-the-cases-ordered-list-of-embargoes.md
  - 0203-an-embargos-end-is-an-update-of-the-embargo-announced-to-every-signatory.md
partially_supersedes:
  - 0048-pec-no-embargo-is-absence-not-pre-consent.md
  - 0091-rename-pec-no-embargo-to-unbound.md
  - 0093-signatory-declined-pec-transition.md
  - 0116-removing-a-participant-withdraws-entitlement-not-membership.md
  - 0118-pec-expired-and-unbound-exited-states.md
stakeholder_type: [project-contributor]
---

# How Embargo Status and Participant Consent Are Recorded

## Context and Problem Statement

A case can have several embargoes during its life: proposals, the embargo in force, revisions that replace it, and embargoes that were rejected, cancelled or ended.
Each participant answers each of them, and the embargo management (EM) state of the case follows from all of them.

Five records decided how the case holds and sends these facts.
ADR-0122 replaced a scalar consent state and an accepted-embargo list, which disagreed.
In their place, it put an embargo register on the case and one consent row per participant and embargo, and it derived EM from the register.
ADR-0130 kept the EM transition table as a rule that every register change obeys, and set the moves when several proposals are open.
ADR-0180 made the Case Owner's activation an `Add` that names the proposal it answers, and refused an activation from an owner that had declined.
ADR-0202 moved the status, revision link and termination of each embargo onto the embargo.
ADR-0203 made the end of an embargo an `Update` of the embargo, announced to every signatory.
ADR-0202 and ADR-0203 reached `accepted-provisional` when their shapes were built and tested.
ADR-0122 alone reached revision 7 through edits in place.
Each later record replaced part of the records before it, and ADR-0199 changed the owner's decision messages again.
Thus, a reader could get the current rule only from the five records and part of ADR-0199 together.

This record states those decisions as one decision.
It decides nothing that those records did not decide.
Its storage and message shapes are the shapes that #6481, #6482, #6483 and #6625 built.

What records hold the embargoes of a case and the consent of each participant to them, so that every state is named and stored once, and which messages change those records?

## Decision Drivers

- **One fact, recorded once.** Two records of the same fact can disagree, and they did (Concern #3884).
- **Every fact about an object is on that object**, so a message about the object can state the change.
- **Every state that a machine can be in is named and written**, and each state comes only from a written record.
- **The case keeps everything that happened to it**, including every embargo proposed on it.
- **The EM state machine stays the protocol's model**: the way its state is stored must not break it, and a defect underneath must show as a refused change.
- **The content gate must continue to answer exactly "is this participant bound by the embargo in force?"** (CM-10-004).
- **Agreement to N days is agreement to every shorter period** (EP-05).
- **Each message means one thing, whoever sends it**, and its verb says what was done.
  The only act that a receiver tells apart by its sender is the CASE_MANAGER's own `Reject` of a proposal, which abandons the proposal (MSM-07-016).
- **An actor sends the decision it has the authority to make as the act itself**, and the CASE_MANAGER admits or refuses it (ADR-0199).
- **The case can be rebuilt from its ledger** (ADR-0124): a committed protocol message causes every change, and replicas only copy entries.
- **Before 1.0 there is one protocol and one storage version**, so a replaced shape is removed (ADR-0175).

## Considered Options

1. **Embargoes carry their own status in an ordered register on the case; the consent of each participant is a table on its status, and the register gives "not asked"; EM is computed from the register under the EM transition table; the Case Owner's decisions and an embargo's end are each an `Update` of the embargo.**
2. **Keep the hybrid**: a scalar consent state plus a list of accepted embargoes, with reconciliation rules.
3. **Make the accepted-embargo list authoritative** and drop the scalar.
4. **Consent rows with "not asked" as a missing row, and EM as its own machine** (ADR-0122 revision 1).
5. **The derivation table as EM's only rule**, with no EM transition table.
6. **The register keeps each embargo's status beside it**, or the register entry becomes an addressable object of its own.
7. **The owner decides by `Accept`, `Add` or `Reject` of the embargo with the case as `target`**, and an embargo ends by `Remove(EmbargoEvent)` with its reason in `content`.

## Decision Outcome

Chosen option: **option 1**, because it is the only option in which every state is named and stored once.
In option 1, EM, "signatory" and "lapsed" are reads that cannot disagree with what they read, and every message about an embargo is true of its sender.

### Decision details

1. **The case's embargo register is its ordered list of embargoes.**
   Every embargo proposed on the case is appended to the register and stays there (ADR-0202).
   In addition to its terms, each embargo stores its `status`, the embargo that an activated revision `replaces`, its termination after it is terminated (detail 7), and its start, which its activation sets to the moment it was accepted (VP-05-003).
   A copy of the case carries the list, with each embargo in a form that an object slot allows.

   | Status | Meaning |
   |---|---|
   | `PROPOSED` | An open proposal, awaiting the Case Owner's decision. |
   | `ACTIVE` | In force. |
   | `REJECTED` | The Case Owner declined the proposal. |
   | `SUPERSEDED` | Was in force; a revision replaced it. |
   | `CANCELLED` | Closed with no owner decision, because the embargo question became moot. |
   | `TERMINATED` | Was in force when the case's embargo ended. |

   | Register step | Change |
   |---|---|
   | `PROPOSE` | a new embargo, `PROPOSED` |
   | `ACTIVATE` | `PROPOSED → ACTIVE` |
   | `REJECT` | `PROPOSED → REJECTED` |
   | `SUPERSEDE` | `ACTIVE → SUPERSEDED`, in the same step as another embargo's `ACTIVATE` |
   | `TERMINATE` | `ACTIVE → TERMINATED`, recording the termination |
   | `CANCEL` | `PROPOSED → CANCELLED`, in the same step as a `TERMINATE`, or on a threat signal while no embargo is `ACTIVE`, by the CASE_MANAGER's `Reject(Invite(EmbargoEvent))` or `Undo(Invite(EmbargoEvent))` (EMB-16-001) |

   `REJECTED`, `SUPERSEDED`, `CANCELLED` and `TERMINATED` are final.
   Every step keeps four invariants, and the case refuses a step that would break one:
   1. At most one embargo is `ACTIVE` or `TERMINATED`: the two statuses share this limit.
   2. A `SUPERSEDED` embargo exists only together with exactly one `ACTIVE` or `TERMINATED` embargo.
   3. No embargo is `PROPOSED` while one is `TERMINATED`.
   4. After a step leaves an embargo `TERMINATED`, no later step adds or changes an embargo.

   A step is the whole change that one act causes.
   So a `TERMINATE` and the `CANCEL` of every open proposal are one step, and the case checks them together (EP-08-004).
   An open proposal leaves `PROPOSED` only by the owner's activation or rejection, or by `CANCEL` when the question becomes moot.
   When the owner activates one proposal, every other proposal stays open as a revision of the embargo in force.
   So the answers that participants already gave to those proposals stay valid.
   Prose qualifies the shared words: "`EM.ACTIVE`" for the case, "status `ACTIVE`" for one embargo.

2. **EM is computed from the register, under the EM transition table.**
   The case gets EM only by computation from the register.

   | `ACTIVE` | `PROPOSED` | `TERMINATED` | EM |
   |---|---|---|---|
   | 0 | 0 | 0 | `NONE` |
   | 0 | ≥1 | 0 | `PROPOSED` |
   | 1 | 0 | 0 | `ACTIVE` |
   | 1 | ≥1 | 0 | `REVISE` |
   | 0 | 0 | 1 | `EXITED` |

   Every register step maps to one EM trigger: `PROPOSE` to `propose`, `ACTIVATE` to `accept`, `REJECT` and a threat-signal `CANCEL` to `reject`, and `TERMINATE` to `terminate`.
   The EM move that a step causes must be one of the moves in the table for that trigger (EMB-18-005).
   The case admits a step only when its EM move is in the table.
   It refuses any other step with no write, at the same point where it refuses a broken invariant, so the CASE_MANAGER and every replica apply the check in the same way (EMB-18-013).

   | Trigger | Source → Destination |
   |---|---|
   | `propose` | `NONE → PROPOSED`, `PROPOSED → PROPOSED`, `ACTIVE → REVISE`, `REVISE → REVISE` |
   | `reject` | `PROPOSED → NONE`, `PROPOSED → PROPOSED`, `REVISE → ACTIVE`, `REVISE → REVISE` |
   | `accept` | `PROPOSED → ACTIVE`, `PROPOSED → REVISE`, `REVISE → ACTIVE`, `REVISE → REVISE` |
   | `terminate` | `ACTIVE → EXITED`, `REVISE → EXITED` |

   EM leaves `PROPOSED` or `REVISE` only when the last open proposal is off the table.
   After a case has had an embargo in force, its EM never returns to `NONE` or `PROPOSED`.
   `CaseStatus` keeps an EM field as a copy that the case stamps from the register.
   A received status can only report EM, and the case refuses a status that asserts a different EM (RSH-09-005).

3. **Each participant holds one consent row for each embargo that it was asked about, in a table on each of its statuses.**
   Each `ParticipantStatus` carries the consent table of its participant (CM-18-001, ADR-0215).
   The table holds one row for each embargo that the participant was invited to, answered or carried over to.
   A row holds the id of the embargo, the consent state and an RSVP deadline.
   Each new status copies the table forward from the previous status, so the latest status holds the whole consent of the participant.
   When an embargo is in the register but has no row in the table, the participant was not asked about it, and its consent is `UNINVITED`.
   The register lists every embargo, so this read is complete.
   A proposal or a new participant record writes a row only for a participant whose consent it changes.
   A row carries the RSVP deadline of its invitation only while it is `INVITED`.
   So a participant can hold concurrent invitations, each with its own deadline.

   | State | Meaning |
   |---|---|
   | `UNINVITED` | Not asked about this embargo: the table has no row for it. The start state. |
   | `INVITED` | Asked; no answer yet. |
   | `AGREED` | Agreed: explicitly, as its proposer, by seeding, or by carry-over. |
   | `DECLINED` | Refused it, or withdrew from it. |
   | `TIMED_OUT` | Invited, and the RSVP deadline passed with no answer. Not a refusal. |

   | Trigger | From | To |
   |---|---|---|
   | `INVITE` | `UNINVITED`, `DECLINED`, `TIMED_OUT` | `INVITED` |
   | `AGREE` | `UNINVITED`, `INVITED`, `DECLINED`, `TIMED_OUT` | `AGREED` |
   | `DECLINE` | `UNINVITED`, `INVITED`, `AGREED`, `TIMED_OUT` | `DECLINED` |
   | `TIME_OUT` | `INVITED` | `TIMED_OUT` |
   | `CARRY_OVER` | every state except `AGREED` | `AGREED` |

   Asking again does not undo an answer, so `AGREED` refuses `INVITE` (CM-18-004).
   `AGREE` from `DECLINED` occurs only when the participant changes its own answer.
   Seeding and joining are not answers that the participant gave, so they leave a declined row declined.
   Only the activation of a revision that ends no later than the embargo it replaces causes `CARRY_OVER`.
   It applies to each participant whose row for the replaced embargo is `AGREED`, also when that participant's row for the revision is declined (EP-05-003).
   The activation of a longer revision carries no participant over (EP-05-001).
   When a deadline passes, only the row of that invitation times out (CM-18-002).
   A row for an embargo in a final status accepts no trigger.
   The CASE_MANAGER answers a late answer to terms that are no longer current with an invitation to the current embargo (EMB-17).
   A late joiner stays `UNINVITED` on embargoes that are no longer in force.
   It gets an invitation only to the embargo in force and to open revisions.

4. **Signatory and lapsed are reads, not states.**
   A participant is a **signatory** when its row for the `ACTIVE` embargo is `AGREED`, and the content gate reads this (CM-10-004).
   A participant has **lapsed** when an embargo is `ACTIVE`, its row for that embargo is neither `AGREED` nor `DECLINED`, and one more condition is true.
   For that condition, follow `replaces` back from the `ACTIVE` embargo to the first embargo whose row is `AGREED` or `DECLINED`: that row must be `AGREED`.
   Thus, the participant was bound, and the embargo in force then became something that it did not agree to.
   No consent row records a lapse or an exit (CM-18-016).
   After termination, no participant is a signatory and no participant has lapsed.

5. **Participants answer invitations; the Case Owner decides for the case by updating the embargo.**
   - `Invite(EmbargoEvent)` proposes a new embargo with `PROPOSE`.
     It sets the proposer's row with `AGREE` and each invitee's row with `INVITE`, and it relays through the CASE_MANAGER (ADR-0113).
     An `Invite` for an embargo already in the register re-invites, invites a late joiner, or makes the fresh invitation of EMB-17.
     That `Invite` moves only the invitee's row.
   - `Accept(Invite(EmbargoEvent))` and `Reject(Invite(EmbargoEvent))` from a participant are always the sender's own consent, also when the sender is the Case Owner.
     They cause `AGREE` or `DECLINE` on the sender's row, and no register change (MSM-07-003, MSM-07-004, MSM-07-011).
     The CASE_MANAGER's own `Reject` of a proposal records no consent: it abandons the proposal (MSM-07-016, EMB-16-001).
     The CASE_MANAGER refuses a `Reject` from an `AGREED` row on the embargo in force, because the exit from an embargo that binds a participant is withdrawal (MSM-07-014).
     A proposer holds no invitation to its own proposal, so the CASE_MANAGER refuses its `Reject` of that proposal.
     The proposer withdraws the proposal with `Undo(Invite(EmbargoEvent))` (MSM-07-038, ADR-0152).
   - `Leave(EmbargoEvent)` that names the embargo in force is withdrawal.
     It causes `DECLINE` on the sender's `AGREED` row for that embargo, and on the row of each open proposal that the sender agreed to (MSM-07-010, MSM-07-034).
     It needs no Invite, so a reporter or joiner that became a signatory without an answer to an Invite can use it.
     The CASE_MANAGER refuses it from the Case Owner, which ends an embargo instead (MSM-07-036).
   - The Case Owner puts a proposal in force with its own `Update(EmbargoEvent)` that sets `status` to active.
     It rejects a proposal with its own `Update(EmbargoEvent)` that sets `status` to rejected.
     Each `Update` names in `inReplyTo` the `Invite(EmbargoEvent)` that the proposer itself sent (ADR-0199, #6626).
     The CASE_MANAGER admits either `Update` only from the Case Owner and only for an open proposal.
     It refuses activation while the case is public, exploited or attacked (EMB-02-002).
     An `Update` of an embargo changes its status, its start when it is activated, and its termination when it ends.
     The terms of an embargo change only through a revision proposal.
   - Activation is `ACTIVATE`, with `SUPERSEDE` of any embargo in force, and with `CARRY_OVER` as detail 3 says.
     When the owner's row holds no answer that the owner gave (`UNINVITED`, `INVITED` or `TIMED_OUT`), activation records the owner's `AGREE`.
     Activation leaves an `AGREED` row as it is.
     The CASE_MANAGER refuses activation when the owner's row is `DECLINED`.
     The owner accepts the invitation first, so the ledger records each answer as the owner gave it (MSM-07-037).
   - Rejection is `REJECT` and changes no consent row (MSM-07-031).
     The owner can reject a proposal whatever its own answer is.
   - Case initialization seeds the `AGREE` of the Case Owner and of the reporter on the default embargo.
     The `Accept` of the full-case Invite seeds the `AGREE` of the joiner (CM-14-003, CM-14-005, ADR-0121).
   - When the RSVP deadline of an invitation passes, the case commits an entry, and that entry is `TIME_OUT` on that row (CM-28-009).

6. **A threat signal ends the embargo, or abandons the proposals.**
   A committed case status that sets P, X or A has one of two effects.
   With an embargo in force, it terminates that embargo with a `THREAT_SIGNAL` cause and cancels every open proposal.
   With no embargo in force, it cancels every open proposal (EMB-16-001).
   With no embargo in force, the CASE_MANAGER cancels a proposal that it received with its `Reject(Invite(EmbargoEvent))`, and a proposal that it made with its `Undo(Invite(EmbargoEvent))`.
   Then it sends its `Undo(Invite(EmbargoEvent))` of each Invite that it relayed for that proposal (EMB-16-001).

7. **An embargo's end is an `Update` of the embargo, with its termination.**
   An embargo ends with an `Update(EmbargoEvent)` that sets `status` to terminated and records its termination.
   The termination holds the cause, the act that caused the end when known, and a human-readable reason in `summary`, which the protocol does not read (ADR-0203).
   A cause is an object discriminated on `kind`, and each kind has its own details, so a new cause is a new kind.
   The kinds are: end time reached; `THREAT_SIGNAL`, with the signals that ended the embargo; `FIX_READY`, with the vendors whose readiness made the quorum; `FIX_DEPLOYED`; and `OTHER`.
   End time reached is a cause like the others, so the termination carries no separate end-time-or-early value (#6421).
   The parser refuses a termination that has no cause (EMB-13-011, EMB-13-012).
   The CASE_MANAGER ledgers every such `Update`.
   The CASE_MANAGER makes its own `Update` when it ends an embargo at its end time or on a threat signal.
   It addresses that `Update` to no actor, and tells the participants with the `Announce` of detail 8.
   Only the CASE_MANAGER names `THREAT_SIGNAL`, and it reads the signal from the P/X/A state of the case.
   The Case Owner can delegate the end of the embargo to the CASE_MANAGER (ADR-0118, EMB-03-003).
   For an early end, the Case Owner sends its own `Update` to the CASE_MANAGER.
   The CASE_MANAGER records the Owner's cause as the Owner's claim, and admits the `Update` as the ledger entry, with no `Accept` and no `Update` of its own.
   It can also refuse the `Update` with a refusal notice, in the same way that it refuses a `THREAT_SIGNAL` cause from the Owner (EMB-13-013, EMB-13-014).
   Two requests can make an embargo reach its end time: the CASE_MANAGER's lazy check, or an outside request such as a Sentinel.
   Both requests use one idempotent path: a request that arrives after the end commits nothing, and gets the answer that the end is already done (EMB-13-003, EMB-13-006, EMB-13-007).
   The CASE_MANAGER refuses an end-time termination claimed before the end time, and a replica that replays it also refuses it (EMB-13-008).
   The end runs the full step: `TERMINATED` with its termination, every open proposal `CANCELLED`, and EM `EXITED`.
   A replica records the termination that the entry carries.
   It uses the id of the ledgered `Update` as the act that caused the end, and the default reason of the cause kind when the `Update` gives none.
   It takes the cause only from the entry (EMB-13-016, EMB-13-017).

8. **Every participant an embargo may have bound is told it ended, by an `Announce` of the act.**
   After the end commits, the CASE_MANAGER sends `Announce(<the Update>)` on every termination, including an end-time termination.
   It sends the `Announce` to every active participant, and to every signatory that the ledger fan-out does not reach, such as a removed participant (EMB-19-001, EMB-19-003).
   Every message is point to point, and the CASE_MANAGER is the hub.
   It sends one `Announce` to each recipient other than itself, addressed only to that recipient in `to`, and it sends none when it has no recipient (EMB-19-002, EMB-19-004).
   The announced act travels as its author sent it: the Case Owner's admitted `Update` or the CASE_MANAGER's own.
   As case content, it carries only the embargo and its termination (CM-31-031, ADR-0222).
   A signatory whose stream is paused applies the end from the notice.
   A later replay of the entry that carries the same act changes nothing.
   An active participant takes the end from the ledger, and the notice changes nothing for it.
   When a shorter revision becomes active, the CASE_MANAGER sends `Announce(<the activating Update>)`, which announces the act that made the revision active.
   It sends one such notice to each signatory that the fan-out does not reach (CM-31-030).
   A longer revision needs no notice.

9. **Each change is a ledger entry, and one apply function copies every entry.**
   A ledger entry records one AS2 activity with its object.
   An act that changes the register is one entry, and the application of that entry performs the whole register step.
   That entry is the only entry for the step, including any supersede or cancel in it.
   Each consent change that an act causes is a new `ParticipantStatus` for that participant.
   The CASE_MANAGER records it as its own `Add(ParticipantStatus)` entry after the entry of the act (MSM-07-023, ADR-0215).
   One act writes at most one new status for each participant whose consent it changes.
   The entry of the act, a participant's answer included, records what its author said, and the status entry after it carries the change.
   The status is attributed to the participant and carries the `published` time of the act, so the consent history has dates.
   A replica copies the time with the status and reads no clock.
   The CASE_MANAGER and every replica apply each entry through the same function (ADR-0124).
   The function checks the starting state that the entry implies: a legal register step, each consent row that a status changes reaching its carried state by one transition from the row in the previous status (or from `UNINVITED` when that status has no row) or an `INVITED` row that takes a fresh deadline (CM-28-013), and no change for an embargo in a final status.
   The function mints no id, reads no clock or store, and writes no EM.
   The case refuses an entry that does not start where the case is.
   On the CASE_MANAGER, the trial apply stops the act before anything is committed.
   On a replica, the replica holds the entry for gap handling.

10. **A former consent key is an unknown key.**
    The scalar consent state, the computed adherence field and the accepted-embargo list are gone.
    A receiver sets their former wire keys aside and reports them like any other unknown key (ADR-0175).
    The stored shape changes with no migration.

### Consequences

- Good, because every state is named and stored once: every machine starts from a written record, only a stored state is drawn as a state, and every fact about an embargo is on the embargo.
- Good, because consent, the register and EM each have one record or one derivation, so "bound", "lapsed" and EM cannot disagree with what they read.
- Good, because the case enforces the EM state machine on every change, on the CASE_MANAGER and every replica alike, and tools that draw the machine read that one table.
- Good, because the case keeps its whole embargo history, including rejected and cancelled proposals and the consent given to them.
- Good, because each message has one meaning: a participant's answer, a withdrawal and the owner's decision for the case are different messages, and the owner's decisions and an embargo's end are each an `Update` of the embargo.
- Good, because a leftover proposal keeps the consent given to it, and the case can still honour a late answer.
- Good, because one notice reaches every participant that an embargo may have bound, and carries the act that ended it.
- Bad, because each status repeats the consent table of its participant and the case keeps every status, but at the expected scale the table is small.
- Bad, because a leftover proposal that nobody pursues keeps the case in `REVISE` until the owner rejects it.
- Bad, because the owner's activation, rejection and early end share the shape `Update(EmbargoEvent)`, so the patterns that tell them apart read the `status` that the `Update` sets.
- Bad, because a notice to N recipients is N `Announce` activities, each with its own id derived from the act and the recipient.
- Bad, because an owner that declined and then changes its mind sends two activities, its `Accept` and its activation.
- Bad, because the derivation, the EM table and the register's own steps are three related tables to keep consistent, but the every-change check makes a mismatch fail loudly.
- Bad, because the wire format and the stored case change, and before 1.0 the project keeps no compatibility.

## Validation

- `test/core/states/test_participant_embargo_consent.py` drives the consent row machine through every legal trigger and refuses every illegal one.
- `test/core/states/test_embargo_register.py` and `test/core/models/test_embargo_register.py` hold the register steps and invariants.
- `test/core/states/test_em_transition_table.py` holds the EM transition table and the check that every register step makes against it.
- `test/core/models/test_embargo_termination.py` covers the termination and its cause.
- `test/demo/test_rebuild_from_ledger.py` rebuilds a case, its register and the consent of its participants, read from their statuses, from the ledger.
- `test/core/use_cases/received/test_embargo_owner_decision.py` and `test/core/behaviors/embargo/nodes/test_owner_decision.py` cover the Case Owner's activation and rejection `Update`s (detail 5).
- `test/core/use_cases/received/test_termination_cause.py`, `test/core/use_cases/received/test_embargo_termination_copy.py` and `test/core/use_cases/triggers/embargo/test_end_time_termination.py` cover the end as an `Update` and its copy on a replica (detail 7).
- `test/core/use_cases/received/test_embargo_ending_notices.py` covers the one-per-recipient `Announce` of the end and of a shorter revision (detail 8).

## Pros and Cons of the Options

### Embargoes carry their status; consent in each status; EM computed and checked; status changes are Updates

- Good, because each answer, including refusals and time-outs, is stated once and written.
  A reader gets "not asked" from the register, which lists every embargo, so every reader reads consent the same way.
- Good, because each consent change is a dated status, so the case shows when each participant agreed, declined or timed out.
- Good, because EM, "signatory" and "lapsed" are reads over stored records.
- Bad, because every reader of the former records, and the stored case schema, had to change.

### Keep the hybrid

- Good, because nothing changes.
- Bad, because it produced Concern #3884, and it needs reconciliation rules and a special case to stay coherent.

### List authoritative, scalar dropped

- Good, because there is one record.
- Bad, because the list records only acceptance: it cannot tell declined from timed out from never asked.

### Rows with "not asked" as a missing row, EM as its own machine

- Good, because consent has one record.
- Bad, because the start state is inferred from absence, the case cannot list its embargoes, and EM's own table can disagree with the embargoes that the case holds, and it did.

### The derivation table as EM's only rule

- Good, because there is one table to maintain.
- Bad, because the EM state machine survives only as a picture: nothing stops a register change from making a move that the EM model forbids.

### The register keeps each embargo's status, or the entry is its own object

- Good, because storage does not change, or the record that changes has its own name.
- Bad, because the same facts appear twice on the wire, or facts that belong to the embargo go on a Vultron object that no outside reader knows.
  In both cases, a message that an embargo changed has nothing on the embargo to point at.

### Owner decisions as `Accept`, `Add` or `Reject` with the case as target, and an end as `Remove`

- Good, because each decision has a shape of its own.
- Bad, because `Accept` reads as an answer and `Add` reads as the embargo joining a case that already holds it, so a receiver tells a case change from a consent only by the object's shape.
- Bad, because `Remove` says that the embargo left the case, but the embargo stays on the case as terminated.
  Also, its reason travelled in `content`, which ActivityStreams 2.0 defines as natural-language text.

For withdrawal, the authors considered `Reject(Invite(EmbargoEvent))` of the embargo in force and did not choose it.
One `Reject` would mean refusal or withdrawal, depending on the case's state, and a reporter or joiner holds no Invite to reject.
`Undo(Accept(...))` reads as "not answered", but withdrawal means "not bound".
Also, a seeded or joining signatory has no `Accept` to undo.
`Reject(EmbargoEvent)` would have the same shape as an owner decision.

## More Information

Revision 2 (2026-11-18) moves consent from rows on the participant record into a table on each participant status, and the register gives "not asked" (Idea #6615, ADR-0215).

This record supersedes these five records completely:

- [ADR-0122](archived/0122-per-embargo-participant-consent.md): the register, its statuses, steps and invariants are detail 1; EM derived from the register is detail 2; the consent rows are detail 3; signatory and lapsed are detail 4; the participant messages and withdrawal are detail 5; the threat signal is detail 6; the termination cause kinds and the two end-time requests are detail 7; the ledger shapes and the apply function are detail 9; the retired keys are detail 10.
- [ADR-0130](archived/0130-em-is-computed-from-the-embargo-register-under-the-em-transition-table.md): the EM transition table and its every-change check are detail 2, and the multi-proposal rules (activation leaves the others open, a deadline never closes a proposal) are detail 1.
- [ADR-0180](archived/0180-the-case-owner-adds-an-embargo-to-the-case-and-answers-a-proposal-by-pointing-at-it.md): participants answer invitations and the owner decides for the case, each decision naming its proposal, the declined-owner refusal, and the owner's answer not constraining its rejection are detail 5.
- [ADR-0202](archived/0202-an-embargo-stores-its-own-status-and-the-register-is-the-cases-ordered-list-of-embargoes.md): the embargo's own status, revision link and termination, and the register as an ordered list, are detail 1.
- [ADR-0203](archived/0203-an-embargos-end-is-an-update-of-the-embargo-announced-to-every-signatory.md): the end as an `Update` is detail 7, and the `Announce` of it to every signatory is detail 8.

These parts do not carry forward, because a later record replaced each one before this record:

- ADR-0122's activation by `Accept(EmbargoEvent, target=VulnerabilityCase)`, ADR-0180's by `Add(EmbargoEvent, target=VulnerabilityCase)`, and rejection by `Reject(EmbargoEvent, target=VulnerabilityCase)`: ADR-0199 made both owner decisions `Update`s of the embargo.
- ADR-0122's rule that an owner that declined a proposal may still activate it: ADR-0180 refused it.
- The termination `Remove(EmbargoEvent)`, its `END_TIME_REACHED`/`EARLY` value in `content`, the `terminationCause` property and the rule that an end-time termination has no cause: ADR-0203 replaced them.
- The separate direct copy of a termination to a signatory the fan-out skips: ADR-0203's one `Announce` replaced it.
- ADR-0122's statement that the retired consent keys are refused inbound by name: ADR-0175 made them unknown keys.
- ADR-0122's retirement of the EM transition table: its own revision 5 and ADR-0130 withdrew it.
- ADR-0122's revision history and its list of effects on earlier decisions: the effects that still hold are the partial supersessions below.

This record carries forward the partial supersession of five live records:

- [ADR-0048](0048-pec-no-embargo-is-absence-not-pre-consent.md): absence of an embargo is not pre-consent stands, as `UNINVITED`.
- [ADR-0091](0091-rename-pec-no-embargo-to-unbound.md): `UNBOUND` is no longer a state.
- [ADR-0093](0093-signatory-declined-pec-transition.md): `DECLINE` from a signatory stands as `DECLINE` from an `AGREED` row caused by `Leave(EmbargoEvent)`, and its "lapse at activation, never at proposal" rule stands as the lapsed read.
- [ADR-0118](0118-pec-expired-and-unbound-exited-states.md): its unbound-exited state is replaced, because termination is the register's fact; its expired state stands as `TIMED_OUT`.
- [ADR-0116](archived/0116-removing-a-participant-withdraws-entitlement-not-membership.md): its embargo-change notices to a removed participant are replaced by detail 8.

Related:

- [ADR-0113](0113-embargo-revision-negotiation-relays-through-the-case-manager.md): embargo proposals relay through the CASE_MANAGER.
- [ADR-0124](0124-case-is-a-projection-of-its-ledger.md): the case is a projection of its ledger, and replicas copy entries.
- [ADR-0215](0215-a-replica-changes-state-only-from-the-case-managers-entries-and-consent-is-part-of-a-participants-status.md): consent is part of each participant status, and a replica changes state only from the CASE_MANAGER's entries.
- [ADR-0175](0175-before-1-0-one-protocol-and-storage-version-so-a-former-field-name-is-an-unknown-key.md): before 1.0, a former field name is an unknown key.
- [ADR-0199](0199-an-actor-sends-the-decision-it-makes-and-offers-only-what-another-decides.md): an actor sends the decision it makes as the act, which is why the owner's decisions and early end are its own `Update`s.
- [ADR-0201](0201-an-embargoevent-is-a-vultron-extension-type-and-a-subtype-of-event.md): the embargo's wire type.
- [ADR-0222](0222-an-embedded-act-travels-exactly-as-its-author-sent-it-or-by-its-id.md): the act an `Announce` carries travels exactly as its author sent it.
- [ADR-0224](0224-a-received-activity-is-routed-and-handled-as-its-sender-sent-it.md): a received `Announce` of an embargo's end or activation is routed by the act it carries, as its sender sent it.
- [ADR-0056](archived/0056-embargo-adherence-computed-field.md), superseded by ADR-0122, stays retired.

Generated spec requirements: `case-management.yaml` CM-04, CM-10, CM-17, CM-18, CM-28, CM-31 and CM-32; `message-semantics-mapping.yaml` MSM-02 and MSM-07; `embargo-policy.yaml` EP-05, EP-08 and EP-09; `em-behavior.yaml` EMB-02, EMB-04, EMB-05, EMB-06, EMB-07, EMB-13, EMB-15, EMB-16, EMB-18 and EMB-19; `case-ledger-processing.yaml` CLP-10; `received-status-handling.yaml` RSH-09; `status-dimension-objects.yaml` SDO-01 and SDO-03; `vultron-as2-mapping.yaml` VAM-05; `vultron-protocol-spec.yaml` VP-04.
