---
source: NOTES-parallel-development--pr-ship-stage
timestamp: '2026-12-08T18:55:25.544058+00:00'
title: 'PR ship stage: draft-PR constraint on PAD-17-003'
type: note
---

**Archived:** 2026-12-08
**Reason:** plan text in a guidance note — nothing writes `Ship stage` yet (#3715 OPEN); the constraint moves to #3715.
**Superseded by:** #3715 (issue body).

---

### PR ship stage (second paragraph)

**An implementation PR is now opened as a draft** (PAD-18-028) and marked ready
inside `pr-execute`, once CI's run on its head passes (PAD-18-029). So the
ready transition lands *mid-pipeline*, between execute's green and verify's
`Ready to merge` — not at open time, as it did when `create-pr` opened a
non-draft PR. Whatever implements PAD-17-003 must therefore not overwrite a
phase value `pr-ship` has already set: enter at `Awaiting ship` only when the
PR has no `Ship stage` yet. Nothing writes the field today, so there is no live
defect; this is the constraint on the implementation.

