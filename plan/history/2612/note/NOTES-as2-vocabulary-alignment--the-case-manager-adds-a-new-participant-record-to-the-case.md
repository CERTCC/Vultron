---
source: NOTES-as2-vocabulary-alignment--the-case-manager-adds-a-new-participant-record-to-the-case
timestamp: '2026-12-08T18:56:20.585835+00:00'
title: The CASE_MANAGER Adds a New Participant Record to the Case
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6295, #6260 and #6330 closed
**Superseded by:** CLP-07-021, VAM-06-004, CM-11-023, VAM-01-017; add_participant_to_case_activity in vultron/wire/as2/factories/case_participant.py

---

## The CASE_MANAGER Adds a New Participant Record to the Case

Issue: #6295 (decision: #6330; specs: #6518).

**Decision.** The CASE_MANAGER records a new participant record as one
`Add(CaseParticipant, target=<case>)`, with `context` = the case, carrying the full
record (CLP-07-021, VAM-06-004, CM-11-023). Its semantic type is
`ADD_CASE_PARTICIPANT_TO_CASE`. No `Create(CaseParticipant)` is sent or ledgered; a
received one is refused as unrecognized (VAM-01-017).

- **Why `Add`:** the record joins the case's participant list. A `Create` names no
  list, so the replica would have to pick one, which a replica must not do
  (CM-23-044). The case's other lists already follow this rule (#6317).
- **Why the form is free:** the Case Owner's reinstatement is its own
  `Add(<Actor>, target=<case>)`, naming the actor (CM-31-011, ADR-0199 revision 2).
  The object type tells the two `Add`s apart.
- **The replica** stores the record in the case the entry's `target` names, not one
  taken from the entry's `context` or the verb.

**AS2 basis.** CORE App. B: the AS1 "post" verb maps to `Create` without a target and
to `Add` with one.

**Today.** Built (#6295). `add_participant_to_case_activity`
(`vultron/wire/as2/factories/case_participant.py`) is the one factory; it refuses a
`context` naming another case than `target`. `record_case_participant_added` seals it
for both seating paths (stub Invite, case creation). The replica's
`ApplyAddCaseParticipantToCaseFromLedgerNode` reads the case from the entry's `target`
and fails an entry whose `target` names no case or another case. Like every
act another act caused it names, in `inReplyTo`, its immediate cause: the received
act, or on the Owner's own trigger the Owner's own stub Invite (RF-08-005, ADR-0204).
