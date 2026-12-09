---
source: NOTES-testing-pitfalls--delete-devlogs-before-running-the-invariant-harness-locally
timestamp: '2026-12-08T18:54:54.065970+00:00'
title: Delete devlogs/ Before Running the Invariant Harness Locally
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — the autouse fixture `_devlogs_in_a_temp_dir` in
`test/demo/conftest.py` points `DEVLOGS_DIR` at a fresh temp directory for every
demo test, so `test_rv_demo.py` no longer writes into the checkout's `devlogs/`.
**Superseded by:** `test/demo/conftest.py::_devlogs_in_a_temp_dir`.

---

### Delete `devlogs/` Before Running the Invariant Harness Locally

`test/demo/test_rv_demo.py` runs the demo in-process and writes real ledger files
into the gitignored repo-root `devlogs/`. `test/ci/invariants/` then reads them
instead of skipping, and a second run accumulates two chains whose `prevLogHash`
values mismatch. `rm -rf devlogs/` after the integration suite and before the
invariant harness (#2274).
