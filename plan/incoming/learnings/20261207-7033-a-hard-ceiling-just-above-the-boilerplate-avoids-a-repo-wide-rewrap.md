---
title: "A linter's hard ceiling set just above the longest boilerplate line catches the worst lines without a repo-wide rewrap"
type: learning
timestamp: "2026-12-07T20:00:00Z"
source: ISSUE-7033
---

**Trigger.** A linter rule stays off because existing code has thousands of
violations and the linter takes no baseline, so a custom ratchet does the work.

**Claim.** Measure the violation lengths before you choose between the ratchet
and a full cleanup. A ceiling just above the longest line in shared boilerplate
turns the linter on cheaply; keep the stricter target for added lines only.

**Evidence.** ruff W505 at 88 flags 4,097 lines, 3,090 of them one line of the
CMU license header (94 characters, in every file). The remaining 1,007 have
median 94, 75th percentile 99 and maximum 169. At 100, 221 lines in 122 files
need a wrap; at 120, 36 lines in 22 files.

**Corroboration to look for.** After #7033, pre-commit should catch overlong
doc lines in about a second, and the custom 88 ratchet should report only lines
between 89 and 100.
