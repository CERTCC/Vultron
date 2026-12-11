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
  - "#6278"
  - "#5413"
  - "#5411"
  - "#5410"
  - "#5407"
  - "#3937"
  - "#3188"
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
  Measure a real case, CRA measures, Spec Draft 2, Interconnect research, plus the
  Health budget. It also records the direction decisions from the 2027Q1 planning
  session that the objectives rest on. It takes over from the 2026Q4 roadmap at the
  quarter boundary.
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
   whether it can act back through a call-out is decided then.
3. **Interoperability across several systems.** VINCE is one target among several.
   Which others is open.
4. **Native federation is the end state.** Bridges such as the case shadow tool show
   what Vultron offers people who already run their own tracking systems.
5. **The VINCE gateway** is a placeholder. It starts once the case shadow tool's
   advice is further along, and it may be the VINCE project's work, not Vultron's.
6. Beyond the year: an independent second implementation.

## Objectives (milestones due 2027-03-31)

### Measure a real case

The case shadow tool's analysis holds up on real VINCE cases. Finish line:

- a checked set of real VINCE cases, each with a coverage number;
- case advice marks, goal by goal, which judgments rest on inferred times;
- compound desiderata, which judge presence and order together (#7294), so a missing
  event earns credit only where that is right.

VINCE does not expose fix ready (F) or fix deployed (D), so about half the
desiderata come out unknown on a VINCE case. A request to the VINCE project for
more API data runs in parallel; this objective does not wait on it. Work on the
measures counts toward this objective where its finish line needs it.

Open, decided when the task starts: where the checked cases come from (sanitized
production cases, cases cleared by id under ADR-0189, or both) and who checks each
case reading.

### CRA measures

The EU CRA Profile judges every entry it can. Finish line: #7293 closed, and a
participant can record a report it sent to an authority as a claim (#7271), so the
reporting deadlines can be judged. Sending the report through Vultron, for example
by a call-out that also records it, comes later (#7268).

A research spike on what ENISA's reporting platform accepts (#7352) prepares #7268.
The CSAF TC work (#6865) continues as engagement, not as an objective.

### Spec Draft 2

Spec Draft 2 is tagged (#7348). Its plan is revisited early in the quarter (#7349):
scope, finish rule, length (under 1,000 pages printed), organization, readability,
and a check that no known contradiction among protocol requirements ships in it.
Draft 2 describes these decided rules:

- a participant builds its case only from the case ledger (#7197);
- two validly signed CASE_MANAGER entries at one ledger index are an incident: the
  participant stops applying the case, keeps both entries, logs at ERROR and raises
  it to a human, and does not infer a recovery.

The outside review targets Draft 2, in Q2. An earlier Draft 1 review is welcome; its
findings go to whichever draft is open.

### Interconnect research

Vultron learns what a connection to an outside system other than VINCE would look
like. Finish line: a GHSA research spike (#7350: its APIs, and what coordinating a case
with a GHSA user would look like), with any mapping recorded through the ontology
(#7256).

### Health (budget)

Protocol-correctness bugs come first, such as #7196 (the CASE_MANAGER may ledger an
act that could not happen) and #7292 (our sender builds what our receiver refuses).
After them come #3796, then #5416.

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
- **Scenarios** demonstrate common and uncommon CVD situations, show how the
  measures play out in them, and serve as the protocol's integration tests. They do
  not wait for outside users. The first new one is a "Murphy's Law" case (#7355).

## Not in 2027Q1

- Self-serve start: waits until the case shadow tool is worth trying.
- #2959 (interface versioning): Later, until a second implementation or an outside
  peer exists; ADR-0175 holds one version before 1.0.
- #6969, #6461 and #5295: Later, unless the "Measure a real case" finish line needs
  them.
- Lining Vultron's event names up with VINCE's measures (#7365): after the checked
  case set exists.

## Quarter Process

A mid-quarter review, around week 6, re-plans objectives that finished and takes in
demand that arrived since the quarter began (`notes/planning-rules.md`).
