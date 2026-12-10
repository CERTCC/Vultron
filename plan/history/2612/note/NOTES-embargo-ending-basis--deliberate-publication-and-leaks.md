---
source: NOTES-embargo-ending-basis--deliberate-publication-and-leaks
timestamp: '2026-12-10T00:12:31.767980+00:00'
title: 'embargo-ending-basis: Deliberate Publication and Leaks (ADR-0236), delivered
  by #7170'
type: note
---

Archived: the grading this section planned landed in PR #7282 (#7170). Superseded by SHD-09-027 to SHD-09-030 and the amended SHD-09-014 and SHD-09-015 in specs/case-shadow.yaml, and by ADR-0236.

---

## Deliberate Publication and Leaks (ADR-0236)

The hindsight marks grade the step that makes the public aware (P) by a fact
the basis adds: whether the information was made public on purpose. The field
is built (SDO-03-016, SDO-03-017, RSH-09-019 to RSH-09-021); the grading is
not.

### Rulings and Their Reasons

- **"How" is a second field beside "who".** Values: deliberate, unintentional,
  not known; none stated reads as not known. Reason: whose act it was and
  whether it meant to publish are independent, and a joined list needs a value
  for each pair.
- **Only the publisher's own statement grades its step.** Read it from the
  status the publisher sent, where its basis still says "the sender". Never
  read it from the adopted case status, whose author is the CASE_MANAGER and
  whose basis names the sender as another participant (RSH-09-018). Reason: one
  participant's account of another must not mark the other's step (maintainer,
  #6732 planning, 2026-12-08; the no-blame rule of CEH-08-009).
- **A bound publisher's deliberate publication is bad.** Bound: a signatory of
  the embargo in force, or lapsed from it after agreeing to an earlier version
  it revises (CEH-08-007). Reason: "deliberate participant choice to publish
  while an embargo is in force (and that they were consenting to) is a bad
  choice" (maintainer, #6732 planning, 2026-12-08).
- **An unbound publisher's deliberate publication is chance.** The line says
  the publisher had not agreed to the embargo in force. Reason: "if they had
  not consented to it it's neutral or chance" (maintainer); neutral would
  claim the step changed nothing. This widens chance to "an event no
  participant of the case chose under an embargo it agreed to" (maintainer,
  PR #7168, 2026-12-08: "yes"); every statement of chance's meaning in code,
  docs and specs takes the widened text.
- **With no embargo in force, or after an own-terms end, a deliberate
  publication is graded by the case advice** like any other step. Reason: it
  is a participant's choice and no agreement bears on it.
- **Everything else keeps today's rule.** An unintentional or unknown "how",
  another participant's or an outsider's "who", or no basis at all leaves the
  order rule (SHD-09-014, SHD-09-015); a P a public exploit forced stays
  chance (SHD-09-013). Reason: a case whose participants send no "how" grades
  as it does today.
- **A stated "how" is not judged.** A publisher that breaks an embargo and
  states its publication was unintentional gets chance. Reason: a basis is an
  observation recorded as stated (RSH-09-016), and what it means is the Case
  Manager's or Case Owner's call.

### Order

- **The grading reads the built field**: the hindsight marks read
  `PublicStateBasis.made_public_how` on the publisher's own status, and its
  consent at that step.

### Requirement Text the Work Adds

IDs are proposals; each Task takes the next free ID in the named group.

- SHD-09: The step that makes the public aware MUST be graded as a
  participant's publication when that participant's own status states that it
  made the information public, deliberately. SHD-09-013 takes precedence.
- SHD-09: Such a step MUST be marked bad while an embargo is in force that the
  publisher is a signatory of, or has lapsed from.
- SHD-09: Such a step MUST be marked chance while an embargo is in force that
  the publisher is neither a signatory of nor lapsed from, and its line MUST
  say that the publisher had not agreed to the embargo in force.
- SHD-09: With no embargo in force, or at or after an embargo's end on its own
  terms, such a step MUST be graded by the rules for any other step.
- SHD-09-014 and SHD-09-015 keep the order rule for every other P.
