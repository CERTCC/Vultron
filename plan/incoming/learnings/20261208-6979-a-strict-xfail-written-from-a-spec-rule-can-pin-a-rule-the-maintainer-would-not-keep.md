---
title: "A strict xfail written from a spec rule can pin a rule the maintainer would not keep; confirm the rule before building its enforcement"
type: learning
timestamp: "2026-12-08T22:00:00Z"
source: ISSUE-6979
signal: theme-candidate
---

**Trigger.** A Bug says code breaks a requirement, its evidence is a strict
`xfail` written only from the requirement's text (a "give every binding
requirement a real test" sweep), and the fix would change what actors can
build or send.

**Claim.** The `xfail` shows the code and the text disagree, not which one is
wrong. When the requirement was never enforced and the code's behavior has a
plausible use, ask the maintainer which side is right before building the
enforcement.

**Evidence.** Two Bugs from #5991's test sweep in one epic run of Epic #2578.
Bug #6980 (case-creation order) became a spec fix: the order CM-14 asked for would
have stopped the reporter from receiving the case (PR #7087). #6979 (a case
with no report, CM-05-002) was built as enforcement first: the required field
and its migration touched about 400 test files in PR #7135. The maintainer then
ruled that placeholder cases with no report are allowed, and the PR was reset
to a spec restatement and one test.

**What would confirm it.** A third Bug from the same sweep whose resolution is
a spec change rather than a code change.

**How to apply.** In `bugfix` Phase 3, when the only evidence is a strict
`xfail` written from the spec and the code's behavior has a real use, raise
"is the rule right?" as a queued question that holds the build, since a "no"
throws the fix away.
