---
source: NOTES-coordination-agents--a-capability-answers-fast-or-it-is-not-a-capability
timestamp: '2026-12-08T18:58:16.320024+00:00'
title: A Capability Answers Fast, or It Is Not a Capability
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — the time-budget seam is stated more precisely in call-out-configuration § A Backend Answers Yes, No or Error; the one remaining sentence moved there
**Superseded by:** notes/call-out-configuration.md § "A Backend Answers Yes, No or Error"; BT-18-011, BT-18-015, BT-18-027

---

## A Capability Answers Fast, or It Is Not a Capability

A backend answers within one tick (BT-18-011) **and** within the local actor's
`ActorConfig.call_out_time_budget` (BT-18-015). Work that cannot meet the budget
is an ask or a call-in monitor, not a capability. `TimeBoundedCallOut` in
`vultron/core/behaviors/call_out/guard.py` detects an overrun after the backend
returns and names the node; it never interrupts the backend, so a slow backend
still holds the worker.
