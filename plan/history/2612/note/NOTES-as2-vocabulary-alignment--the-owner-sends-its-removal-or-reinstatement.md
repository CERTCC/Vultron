---
source: NOTES-as2-vocabulary-alignment--the-owner-sends-its-removal-or-reinstatement
timestamp: '2026-12-08T18:56:16.840958+00:00'
title: The Owner Sends Its Removal or Reinstatement
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6293, #6487 and #6465 closed
**Superseded by:** ADR-0199 revision 2; CM-31; VAM-06-006 to VAM-06-008; vultron/core/behaviors/case/nodes/announce_admitted_act.py

---

## The Owner Sends Its Removal or Reinstatement

Issues: #6293, #6487. Record: ADR-0199 revision 2.

**Decision.**

- The Case Owner decides a removal or a reinstatement, so it sends the act itself:
  `Remove(<Actor>, origin=<case>)` or `Add(<Actor>, target=<case>)`, to the
  CASE_MANAGER only. The act names the actor as a typed reference (`id` + `type`),
  not the `CaseParticipant`: the case has one record per actor, as
  `actor_participant_index` keyed by actor id implies (CM-19-003), so the actor
  identifies it, and reinstatement reuses it (CM-31-034, CM-31-035).
- The CASE_MANAGER refuses an act that breaks the CM-31-004 or CM-31-036 rules with
  a refusal notice, changing nothing. Otherwise it admits the Owner's act as the
  ledger entry and changes the record. It sends no `Accept` and makes no act of its
  own: the entry's fan-out tells the Owner its act was admitted.
- The removed or reinstated actor receives the CASE_MANAGER's `Announce(<the Owner's
  act>)`. It replaces the separate unledgered notice (CM-31-006, CM-31-026). A
  replica still applies the change only from the entry (CM-31-007, CM-31-029), so the
  notice and the entry's fan-out apply it once.
- An Owner that is also the CASE_MANAGER sends the same act to itself: ordinary
  outbox delivery brings it to its own inbox, whose received tree admits it under
  the same rules (OX-12-001).

**AS2 basis.** An activity states what its sender did. The Owner's removal is its
decision, which it makes, so the bare act is true of it; the CASE_MANAGER's ledger
entry is its admission of the act (CLP-02-012), as for a participant's consent. VOC
Announce can carry an activity.

**Today.** Built (#6465). The `remove-participant` and `reinstate-participant`
triggers send the Owner's act (`REMOVE_PARTICIPANT_FROM_CASE`,
`REINSTATE_PARTICIPANT_IN_CASE`, VAM-06-006, VAM-06-007); the received trees declare
the manager path alone and read the actor from `/participant_actor_id`. The one
`Announce(<admitted act>)` emit is `EmitAnnounceAdmittedActNode`
(`vultron/core/behaviors/case/nodes/announce_admitted_act.py`), with the factory
`announce_admitted_act_activity` and the received `ANNOUNCE_ADMITTED_ACT`
(VAM-06-008), which a replica records and applies nothing from; the ADR-0212 end of
an embargo (#6483) reuses it by overriding its recipients and, for an act it did
not receive, `_admitted_act_id` (`AnnounceEmbargoChangeNode`).
`Add(CaseParticipant)` is the CASE_MANAGER's seating entry (§ "The CASE_MANAGER Adds
a New Participant Record to the Case").
