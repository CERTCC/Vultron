---
source: NOTES-case-communication-model--automatic-caseledgerentry-broadcast-cascade
timestamp: '2026-12-08T19:02:47.992461+00:00'
title: Automatic CaseLedgerEntry + Broadcast Cascade
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant and drifted — the flow is this note's § The Canonical Communication Flow and the commit is the factory-injected role-gated commit (CLP-09-001); the section said each handler fires the cascade itself and that the fan-out queues an Announce, where it is Add(CaseLedgerEntry) (ADR-0204)
**Superseded by:** notes/case-communication-model.md § The Canonical Communication Flow; CLP-09-001; ADR-0204; TRIG-10-004 (the sync-log-entry demo scaffold)

---

## Automatic CaseLedgerEntry + Broadcast Cascade

Every CASE_MANAGER received-side handler that accepts a participant message fires the
cascade itself: guarded commit, then `FanOutLogEntryNode`
(`core/behaviors/sync/nodes/fanout.py`) queues the `Announce` in the CASE_MANAGER
outbox, and each participant's `AddLedgerEntryReceivedUseCase` updates its replica.
The `/actors/{actor_id}/demo/sync-log-entry` endpoint
(`routers/demo_triggers/actions.py`) is a test scaffold only; never part of the
normal flow.
