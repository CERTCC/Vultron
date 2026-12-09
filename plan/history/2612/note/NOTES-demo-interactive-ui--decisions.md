---
source: NOTES-demo-interactive-ui--decisions
timestamp: '2026-12-08T19:02:44.102242+00:00'
title: Decisions (demo-interactive-ui)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — ADR-0104 and its 2026-10-15 amendment record decisions 1–7 (vehicle, source of truth, scenario tree, authored choices, temporary simulation, operator-side Sentinel half, SSE polled server-side); decision 8 (quality bar) stays in the note
**Superseded by:** docs/adr/0104-interactive-demo-ui-live-ledger-watcher.md

---

## Decisions

1. **Vehicle: the React app in `ui/`.** It landed from `feature/demo-ui` in
   PR #3754. The timeline is drawn as SVG; the UI does not use ReactFlow.
2. **The audience sees only what Vultron did.** Live mode reads the running
   system's ledgers. Offline mode replays **recordings**: the case ledgers each
   scenario writes, produced by running the real scenario code
   deterministically and checked daily against a fresh run. Neither mode
   invents protocol state; the whole UI holds to this once the TypeScript
   simulation is deleted (#4732, decision 5).
3. **The scenarios form one scenario tree.** Its root is a Reporter who has
   found a vul and must choose whom to tell. Each branch point is a role
   facing a decision; each choice is a trigger that role calls. Who joins and
   how a decision goes are both branch points.
4. **A choose-your-own-adventure story, not an open-world simulation.** The
   presenter plays the roles, but only the tree's authored choices are
   offered, offline and live alike. An off-tree "sandbox" mode is future
   work.
5. **The TypeScript simulation is temporary.** The Multi-Vendor mode
   re-implements protocol rules in TypeScript and stays the default only
   until the recorded scenario tree covers its branch points; then it is
   deleted (#4732). It receives no new protocol logic meanwhile.
6. **The dashboard is operator-side, with no case identity.** It reads each
   actor's prototype-only ledger stream; it is never a case participant,
   never appears in a roster, and never changes the case being demonstrated.
   It is the watching half of a **Sentinel** (a call-in pattern, ADR-0097 —
   not a capability shape); it becomes a full Sentinel once branch-point
   choices call trigger endpoints.
7. **Transport: server-sent events of case ledger entries, polled
   server-side.** One direction of flow only (choices go out as ordinary
   trigger POSTs), so SSE rather than a WebSocket. The stream is justified
   on its own observability merits (`curl -N` tailing), independent of the
   UI.
8. **Quality bar: sized to the risk.** Test what could show the audience
   something Vultron did not do — ledger parsing and mapping, tree walking,
   and every generated artifact the UI reads. Rendering and layout are
   checked by eye.
