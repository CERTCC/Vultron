---
source: NOTES-embargo-ending-basis--requirement-text-the-work-adds
timestamp: '2026-12-08T18:59:27.799375+00:00'
title: Requirement Text the Work Adds — landed stubs (embargo-ending-basis)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — each stub already says the requirement landed
**Superseded by:** SDO-03-011..015, RSH-09-014..018, EMB-13-018, CEH-04-019, CEH-04-020, CEH-08, SHD-05-031, SHD-05-032

---

### The basis (status-dimension-objects, received-status-handling)

- Now SDO-03-011 to SDO-03-015 and RSH-09-014 to RSH-09-018; the model is
  `vultron/core/models/public_state_basis.py`. The parts below build on it.
### The teardown's cause (em-behavior, EMB-13)

Now EMB-13-018: a `THREAT_SIGNAL` termination's `Update` names the status
update that started the teardown in `inReplyTo` (RF-08-005). The termination
itself names no act, so a measure reads the cause from that `inReplyTo`.
- The outlive goal landed as CEH-04-019, CEH-04-020 and group CEH-08 in
  `specs/case-event-history.yaml`; the spec is the requirement text.
### The action rules (case-shadow, SHD-05)

- Landed as SHD-05-031 and SHD-05-032 in `specs/case-shadow.yaml`.
