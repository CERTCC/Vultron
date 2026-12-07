---
title: "When the host's heavy-check queue is backed up, push and let CI run the tests"
type: learning
timestamp: "2026-12-07T20:00:00Z"
source: ISSUE-5947
---

**Trigger.** A local test gate waits on a `run-heavy.py` slot that other
containers on the same host keep taking.

**Claim.** Do not wait. Run the cheap local checks (ruff, `pyright-changed`,
`prepush-ci-mirror`), push as a draft PR, and let CI report what the tests
would have. The slot file is host-wide, so a free slot is taken by whichever
container asks first.

**Evidence.** On 2026-12-07 three builder agents waited more than an hour for
two slots held in turn by `vultron_sue`, `vultron_inky` and `vultron_pacman`;
one run hit run-heavy's 3,600 s wait limit with no verdict. The maintainer said
CI can tell us the same thing.

**Corroboration to look for.** Whether pipeline skills (build, create-pr) should
fall through to a push automatically after a bounded slot wait.
