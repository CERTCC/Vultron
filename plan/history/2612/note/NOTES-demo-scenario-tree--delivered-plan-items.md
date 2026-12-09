---
source: NOTES-demo-scenario-tree--delivered-plan-items
timestamp: '2026-12-08T19:05:15.294727+00:00'
title: Demo scenario tree — delivered plan items (split into guidance + plan note)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #4747, #5344, #5613, #5652, #6025, #6026, #6028 and #6194 are closed; the built tree's rules stay in demo-scenario-tree.md (now kind: guidance, so the ~30 code, spec and workflow references to its § Composition and § Shared-prefix check still resolve) and the unbuilt items moved to demo-scenario-tree-plan.md
**Superseded by:** notes/demo-scenario-tree.md (guidance); notes/demo-scenario-tree-plan.md (plan)

---

- **Make one act cheap first.** In #5344's profile one received act reread the
  case 90 times (743 reads of 73 records); that per-act cost is paid on every
  step, starting points or not. `_pending_announce_index` already reads only
  the outbox rows queued since its last snapshot (#4906).

## Task order

1. Test starting points: #5344 (one act cheap) and #5345 (the harness, which
   stops a run at a step mark), then the pilot #5346, then the migrations
   #5347 and #5348, and last #5349.
2. The clock-reading read path that keeps a shared stretch from being
   byte-stable: #5652. The plot manifest it follows is committed.

### Trimmed from § "The tree is declared in code"

- **Open consideration: silence scenarios** (#2053, #2056) may need a
  non-trigger wait or a demo-only clock trigger to show a timeout running out.
  Decide that when one of them is designed, and amend DEMOCI-11-013 then.
- **Future scenarios fit as new choices.** Two-reporter, split and merge
  scenarios (#3671, #4243, #4244) add actors and cases mid-path, which is why
  recordings are keyed by actor and case.
- **Open consideration: Vendor self-report** (#2591, #3667). The root branch
  point is the Reporter's, so a Vendor that finds the vul itself is not one of
  its choices. It is either a second root or the Vendor acting as the Reporter;
  decide when that scenario is designed. Its name begins with `v` either way.

  committed. A per-scenario run now gives the same bytes as the whole-tree
  one, so it is usable for looking: what made the two disagree was a
  scenario's position in the process, and both causes are closed — a
  pending-assertion lookup read the stepping clock, and the store that holds
  those entries is process-global and was not dropped between runs, so the
  first scenario of a process stamped `rcv-embargo`'s
  `activate_embargo_on_case` entry 80 ms later than any later one (#5591).