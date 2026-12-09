---
title: Interactive Demo UI — Scenarios and Architecture
status: active
kind: plan
tracks:
  - "#676"
  - "#3642"
  - "#3643"
  - "#4730"
  - "#4731"
  - "#4732"
description: >
  Design for the Vultron interactive demo UI: a React dashboard for stakeholder
  presentations that shows only what the real system did. Live, it watches each
  actor's case ledger over a prototype-only SSE stream; offline, it replays a
  recorded scenario tree regenerated deterministically from the real scenario
  code. The presenter walks the tree's authored choices in both modes. Records
  the seams between ui/ and the Python code still to build and the remaining
  Task sequence under epic #676.
related_notes:
  - notes/demo-future-ideas.md
  - notes/demo-scenario-registry.md
  - notes/demo-scenario-tree.md
  - notes/demo-scenario-authoring.md
  - notes/case-ledger-authority.md
  - notes/configuration.md
related_specs:
  - specs/multi-actor-demo.yaml
  - specs/triggerable-behaviors.yaml
  - specs/demo-report.yaml
  - specs/demo-ci.yaml
  - specs/semantic-extraction.yaml
  - specs/case-ledger-processing.yaml
relevant_packages:
  - ui
  - vultron/demo/scenario
  - vultron/demo/recordings
  - vultron/metadata/demo_scenarios
  - vultron/semantic_registry
  - vultron/adapters/driving/fastapi/routers
  - vultron/adapters/driving/fastapi/ledger_stream.py
---

# Interactive Demo UI — Scenarios and Architecture

Decision records: ADR-0104 (the demo UI, amended 2026-10-15), ADR-0098 (scenarios
self-register, amended 2026-10-15 for the scenario tree), and ADR-0140 (a ledger
entry's semantic type is the registry label of its AS2 payload).
Vocabulary: the **Demo** section of `CONTEXT.md` (scenario tree, branch point,
choice, ending, scenario, recording).

This is presentation tooling, not protocol work. It generates no `specs/`
requirements of its own; everything below is design guidance.

---

## Purpose

The goal of the interactive demo UI is to make Vultron's CVD protocol
behavior legible and compelling to non-technical stakeholders — primarily
government funders and program managers, then industry practitioners
(vendors, coordinators, CNA staff). Watching Python logs scroll by
convinces developers; it does nothing for funders. The UI replaces logs
with a live, interactive visualization of protocol state and message
exchange that tells a story.

### Target audiences (in priority order)

1. **Government funders / program managers** — Does this work? Is it
   worth continued investment?
2. **Industry security teams** (vendors, coordinators, CNA staff) — Does
   this fit into real CVD workflows? Would I use it?
3. **Policy researchers / academics** — Is the protocol formally correct?
   (This group requires the most polish; they come after 1 and 2 have
   bought in.)

---

## Decisions

ADR-0104, as amended on 2026-10-15, records the decisions this design builds on:
the React app in `ui/` (the timeline drawn as SVG, without ReactFlow), the real
system's ledgers as the only source of truth, one scenario tree whose authored
choices are offered offline and live alike, the TypeScript simulation kept only
until the recorded tree covers its branch points (#4732), an operator-side
dashboard that is the watching half of a Sentinel, and an SSE stream polled
server-side.

**Quality bar: sized to the risk.** Test what could show the audience something
Vultron did not do — ledger parsing and mapping, tree walking, and every
generated artifact the UI reads. Rendering and layout are checked by eye.

---

## Interface Contract between `ui/` and Python

Every protocol fact the UI uses comes from Python as a generated, committed,
drift-checked artifact (ADR-0128's rule), never as a hand-kept TypeScript copy.
Nothing in `vultron/` imports `ui/`; the only dependency runs from the
exporters to the files they write. The built seams (state machines, semantic
registry table, recordings, ledger types, scenario-tree index) and the rules for
the TypeScript side are in `ui/AGENTS.md` §5, §7 and §9. The seams still to
build:

| Seam | Producer | Consumer | Status |
|---|---|---|---|
| Live ledger stream | `GET /api/v2/actors/{id}/demo/cases/{case_id}/log/stream` | live mode (#3642) | server built (#3641); UI client planned |
| Branch-point choices | trigger endpoints (`/actors/{id}/trigger/{behavior}` and `/actors/{id}/demo/{behavior}`) | live mode (#3643) | planned |

---

## Architecture

### Data path

```text
actor container (actor0 … actor4, case-actor; may host several actors)
  └─ GET /api/v2/actors/{id}/demo/cases/{case_id}/log/stream   (SSE, prototype-only)
        ▲  one stream per actor — each shows that actor's replica
        │
  ui compose service: serves built ui/ and reverse-proxies /<service>/…
        ▲
  browser (EventSource per actor)  ──POST trigger──▶  actor the presenter plays
```

- **Reverse proxy, not CORS.** Actor containers publish ephemeral host ports
  and the server has no CORS middleware. The UI's compose service serves
  the built app and proxies each actor under one origin, so the Vultron
  server needs no change.
- **One stream per actor, not per container.** A container can host several
  actors, each with its own store. The canonical case and ledger live in the
  dedicated `case-actor` container; each participant container holds its
  replica. Live mode picks its streams the way the report tool picks its
  ledgers — the `LedgerDumpTarget` list each scenario module builds
  (`vultron/demo/helpers/ledger_dump/`) — so it never misses the case
  manager's authoritative ledger.
- **Per-replica view.** Because the dashboard reads every actor, it can
  show replica convergence side by side — the same per-actor presence view
  `vultron/demo/report/` builds after the fact (DRPT-02-005).

---

## Choose-Your-Own-Adventure (CYOA) Model

The human viewer "plays" one or more actors, making real protocol decisions
at key branch points. The human is explicitly assigned a role at each
decision: **"As the Vendor, choose one of the following..."** Choices POST to
the same trigger endpoints the Python demo scripts use
(`POST /actors/{id}/trigger/{behavior}`, `POST /actors/{id}/demo/{behavior}`);
the UI then animates from the ledger entries that result. It never invents
state client-side.

### Branch points (in priority order)

1. **Report validation** — As the Vendor: validate / invalidate-hold /
   invalidate-close. *First to build, on the `rv` path.*
2. **Embargo negotiation** — As the Reporter or Vendor: accept the proposed
   embargo / reject / counter-propose different terms
3. **Publication** — As any participant: publish on the agreed date /
   announce early publication / request embargo extension
4. **Embargo collapse** — As participants: re-negotiate / agree to
   accelerate
5. **Case ownership transfer** — As the Vendor: retain ownership / offer to
   a Coordinator

The full set of branch points corresponds to the protocol decision nodes the
original Vultron simulator exposed via fuzzer BT nodes; any place a demo
script calls a trigger that advances protocol state is a candidate.

### Presentation paths

The earlier three-presentation set maps onto paths through the scenario tree.
All share one UI; only the number of actor lanes differs.

| Presentation | Narrative | Path today |
|---|---|---|
| A — Two-Actor | Reporter reports directly to a single vendor | `rv` |
| B — Coordinator | Reporter routes through a neutral coordinator | `rcv` |
| C — Multi-Vendor | A shared component's vendor set expands | `rvv`, `rvcv-*`, `rcvcv` |

### Scripted baseline

The Python demo scripts remain **automated puppeteers** that take the
happy-path branch at every decision. A presenter can run a script while the
audience watches the UI animate — this is the first live milestone, before
any branch point is interactive.

---

## Layout and Actor Scorecards

```text
┌─────────────────────────────────────────────────────────┐
│  VULTRON DEMO   [Branch: rv ▸]   [Reset]   [Run Auto]   │
│  CERT/CC — Research Prototype                           │
├─────────────────────────────────────────────────────────┤
│  [Reporter] ──msgs──> [Vendor] ──msgs──> [CASE_MANAGER] │
│   scorecard            scorecard            scorecard   │
├─────────────────────────────────────────────────────────┤
│  Message Timeline (newest at top, history grows down)   │
└─────────────────────────────────────────────────────────┘
```

- **Top**: actor network graph with animated message edges; each actor
  node carries a scorecard.
- **Bottom**: vertical swimlane timeline, newest at top — sender → receiver,
  activity type, human-readable description.
- **Landing page**: the scenario tree's root branch point (the Reporter
  choosing whom to tell), with CERT/CC branding and a
  "Research Prototype — Not for Production Use" disclaimer.
- **Scorecard**: LED-style RM / EM / CS indicators (raw labels such as
  `RM.V` on hover, not primary), a plain-language narrative label
  ("Embargo active", "Waiting for vendor response"), and role badges
  (REPORTER, VENDOR, COORDINATOR, CASE_MANAGER).

---

## Task Sequence (epic #676)

Design Ideas and Concerns come first and are decided interactively; the Tasks
they block wait for them.

1. **Offline mode.** Idea #4730 (presentation design) → #4731 (offline
   choose-your-own-adventure mode) → #4732 (delete the simulation).
2. **Live mode.** #3642 (watch a running scenario) → #3643 (branch points
   through real triggers) after #4730.

---

## Open Questions / Future Work

- **Sandbox mode**: an off-tree mode offering every action the protocol
  allows. It would need either protocol rules in the client or a server
  endpoint listing the triggers a role may call; both need their own design.
- **State machine visualization**: LED-style indicators need a visual design
  pass; the SVG state diagrams in the Vultron docs are a candidate base.
- **Container startup**: whether "Start Demo" spins up containers or assumes
  they are already running.
- **Accessibility**: the timeline must be usable by viewers who cannot read
  color-coded state indicators.
- **Later branches**: failure-mode endings (embargo collapse, vendor decline,
  reporter going silent) become new branch points in the scenario tree.
