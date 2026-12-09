---
title: "Demo Scenario Tree — Unbuilt Work: Test Starting Points and Open Branches"
status: active
kind: plan
tracks:
  - "#5345"
  - "#5346"
  - "#5347"
  - "#5348"
  - "#5349"
  - "#5681"   # epic: integration tests start from named case states
  - "#5303"   # epic: same confidence with fewer tests
  - "#2053"
  - "#2056"
  - "#1160"   # epic: silence and decline scenarios
  - "#2591"
  - "#3667"
  - "#1279"   # epic: vendor self-report and deployer scenarios
  - "#3671"
  - "#4243"
  - "#4244"
  - "#1278"   # epic: consolidate, split and merge scenarios
description: >
  The scenario tree's unbuilt work: integration tests that start from named
  points on the tree, built once per session and copied per test (TB-15), and
  the branches still to design (silence scenarios, a Vendor's self-report, and
  scenarios that add actors and cases mid-path). The rules for the built tree
  are in demo-scenario-tree.md.
related_specs:
  - specs/testability.yaml
  - specs/demo-ci.yaml
related_notes:
  - notes/demo-scenario-tree.md
  - notes/demo-scenario-registry.md
  - notes/testing-pitfalls.md
relevant_packages:
  - vultron/demo/recordings
  - test
---

# Demo Scenario Tree — Unbuilt Work

The built tree's rules (names, tree index, shared-prefix check, composition)
are in [demo-scenario-tree.md](demo-scenario-tree.md); the branch-point table is
in [demo-scenario-registry.md](demo-scenario-registry.md) § "The path and the
branch-point table".

## Open branches

- **Silence scenarios** (#2053, #2056) may need a non-trigger wait or a
  demo-only clock trigger to show a timeout running out. Decide that when one of
  them is designed, and amend DEMOCI-11-013 then.
- **Future scenarios fit as new choices.** Two-reporter, split and merge
  scenarios (#3671, #4243, #4244) add actors and cases mid-path, which is why
  recordings are keyed by actor and case.
- **Vendor self-report** (#2591, #3667). The root branch point is the
  Reporter's, so a Vendor that finds the vul itself is not one of its choices. It
  is either a second root or the Vendor acting as the Reporter; decide when that
  scenario is designed. Its name begins with `v` either way.

## Test starting points

The multi-actor integration tests start from the same tree (TB-15). A **named
starting point** is a declared step on a scenario path: the point the runner
marks for the shared-prefix check (DEMOCI-11-017), so the harness that builds a
point stops a run there.

- **Build once, copy per test.** Once per session the harness runs a path up to
  the point, in-process, and saves each actor's store; every test loads its own
  copy (TB-15-001, TB-15-002). Sibling tests that replay the same prefix pay for
  it again and test it again, on every CI run.
- **Seed it like the recordings.** Build with the recordings' seeded id source
  and clock (#3901), so every copy is identical across runs (TB-15-003).
- **Each step is tested once.** The test that moves the case from one starting
  point to the next is the only one that runs that step; every other test runs
  only its own acts (TB-15-002).
- **The rebuild check follows the same rule.** It proves a point rebuilds from
  its ledger when the point is built, then replays only each test's own entries
  onto the rebuilt point (TB-15-004, TB-15-005).
- **Finer states are declared steps, not new branch points.** Embargo
  negotiation states the tests need ("Vendor1 proposed a revision", "the
  CASE_MANAGER agreed") are steps on the embargo paths. They add no choice and
  no scenario, so the branch-point table stays the tree's only choices
  (DEMOCI-11-013).
- **A state no story reaches** (a diverged replica, a forced commit failure)
  loads the nearest point and applies the test's own change, rather than building
  a case outside the ledger (TB-15-006).
- **The copy is a SQLite `backup`, not `clone_for_actor`.** `clone_for_actor`
  opens a different actor's empty store. Every in-memory store is named
  `<base>-<slug>` from the configured base and the actor slug (`vultron-<slug>`
  by default), so a saved point needs a name of its own, copied into each test's
  freshly named store (#5345).

## Task order

1. The harness #5345, which stops a run at a step mark, then the pilot #5346,
   then the migrations #5347 and #5348, and last #5349.
