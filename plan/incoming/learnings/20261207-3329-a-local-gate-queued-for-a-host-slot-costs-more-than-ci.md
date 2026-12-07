---
title: >-
  A local test gate that waits for a host-wide heavy-check slot delays a push
  that CI would have answered sooner
type: learning
timestamp: '2026-12-07T20:30:00+00:00'
source: ISSUE-3329
signal: spec-gap
---

**Trigger.** A build or `pr-ship` agent's targeted gate or `pyright-changed`
run prints `run-heavy: all 2 heavy-check slots on this host are busy; waiting`.
The agent then reports "waiting for the gate" for a long time. The slot
holders are often agents in another dev container on the same host.

**Claim.** PAD-18-001/008 make the targeted gate a precondition of the first
push. They do not say what to do when the gate cannot start. The heavy-check
slots are shared by every container on the host (#5947), so one epic run
cannot shorten the wait. A gate that is only queued has found nothing.
CI has more capacity, and it runs the same tests and more on the pushed head.
In that situation, pushing the draft and reading CI's result is faster, and
CI stays the gate. A check that ran and failed still blocks the push.

**Evidence.** Epic #3329 run, 2026-12-07, agent cap 3:

- The #6922 gate was queued from 18:25 and had not started at 19:57. The
  heavy-check slots were held by `vultron_clyde` agents in `/tmp/wt-6897` and
  `/tmp/wt-6899`.
- The #6077 re-run gate waited over an hour, gave up, and was re-queued.
- The #4187 whole-project pyright run exited 75 after its slot wait timed out.
  Whole-project pyright is CI's anyway, under PAD-18-026/027. The orchestrator
  had asked for it by mistake.

None of the three wave-1 PRs opened in the first two hours. The maintainer:
"if you're only waiting on things that CI could have already told you, just
push them and check on CI. there's less contention in the cloud than local".
This extends their 2026-11-05 direction that a local *timeout* is not a reason
to hold a push.

**Implication.** PAD-18 needs a clause for a local check that is queued or
timed out on a slot, as against one that ran and failed. The first kind does
not hold the push; the PR body says the check was left to CI. Candidate homes:

- the `run-tests` and `create-pr` skills, where an exit 75, or a slot wait past
  a set limit, means "push the draft";
- `work-epic-tasks` stall detection, where "queued for a slot" counts as a
  stall the orchestrator resolves by telling the builder to push.
