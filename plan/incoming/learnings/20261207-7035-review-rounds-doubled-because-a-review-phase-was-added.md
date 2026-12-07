---
title: "Review rounds per PR doubled because a pre-push review was added, not because the rule corpus grew"
type: learning
timestamp: "2026-12-07T20:00:00Z"
source: ISSUE-7035
signal: theme-candidate
---

**Trigger.** You read a rise in review-fix commits per PR as a sign that reviews
are getting noisier, or that the growing spec corpus is producing more findings.

**Claim.** Count review rounds per phase before you explain a trend. The headline
rise came almost entirely from a new phase: the fresh-agent pre-push review
(66e5ca2f8, 2026-10-15) adds its own "address pre-push review" commits. The
post-push triage rate per PR stayed flat. A second pass after the pre-push one is
not redundant: it still finds real defects.

**Evidence.** Review rounds per merged PR went from 0.79 (wk38-41) to 1.24
(wk46-50). Of that, pre-push added about 0.41 and post-push triage stayed at
about 0.8. Over the same span spec requirements went from 2,986 to 5,829, but
spec-conformance findings per triage fell from 1.03 to 0.56. Of 302 PRs that had
both reviews, 109 (36%) still drew a post-push FAIL, mostly logic defects (77)
and untested paths (31). In a sample of 14 such FAILs, 9 were real bugs
(#6639, #6179, #5933, #5508) and 5 were wording findings graded too high (#7038).

**Corroboration to look for.** Once #7035 keeps a per-finding record, check
whether post-push findings sit in code the pre-push review saw or in code added
after it.
