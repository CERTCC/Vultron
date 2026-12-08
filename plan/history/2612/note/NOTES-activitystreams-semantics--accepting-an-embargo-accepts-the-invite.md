---
source: NOTES-activitystreams-semantics--accepting-an-embargo-accepts-the-invite
timestamp: '2026-12-08T18:59:43.105424+00:00'
title: Accepting an Embargo Accepts the Invite
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant with docs and spec
**Superseded by:** docs/howto/activitypub/activities/establish_embargo.md steps 3-4; RF-02-004

---

## Accepting an Embargo Accepts the Invite

Embargo negotiation works like a calendar invitation: the proposer sends
`Invite(EmbargoEvent)[target=Actor, context=VulnerabilityCase]`, invitees answer
`Accept(Invite)` or
`Reject(Invite)`, and a counter-proposal is a new `Invite` with `inReplyTo` the
original. The `object` of the Accept is the proposal `Invite`, not the
`EmbargoEvent`. Background: `docs/topics/process_models/em/`.
