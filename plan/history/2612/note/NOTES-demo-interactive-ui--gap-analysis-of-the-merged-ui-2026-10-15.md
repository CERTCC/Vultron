---
source: NOTES-demo-interactive-ui--gap-analysis-of-the-merged-ui-2026-10-15
timestamp: '2026-12-08T19:02:45.596259+00:00'
title: Gap Analysis of the Merged UI (2026-10-15)
type: note
---

**Archived:** 2026-12-08
**Reason:** history — an audit and where each finding went; every destination except #4730–#4732 is closed, and those stay in the Task Sequence
**Superseded by:** ADR-0140; closed issues #4723–#4729, #4733, #4736, #3901

---

## Gap Analysis of the Merged UI (2026-10-15)

An audit of PR #3754 on `main` covered test coverage, internal architecture,
and the interface to Python. Findings and where each went:

| Gap | Where it went |
|---|---|
| The ledger had no contract: free-form event names, scattered literals, a closed TypeScript list that had drifted | ADR-0140; #4723, #4724, #4725 |
| The parser read removed fields (`vfdState`, `emConsentState`) and missed current semantic types, hidden by tolerant parsing | #4729 |
| The bundled sample ledgers predated the current `CaseLedgerEntry`, and nothing regenerated or checked them | #3901 |
| The simulation, the default mode, showed embargo acceptance as a unanimous vote, and activity names Vultron does not have | #4730, #4731, #4732 |
| No UI tests, no strict typing, CI path filters that missed changes on the other side of the seam | #4728, #4729 |
| The two app modes shared little and duplicated their layout and controls | removed with the simulation (#4732) |
| Dead code (`protocolActions.ts`, unused components, the ReactFlow dependency, scaffold assets) and stale paths | #4728 |
| CaseActor used for CASE_MANAGER (ADR-0088); Finder used for Reporter (ADR-0078) | #4728, #4736 |
| Sibling scenarios are full copies up to the point where they differ | #4726, #4733 |
| A ledger payload used a non-AS2 activity type (`Expire`) | #4723 |

What was already solid: the state-machine export is generated, committed,
drift-tested, and in sync; the layering is clean; the simulation freeze held.
