---
source: NOTES-event-driven-control-flow--temporal-sequence-vs-causal-sequence
timestamp: '2026-12-08T18:58:37.562205+00:00'
title: Temporal Sequence vs. Causal Sequence (intro and items 1-3)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — EDF-06-001..004 and EDF-06-009..011 state each item; ADR-0058; the helper names and the diagnostics cross-link stay in the trimmed section
**Superseded by:** EDF-06-001..004, EDF-06-009..011, docs/topics/protocol_flow.md § "Causal order, not time order"

---

## Temporal Sequence vs. Causal Sequence

A scenario script reads as *A, then B, then C*; the protocol it drives is *A,
therefore B, therefore C*. A trigger returns 202 and the effect commits later in
a background task on another container, so every place the two readings differ
is a race (ADR-0058; EDF-06, DEMOMA-22).

A cross-actor step is a chain — A sends, B's inbox receives, B processes, B
commits — and only the last link proves the next step's precondition. Gate at
Committed; `notes/demo-ci-diagnostics.md` uses the same Sent / Received /
Committed layers to read a failed run.

1. **Gate on the effect, observed where it lands.** Read the predicate from the
   container of the actor that commits it; a sender-side observation proves only
   that something was sent (EDF-06-002).
2. **A synchronous observable is not evidence of an asynchronous effect.** "The
   case exists" resolves during `validate-report`; "this participant reached
   `RM.VALID`" commits after the 202 (EDF-06-003, #2134).
3. **Find a caused object by what it is, not by its cause's ID.** A forwarded
   activity has a new id (CM-21-028); scan by type, target and object as
   `find_case_invite_for_actor`, `find_cp_offer_for_case` and
   `find_ownership_transfer_offer_for_actor` do (EDF-06-004).
