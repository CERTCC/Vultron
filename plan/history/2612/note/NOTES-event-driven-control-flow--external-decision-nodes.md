---
source: NOTES-event-driven-control-flow--external-decision-nodes
timestamp: '2026-12-08T18:58:38.446269+00:00'
title: External Decision Nodes
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — EDF-04-001..007 (the BTBridge RUNNING mechanics are EDF-04-002 rationale), ASK-01-006, EDF-05-006; the simulator/call-out mapping and the reference shape stay in the trimmed section
**Superseded by:** EDF-04-001..007, ASK-01-006, EDF-05-006

---

## External Decision Nodes

An external decision node is where a cascade needs input the actor does not have:
a human judgment, a policy decision, or external data. In the `vultron/bt/`
simulation it is a fuzzer node; in the prototype it is a call-out point.

When the input must come later, the node **asks and terminates**. It never returns
`RUNNING` and never waits (EDF-04-002, ADR-0080): `BTBridge` treats root
`RUNNING` as "keep ticking", exhausts its budget, returns `FAILURE`, and shuts the
tree down, so there is nothing to resume. The answer arrives as a trigger or an
inbox message and starts a fresh evaluation that first finds where the exchange
stands (EDF-04-003, ASK-02-001). Asking another actor is the protocol-ask
primitive: emit the ask, return `SUCCESS` meaning *I asked* (ASK-01-006); see
`notes/protocol-asks.md`.

A terminal status with no request emitted is the silent failure EDF-04-005
forbids. The reference shape is `create_recommend_actor_to_case_received_tree`
(`vultron/core/behaviors/case/suggest_actor_tree/recommend.py`): its Selector routes on
where the exchange stands and the fresh branch emits `Offer(CaseParticipant)` to
the owner.

An external decision node is never:

- an excuse to implement a cascade step procedurally outside the tree;
- a place where a demo bridges two behaviors that should be connected;
- a stand-in for a deterministic step. If the actor always does the same thing
  given the same inputs, it is a cascade step to automate.

---
