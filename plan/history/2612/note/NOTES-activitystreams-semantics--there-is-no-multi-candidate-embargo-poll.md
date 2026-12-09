---
source: NOTES-activitystreams-semantics--there-is-no-multi-candidate-embargo-poll
timestamp: '2026-12-08T18:59:43.525671+00:00'
title: There Is No Multi-Candidate Embargo Poll
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant; the alias-collision trap moved to notes/domain-validation.md
**Superseded by:** ADR-0100, EP-08, docs/howto/activitypub/activities/establish_embargo.md; notes/domain-validation.md § Pitfall: A Subclass Field Whose Alias Collides With an Inherited One Is Write-Only

---

## There Is No Multi-Candidate Embargo Poll

`ChoosePreferredEmbargo` is retired, not deferred (ADR-0100). Several open
proposals resolve sequentially, earliest expiration first (EP-08). A related
trap the retired class exposed: **a subclass field whose alias collides with an
inherited one is write-only**, because serialization and validation resolve the
collision in opposite directions.
