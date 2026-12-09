---
source: NOTES-as2-vocabulary-alignment--closed-with-no-change
timestamp: '2026-12-08T18:56:21.141462+00:00'
title: Closed With No Change
type: note
---

**Archived:** 2026-12-08
**Reason:** promoted — reference material on AS2 terms Vultron does not use
**Superseded by:** docs/topics/activity_vocabulary_design.md § Verbs Vultron does not use

---

## Closed With No Change

- `endTime` is the end of its own subject: an RSVP time on an `Offer`, `Invite` or
  `Question`, the end on an `EmbargoEvent`. Conforms (VOC: "the moment the activity
  concluded or is expected to conclude").
- `context` = the case stays. `cc`, `bto`, `bcc`, `duration`, `location`, `Block`,
  `Delete`/`Tombstone`, `Like`: no CVD sentence needs them. `Block` is local inbox
  policy; nothing in an append-only case is deleted.
