---
source: NOTES-case-state-model--invite-path-participants-enter-at-rmreceived
timestamp: '2026-12-08T18:59:40.635453+00:00'
title: Invite-Path Participants Enter at RM.RECEIVED
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — CM-11-006 and CM-11-001 state the rule; the per-step RM table in notes/case-joining.md § The flow shows the rest
**Superseded by:** CM-11-001, CM-11-006; notes/case-joining.md § The flow; docs/reference/vultron-spec/_participant-lifecycle.md

---

## Invite-Path Participants Enter at RM.RECEIVED

An invitee's participant record is created inert at `RM.RECEIVED` when the
CASE_MANAGER sends the stub Invite (CM-11-006), and the stub `Accept` moves no
RM state (CM-11-001). Accepting a stub agrees to join and to the embargo; it is
not a judgement of a case the actor has not seen, so recording `RM.VALID` or
`RM.ACCEPTED` there is wrong. RM then advances only on the participant's own
reply to the full-case Invite and its `Join`/`Ignore`. This applies to
post-initialization invitees, not the participants created during case
initialization (CM-12, CM-13). Full flow: [case-joining.md](case-joining.md).
