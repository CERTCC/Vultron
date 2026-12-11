---
source: NOTES-bt-pitfalls--never-construct-createparticipantstatusnode-inside-another-nodes-update
timestamp: '2026-12-11T15:51:13.610112+00:00'
title: Never Construct `CreateParticipantStatusNode` Inside Another Node's `update()`
type: note
---

**Archived:** 2026-12-11
**Reason:** redundant — the specs carry the rule, the reason and both ratchets
**Superseded by:** BTND-10-004, BT-25-001

---

## Never Construct `CreateParticipantStatusNode` Inside Another Node's `update()`

A node constructed inside another's `update()` never gets `setup()`, so its
DataLayer and blackboard wiring are empty, and a surrounding `try/except` swallows
the result. Build it in `__init__` and compose it as a child of the node's own
subtree, never a nested `BTBridge.execute_with_setup` run (BTND-10-004,
BT-25-001); `TransitionCStoFixReady` is the pattern. Enforced by
`test/architecture/test_participant_status_validation.py` and
`test/architecture/test_nodes_run_no_nested_tree.py`.
