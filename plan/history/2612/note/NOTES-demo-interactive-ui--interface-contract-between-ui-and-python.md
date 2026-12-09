---
source: NOTES-demo-interactive-ui--interface-contract-between-ui-and-python
timestamp: '2026-12-08T19:02:44.598758+00:00'
title: Interface Contract between ui/ and Python — built rows and TypeScript rules
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered and redundant — the built seams (#4427, #4725, #3901, #4729, #4727) and the TypeScript-side rules are stated in ui/AGENTS.md; only the two planned rows stay
**Superseded by:** ui/AGENTS.md §5, §7, §9

---

## Interface Contract between `ui/` and Python

Every protocol fact the UI uses comes from Python as a generated, committed,
drift-checked artifact (ADR-0128's rule), never as a hand-kept TypeScript copy.
Most are checked on every change; the recordings are checked daily on `main`
(table below).
Nothing in `vultron/` imports `ui/`; the only dependency runs from the
exporters to the files they write.

| Seam | Producer | Consumer | Guard | Status |
|---|---|---|---|---|
| State machines (`ui/src/data/protocol_states.json`) | `uv run export-demo-states` | `ui/src/protocol.ts` | drift test in `test/metadata/demo_scenarios/` | built (EM read from the EM transition table since #4427) |
| Semantic registry table (`ui/src/data/semantic_registry.json`) | `uv run export-demo-semantics` | `ui/src/semanticRegistry.ts` (ledger parser and mapper) | drift test in `test/metadata/demo_scenarios/` | built (#4725) |
| Recordings (`ui/src/recordings/<scenario>/case-actor.jsonl`, the canonical ledger only, and `steps.json`, the ledger tail at each declared step) | `uv run export-demo-recordings` (`vultron/demo/recordings/`), each scenario run in process with seeded ids and a stepping clock; every replica is checked against the canonical ledger and not stored | Log Replay, offline mode | golden replay files in `ui/src/utils/replay-golden/` (`replayGolden.test.ts`, rewritten by `npm test -- -u`); the daily `demo-recordings` workflow also regenerates the tree index and files a refresh Task (artifact rooted at `ui/src/`, holding `recordings/` and `data/scenario_tree.json`) when a recording differs from a fresh run on `main` (PRs are never blocked; a few days of lag is accepted, #5462); a smoke test in `test/demo_recordings/`; `CaseLedgerEntry` validation in `test/demo_unit/test_recordings.py` | built (#3901) |
| Ledger types (`ui/src/data/ledgerTypes.ts`: `CaseLedgerEntry`, `ParticipantStatus`, `ParticipantTrackingId`, `CaseStatus`, `CaseParticipant` and `EmbargoConsent` as TypeScript interfaces and as `LEDGER_SHAPES` field lists, a set field carrying its `uniqueBy` key) | `uv run export-demo-ledger-types`, from the core models | `ui/src/utils/caseLedgerParser.ts` (types), `ledgerShape.ts` (each loaded line checked; a failing line is shown, not replayed) and `replayLanes.ts` (lane labels from `caseRoles`) | drift test in `test/metadata/demo_scenarios/` and the `demo-ledger-types-sync` hook | built (#4729) |
| Scenario-tree index (`ui/src/data/scenario_tree.json`) | `uv run export-demo-tree`, from the branch-point table, the choices of each scenario's story and the recordings' case ids | offline mode, live branch points (no reader yet) | drift test in `test/metadata/demo_scenarios/` and the `demo-tree-sync` hook; byte-identical shared-prefix check over every pair of recordings (`test/demo_unit/test_recordings.py`) | built (#4727) |
| Live ledger stream | `GET /api/v2/actors/{id}/demo/cases/{case_id}/log/stream` | live mode (#3642); the case shadow tool's live reader | stream integration tests | server built (#3641); shadow tool client built (#6531); UI client planned |
| Branch-point choices | trigger endpoints (`/actors/{id}/trigger/{behavior}` and `/actors/{id}/demo/{behavior}`) | live mode (#3643) | — | planned |

Rules for the TypeScript side:

- A ledger entry's meaning is its `semanticType`, which equals the registry's
  semantic type for its AS2 payload (ADR-0140). The UI reads the exported
  registry table; it never keeps its own list of event names or phrasing.
- TypeScript types for anything the UI reads match the current Python models,
  and a Python test fails when a field the TypeScript side declares is gone.
- Loading a ledger validates its shape. An unrecognized semantic type is shown
  as such, never dropped silently.
- Lane identity comes from actor ids and roles in the ledger, never from
  container hostnames or display names.
