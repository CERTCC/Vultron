---
source: NOTES-git-workflow-pitfalls--never-merge-on-red-a-red-main-gets-one-fix-pr
timestamp: '2026-12-11T15:51:13.198674+00:00'
title: Never Merge on Red; a Red `main` Gets One Fix PR
type: note
---

**Archived:** 2026-12-11
**Reason:** redundant — completeness-doctrine states every claim
**Superseded by:** .agents/skills/shared/completeness-doctrine.md § Never Merge on Red; PAD-11-006

---

## Never Merge on Red; a Red `main` Gets One Fix PR

A PR with any failing check is not mergeable. "Pre-existing", "unrelated",
"flaky" and "passed on rerun" are claims, not evidence
(`.agents/skills/shared/completeness-doctrine.md` § "Never Merge on Red";
ISSUE-4189).

- **A red `main` gets exactly one fix PR.** Every other PR waits for it to
  land, then re-runs CI against the fixed base; none merges past the red and
  none opens a second fix for the same failure. Never rebase an open PR onto it
  (PAD-11-006).
- **A flaky check may be re-run once, and only when it is already tracked**:
  an open `flaky-test` issue holds a reproduction (see
  [flaky-tests](flaky-tests.md)) and the PR body names it. Without one, file it
  first; the PR stays held until the check is green on its own or the cause is
  fixed.
- **Hooks are not skipped** (`--no-verify`, `SKIP=`). The one exception is the
  devcontainer `actionlint` hang ([devcontainer-tooling](devcontainer-tooling.md)).
