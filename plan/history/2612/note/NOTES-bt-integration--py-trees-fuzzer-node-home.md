---
source: NOTES-bt-integration--py-trees-fuzzer-node-home
timestamp: '2026-12-08T19:01:55.774629+00:00'
title: 'py_trees Fuzzer Node Home: vultron/demo/fuzzer/'
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — BT-16-001..007 place the nodes and name the docstring fields; the note said `embargo.py` where BT-16-004 says `embargo/`. The vul_discovery fact stays as a stub
**Superseded by:** BT-16-001..007

---

### py_trees Fuzzer Node Home: `vultron/demo/fuzzer/`

py_trees re-implementations of `vultron/bt/` fuzzer nodes go in
**`vultron/demo/fuzzer/`**, never `vultron/core/behaviors/` (BT-16-004): they
are simulation stubs for call-out points, not protocol
behavior. Modules mirror the simulator: `base.py` (probabilistic base types),
`embargo.py`, `messaging.py`, and `report_management/`.
`vultron/bt/vul_discovery/fuzzer.py` is intentionally not ported: discovery
happens upstream of Vultron, which starts at `Offer(VulnerabilityReport)`.

Each fuzzer node's docstring names (BT-16-005):

1. its semantic function in the CVD process;
2. the external input it simulates — **system integration**, **human
   decision**, or **environmental check**;
3. its approximate success probability (the `WeightedBehavior` subclass);
4. its automation potential (High / Medium / Low / N/A).
