---
source: NOTES-activitystreams-semantics--re-engagement-reuses-rmengagecase
timestamp: '2026-12-08T18:59:43.886805+00:00'
title: Re-Engagement Reuses RmEngageCase
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant with docs
**Superseded by:** docs/howto/activitypub/activities/manage_case.md (re-engage a deferred case); docs/topics/activity_vocabulary_design.md (as:Undo row)

---

## Re-Engagement Reuses `RmEngageCase`

Re-engaging a deferred case emits another `RmEngageCase` (`as:Join`), not a
separate activity or `Undo(Ignore)`. `Undo` means retracting a prior action's
effects, whereas `DEFERRED → ACCEPTED` is a forward RM transition. See
`docs/howto/activitypub/activities/manage_case.md`.
