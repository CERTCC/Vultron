---
source: NOTES-bt-integration--all-protocol-significant-behavior-must-be-in-the-bt
timestamp: '2026-12-08T19:01:55.287632+00:00'
title: All Protocol-Significant Behavior MUST Be in the BT (intro and anti-pattern
  paragraph)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — BT-06-001 (no "simple enough to skip" threshold, invisible to audit), BT-06-005 and BT-06-006 (post-BT cascade); the `create_prioritize_subtree` pointer stays in the trimmed section
**Superseded by:** BT-06-001, BT-06-005, BT-06-006

---

There is no "simple enough to skip" threshold. Emitting activities,
transitioning RM/EM/CS state, creating or updating protocol-state objects, and
cascading to downstream behaviors (validate → engage/defer) are all BT nodes or
subtrees (BT-06-001, BT-06-005, BT-06-006). A behavior outside the tree is
invisible to analysis, audit, and explainability.

**Post-BT procedural cascade anti-pattern**: calling another use case from
`execute()` after the tree succeeds (`if bt.status == SUCCESS:
SvcEngageCaseUseCase(...).execute()`) hides the cascade. Express it as a child
subtree of the tree instead (`create_prioritize_subtree` in
`report/prioritize_tree.py` is the reusable engage/defer subtree).
