---
title: Event-Driven Control Flow Design Notes
status: active
kind: guidance
description: >
  Rules for event-driven control flow: gate demo steps on their cause, not
  their order; tell a missing cascade from a harness race; external decision
  points ask and terminate.
related_specs:
  - specs/event-driven-control-flow.yaml
  - specs/behavior-tree-integration.yaml
  - specs/multi-actor-demo.yaml
  - specs/demo-ci.yaml
  - specs/protocol-asks.yaml
related_notes:
  - notes/bt-integration.md
  - notes/protocol-asks.md
  - notes/demo-ci-diagnostics.md
  - notes/demo-scenario-authoring.md
  - notes/ownership-transfer.md
  - notes/use-case-behavior-trees.md
  - notes/demo-future-ideas.md
  - notes/case-communication-model.md
  - notes/case-state-model.md
  - notes/case-joining.md
  - notes/triggerable-behaviors.md
  - notes/activitystreams-semantics.md
relevant_packages:
  - vultron/core
  - vultron/demo
---

# Event-Driven Control Flow Design Notes

The model — each actor a worker with an inbox and an outbox, primary events
versus cascades, causal rather than temporal order — is explained for readers in
`docs/topics/protocol_flow.md`. Requirements: EDF-01 to EDF-06. The queue/worker
framing is a reasoning tool: it does not ask for a message broker in the
prototype.

A demo supplies only primary events, through trigger endpoints (EDF-05,
DEMOMA-05; `vultron/demo/AGENTS.md`). If a demo must inject an intermediate step, a
cascade is not automated yet — fix the cascade, do not copy the demo pattern.

---

## Temporal Sequence vs. Causal Sequence

A scenario reads as *A, then B, then C*; the protocol is *A, therefore B, therefore
C*, and every place the two differ is a race (EDF-06-001 to EDF-06-004, EDF-06-009 to
EDF-06-011; ADR-0058). Gate at Committed: `notes/demo-ci-diagnostics.md` reads a
failed run with the same Sent / Received / Committed layers. A caused object is found
by what it is, as `find_case_invite_for_actor`, `find_cp_offer_for_case` and
`find_ownership_transfer_offer_for_actor` do (EDF-06-004).

### A gate must actually gate

`demo_check` records a failure and returns, so the dependent step runs anyway and
its secondary failures bury the real one. Use `demo_gate` (`vultron/demo/utils/failures.py`)
for a causal precondition and `demo_check` for a verification assertion; both
accumulate failures (DEMOCI-01-003, DEMOCI-01-007, EDF-06-005). Test a gate with
the real context manager — patching it with `contextlib.nullcontext` proves
nothing (`TestDemoGate` in `test/demo/test_demo_context_managers.py`).

### Not every wait is a defect

Name each irreducibly temporal wait at its call site and record a missing predicate
as a gap rather than adding a `sleep` (EDF-06-006, EDF-06-007, EDF-06-013).
Processing a delivery leaves no completion record, so a "processed" gate is always
inferred from a downstream effect.

### A wait behind a backlog follows the backlog

When the awaited effect is queued behind a variable amount of work — a late
joiner's full-case Invite behind the join backfill (CM-11-010) — no fixed
budget bounds it: the backlog's length times its per-item cost under CI load
is unknown in advance (#4424). Gate on the backlog draining instead: a
`ProgressDeadline` (`helpers/polling/_poll.py`) restarts its stall budget on each
new high of a progress reading and stops at a ceiling, so the wait fails only
when the backlog stops advancing. Read the progress from the same poll that
looks for the effect, and name the last reading in the timeout message.

### Missing cascade or harness race

Both show up in CI as a scenario step that did not see its effect; diagnose which
one you have before fixing it.

- **Missing cascade**: the consequence never fires. A demo step that triggers a
  consequence by hand marks one: a missing BT cascade, an unconnected outbox
  delivery path, or a missing `to` on an outgoing activity (EDF-05-005). Fix: a
  child subtree of the parent behavior's tree, never a call after the tree returns
  (BT-06-005, BT-06-006).
- **Harness race**: the consequence fires asynchronously and the scenario advances
  before it lands. Fix: gate the step on evidence its antecedent committed (above),
  or, when the effect can be lost rather than delayed, actor-side buffering
  (next section).

### Which side owns a race

If a wired recovery path eventually guarantees the effect, the harness may wait
for it. If the effect can be *lost*, the actor must buffer it, and a demo guard
is hiding a production bug (ADR-0037, ADR-0059 for pre-genesis ledger entries).

### Scenario narratives are the ordering oracle

A gate proves the harness waited for the right thing, not that the ordering is
the one CVD requires. The narratives under `docs/topics/scenarios/` state each
step's antecedent in domain terms, independently of the code, and their causal
edges are checked against the observed ledger's `log_index` order (ADR-0079,
CLP-14-001, DEMOMA-22-003 to DEMOMA-22-006).

---

## External Decision Nodes

An external decision node asks and terminates, never returns `RUNNING`, and never
ends without the request it needs (EDF-04-001 to EDF-04-007, ADR-0080). In the
`vultron/bt/` simulation it is a fuzzer node; in the prototype it is a call-out
point, and asking another actor is the protocol-ask primitive
(`notes/protocol-asks.md`). The reference shape is
`create_recommend_actor_to_case_received_tree`
(`vultron/core/behaviors/case/suggest_actor_tree/recommend.py`): its Selector routes
on where the exchange stands and the fresh branch emits `Offer(CaseParticipant)` to
the owner.
