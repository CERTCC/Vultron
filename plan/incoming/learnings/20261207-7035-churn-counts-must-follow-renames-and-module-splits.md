---
title: "File churn counts must follow renames and module-to-package splits, or the hottest modules look deleted"
type: learning
timestamp: "2026-12-07T20:00:00Z"
source: ISSUE-7035
---

**Trigger.** You rank files by how often they changed, to find where work keeps
being redone.

**Claim.** Trace each path forward through renames, and treat `X.py` replaced by
a package `X/` in one commit as the same module. Git records no rename for a
split, because no single new file is similar enough to the old one.

**Evidence.** A first pass over 2026-09 to 2026-12 listed
`core/ports/trigger_activity.py`, `behaviors/sender_entitlement.py` and
`received/_bt_verdict.py` as deleted. All three had been split into packages
(09f454864, 7a496243d), and `_bt_verdict/` later moved whole to
`behaviors/case/received_run/` (#5774). Followed, `trigger_activity/` became
the busiest module (96 PRs over 12 weeks) and `sender_entitlement/` had 12
names in 8 weeks.

**Corroboration to look for.** Count bug-fix commits separately from
review-fix commits: the hot files' bug-fix share was only 5-22%.
