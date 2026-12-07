---
title: "The pre-push mirror's carve-outs were exactly the checks still failing in CI"
type: learning
timestamp: "2026-12-07T20:00:00Z"
source: ISSUE-7027
signal: theme-candidate
---

**Trigger.** You leave a check to CI because the job it belongs to is slow, and
expect the local mirror to stop CI rounds on mechanical failures.

**Claim.** Decide per check, not per job. A cheap deterministic check that sits
inside a slow CI job keeps costing a CI round each time it fails. Compare the
mirror's carve-outs with the subjects of recent `fix(ci)` commits.

**Evidence.** After `prepush-ci-mirror` landed (2026-11-02), about 12 `fix(ci)`
commits wrapped docstring or spec lines to 88 characters and about 9 recorded a
new page in the legacy URL baseline. The line-length test runs only in CI's
guard-tests job (94 s, left to CI), though alone it takes about 22 s. The
legacy URL check runs only in the site build, also left to CI, and recording a
page is a manual `--snapshot` step only the build-docs skill mentions.

**Corroboration to look for.** CI-fix commits for these two causes should stop
after #7027 and #7033 land; rank the next most frequent `fix(ci)` cause the same
way.
