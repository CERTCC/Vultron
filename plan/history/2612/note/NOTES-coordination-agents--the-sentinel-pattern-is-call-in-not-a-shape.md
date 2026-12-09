---
source: NOTES-coordination-agents--the-sentinel-pattern-is-call-in-not-a-shape
timestamp: '2026-12-08T18:58:17.672060+00:00'
title: The Sentinel Pattern Is Call-In, Not a Shape (#2450) — pre-trim text
type: note
---

**Archived:** 2026-12-08
**Reason:** trimmed — the discriminator bullet and the two-forms table repeat the docs page; the admission difference, the choice rule and the open questions stay in the note
**Superseded by:** notes/coordination-agents.md (trimmed section); docs/topics/capability_model/index.md § "The Sentinel call-in pattern"

---

## The Sentinel Pattern Is Call-In, Not a Shape (#2450)

A Sentinel runs on its own: it watches a condition and, when it fires, calls a
trigger endpoint. None of the capability machinery applies to it — no
`CallOutBackendFactory`, no bundle field, no blackboard contract, no
`SynchronousCallOut`, no ceiling/floor rule (BT-23-002) — so ADR-0097 removed it
from the taxonomy (BT-18-013).

- **The discriminator is who initiates, not where the data comes from.** A
  capability is consulted at a call-out point; a Sentinel is never consulted, it
  decides the moment has come. A Sentinel may watch the case's own replicated
  state (#1856) and post into the case (#1845).
- **Observer is a role; Sentinel is a pattern.** A participant Sentinel usually
  holds `CVDRole.OBSERVER` (ADR-0057) by enacting the pattern; keep the terms
  distinct.
- **Two deployment shapes, chosen per monitor for protocol visibility:**

| | Participant Sentinel | Operator-side Sentinel |
|---|---|---|
| Case identity | an Actor on the roster, typically `CVDRole.OBSERVER` | none — not a participant |
| Sees case state by | `Add(CaseLedgerEntry)` replication | whatever its host actor already knows |
| Acts by | emitting protocol messages (`Note`, `Add(ParticipantStatus)`) | calling its host actor's trigger endpoints |
| Visible to other participants | yes | no — messages appear to come from the host actor |
| Admission | Invite / Accept | deployment credentials |

A monitor accountable to the case wants the participant form; an embargo timer
that is just how one organisation runs its actor wants the operator-side form.
ADR-0080's `reap-expired-asks` trigger (ASK-05-002) is the canonical seam: core
exposes a trigger, and a watcher calls it.

Open questions for #2450 (Sentinel Ideas stay parented under #1147): invocation
model, authentication to trigger endpoints, per-case versus global scope,
behaviour when the endpoint is unreachable, audit visibility, and participant
versus external monitor.
