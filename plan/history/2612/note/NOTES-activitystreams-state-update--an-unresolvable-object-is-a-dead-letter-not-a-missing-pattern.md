---
source: NOTES-activitystreams-state-update--an-unresolvable-object-is-a-dead-letter-not-a-missing-pattern
timestamp: '2026-12-08T19:00:20.378531+00:00'
title: An Unresolvable object_ Is a Dead Letter, Not a Missing Pattern
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant; the data-gap and dead-letter sentences moved into the sibling note
**Superseded by:** SE-01-006, VAM-01-009, AKM-05-007, SE-04-003, SE-04-007; notes/activitystreams-semantics.md § Bare References: object_ Strict, target_ Lenient

---

## An Unresolvable `object_` Is a Dead Letter, Not a Missing Pattern

A bare URI still in `object_` after rehydration satisfies no object type
(SE-01-006) and resolves to `UNKNOWN_UNRESOLVABLE_OBJECT`, not `UNKNOWN`: no
registered pattern is a code gap, whereas an unresolvable object is a data gap.
The inbox first fetches the object from the case host and replays the activity
(AKM-05-007); one that still reaches `UnresolvableObjectUseCase`
(`vultron/core/use_cases/received/unknown.py`) is logged at WARNING and
dead-lettered (VAM-01-009).
