---
title: Roadmap 2027Q1 — Year Goal and This Quarter's Objectives
status: draft
kind: plan
tracks:
  - "#7294"
  - "#7293"
  - "#7271"
  - "#7268"
  - "#7256"
  - "#7197"
  - "#6653"
  - "#5140"
  - "#7196"
  - "#7292"
  - "#2682"
  - "#3796"
  - "#5416"
  - "#5413"
  - "#5411"
  - "#5410"
  - "#3188"
  - "#6977"
  - "#7192"
  - "#6679"
  - "#7377"
  - "#7379"
  - "#7380"
  - "#7381"
  - "#5678"
  - "#7348"
  - "#7349"
  - "#7350"
  - "#7352"
  - "#7355"
  - "#1160"
  - "#7365"
  - "#7364"
description: >
  Draft. The year goal (Vultron piloted on CERT/CC's own case work and available
  for others to try) with its path revised for 2027, and the 2027Q1 objectives:
  Measure a real case, CRA measures, Spec Draft 2, Interconnect research and
  Scenarios, plus the Health budget. It also records the direction decisions from
  the 2027Q1 planning session that the objectives rest on. It takes over from the
  2026Q4 roadmap at the quarter boundary.
related_notes:
  - notes/planning-rules.md
  - notes/roadmap-2026q4.md
---

# Roadmap 2027Q1 — Year Goal and This Quarter's Objectives

**Draft.** Anything here may still change before the quarter starts. How objectives
become milestones, and how the next Focus Epic is chosen: `notes/planning-rules.md`.
The order of work is the Now tier's position on Project #24, not this note.

## Year Goal (through about 2027Q3)

The goal is unchanged from 2026Q4. The Vultron reference implementation has been
**piloted on CERT/CC's own case work** and is **available for others to try**. The
protocol specification stands on its own, so others can implement it.

The path, revised. It is a direction, not a commitment, and it names only the steps
visible from here:

1. **CSAF and the EU Cyber Resilience Act (CRA).** The CRA drives CSAF adoption, and
   it binds many US organizations that have an EU presence. Vultron's support for it
   matters.
2. **Toward a pilot, through the case shadow tool.** The case shadow tool is the
   prototype of a CVD measurement tool. First it reads a VINCE case reliably and
   gives VINCE users case advice. Next it may feed that advice back into VINCE. A
   Sentinel built on the same analysis may later observe an outside case, and
   whether it can influence the case back is decided then.
3. **Interoperability across several systems.** VINCE is one target among several.
   Which others is open.
4. **Native federation is the end state.** Connectors to the systems people already
   use, such as the case shadow tool's case readers, show what Vultron offers them.
5. **The VINCE gateway** is a placeholder. It starts once the case shadow tool's
   advice is further along, and it may be the VINCE project's work, not Vultron's.
6. Beyond the year: an independent second implementation.

## Objectives (milestones due 2027-03-31)

### Measure a real case

The case shadow tool's analysis holds up on real VINCE cases (milestone
`2027Q1 · Measure a real case`). Finish line:

- a checked set of real VINCE cases, each with a coverage number (#7380);
- case advice marks, goal by goal, which judgments rest on inferred times (#7381);
- compound desiderata, which judge presence and order together (#7294), so a missing
  event earns credit only where that is right.

VINCE does not expose fix ready (F) or fix deployed (D), so about half the
desiderata come out unknown on a VINCE case. A request to the VINCE project for
more API data runs in parallel; this objective does not wait on it. Work on the
measures counts toward this objective where its finish line needs it.

Epic #7377 holds the checked case set. Its first child, #7379, is decided when the
task starts: where the checked cases come from (sanitized production cases, cases
cleared by id under ADR-0189, or both) and who checks each case reading. #7309
makes fewer rows of a VINCE case reading rest on inference.

### CRA measures

The EU CRA Profile judges every entry it can. Finish line: #7293 closed, and a
participant can record a report it sent to an authority as a claim (#7271), so the
reporting deadlines can be judged. Sending the report through Vultron, for example
by a call-out that also records it, comes later under the same Epic (#7268, in
Next).

A research spike on what ENISA's reporting platform accepts (#7352) prepares #7268.
The CSAF TC work (#6865) continues as engagement, not as an objective.

### Spec Draft 2

Spec Draft 2 is tagged (#7348). Its plan is revisited early in the quarter (#7349):
scope, finish rule, length (under 1,000 pages printed), organization and
readability. #7192 checks that no known contradiction among protocol requirements
ships in it. The revisit decides whether #3188 and #5411 stay in scope. The Q4
stretch Epics #6278, #3937 and #5407 moved to Later, and #5410 and #5413 to Health.
Draft 2 describes these decided rules:

- a participant builds its case only from the case ledger (#7197, under #6653);
- two validly signed CASE_MANAGER entries at one ledger index are an incident: the
  participant stops applying the case, keeps both entries, logs at ERROR and raises
  it to a human, and does not infer a recovery (recorded on #7140).

The outside review targets Draft 2, in Q2. This changes the 2026Q4 plan, which put
an outside review of Draft 1 first in 2027Q1. An earlier Draft 1 review is welcome;
its findings go to whichever draft is open.

### Interconnect research

Vultron learns what a connection to an outside system other than VINCE would look
like. Finish line: a GHSA research spike (#7350: its APIs, and what coordinating a case
with a GHSA user would look like), with any mapping recorded through the ontology
(#7256).

### Scenarios

Scenarios show that the protocol handles common and uncommon CVD situations, show
how the measures and desiderata play out in them, and serve as the protocol's
integration tests. Finish line: the "Murphy's Law" scenario (#7355, under #1160)
runs end to end, and its measures show in the case shadow tool. The embargo-ending
scenarios (#5678) are next.

### Health (budget)

Protocol-correctness bugs come first: #5410 (holds #7196, the CASE_MANAGER may
ledger an act that could not happen), #6977, #2682 (holds #7292, our sender builds
what our receiver refuses) and #5413. After them come #3796, then #5416, and the
small receive-side Epics #7332, #7200 and #7051.

## Direction Decisions These Objectives Rest On

- **Fix grain.** The protocol can track F per product and D per product and
  deployer (#5140). The prototype holds per-product facts as product statuses and
  rolls F up per vendor (ADR-0220). The rule for rolling D up is open. A
  roll-up the prototype uses is a prototype implementation choice, not a protocol
  requirement.
- **Attributed claims.** A claim is always true as a record: X said Foo. The case
  keeps every author's claim, and readers choose whose word to use.
- **A Case Actor is spawned per case** to hold the CASE_MANAGER role. The receiver's
  "create case" starts it from the case proposal. This is a deployment pattern, not
  a protocol change.
- **Scenarios** do not wait for outside users; they are an objective of their own.

## Not in 2027Q1

- Self-serve start: waits until the case shadow tool is worth trying.
- #2959 (interface versioning): Later, until a second implementation or an outside
  peer exists; ADR-0175 holds one version before 1.0.
- #5295 (self-serve): Later.
- Lining Vultron's event names up with VINCE's measures (#7365): after the checked
  case set exists.

## Quarter Process

A mid-quarter review, around week 6, re-plans objectives that finished and takes in
demand that arrived since the quarter began (`notes/planning-rules.md`).
