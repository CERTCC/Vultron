---
title: Capability Shapes Design Notes
status: active
kind: plan
tracks:
  - "#1143"
  - "#1845"
  - "#1856"
  - "#1893"
  - "#1943"
  - "#5415"
  - "#441"
description: >
  Design for the capability layer's unbuilt work: the Sentinel call-in pattern
  (#1143, #5415), including a Sentinel that calls the participant-suggestion
  service. Says why a Sentinel is not a fifth shape, how to choose its
  deployment form, and what is still open. The rules for the delivered
  capability layer are in
  call-out-configuration.md; the reader-facing model is
  docs/topics/capability_model/index.md.
related_notes:
  - notes/bt-integration.md
  - notes/agentic-workflow.md
  - notes/call-out-configuration.md
  - notes/protocol-asks.md
related_specs:
  - specs/behavior-tree-node-design.yaml
  - specs/behavior-tree-integration.yaml
  - specs/case-ledger-processing.yaml
relevant_packages:
  - vultron/core/behaviors/call_out
  - vultron/core/use_cases/triggers
  - vultron/core/behaviors
---

# Capability Shapes Design Notes

A **call-out point** is a BT node where the protocol cannot decide the next action
itself and must ask an external party inside the tick. The four **capability
shapes** — **Evaluator**, **Retriever**, **Composer**, **Actuator** — are the
interface contracts that answer them. Definitions: `CONTEXT.md` § Capability
Shapes; taxonomy: ADR-0097 (superseding ADR-0024's five shapes).

The call-in and call-out surfaces, and which surface a question belongs on, are
described for readers in `docs/topics/capability_model/index.md`. The rules for
building on the delivered capability layer are in
`notes/call-out-configuration.md`. This note holds the unbuilt part: the Sentinel
call-in pattern.

## The Sentinel Pattern Is Call-In, Not a Shape (#2450)

A Sentinel runs on its own: it watches a condition and, when it fires, calls a
trigger endpoint. None of the capability machinery applies to it — no
`CallOutBackendFactory`, no bundle field, no blackboard contract, no
`SynchronousCallOut`, no ceiling/floor rule (BT-23-002) — so ADR-0097 removed it
from the taxonomy (BT-18-013).

- **A Sentinel may watch the case's own replicated state (#1856) and post into
  the case (#1845).** Who initiates, not where the data comes from, is what
  separates it from a capability (docs page § "The Sentinel call-in pattern").
- **Observer is a role; Sentinel is a pattern.** A participant Sentinel usually
  holds `CVDRole.OBSERVER` (ADR-0057) by enacting the pattern; keep the terms
  distinct.
- **Choose the deployment form per monitor, for protocol visibility.** The
  docs page describes the two forms, a participant Sentinel and an
  operator-side Sentinel. They are also admitted differently: a participant
  Sentinel by Invite and Accept, an operator-side one by deployment
  credentials.

A monitor accountable to the case wants the participant form; an embargo timer
that is just how one organisation runs its actor wants the operator-side form.
ADR-0080's `reap-expired-asks` trigger (ASK-05-002) is the canonical seam: core
exposes a trigger, and a watcher calls it.

Open questions for the Sentinel work (#1143, #5415, under Epic #441):
invocation model, authentication to trigger endpoints, per-case versus global
scope, behaviour when the endpoint is unreachable, audit visibility, and
participant versus external monitor.
