---
title: Case Ledger JSONL Parsing — State Extraction and Tolerant Parsing Patterns
status: active
kind: guidance
description: >
  Rules for consumers of case-ledger JSONL: search every nesting layer and every
  live spelling of RM/EM/VF/D/PXA state, and tolerate a malformed field in one
  row. Partitioning multi-case logs by case is DRPT-02-006.
related_specs:
  - specs/case-ledger-processing.yaml
  - specs/demo-report.yaml
related_notes:
  - notes/case-ledger-authority.md
  - notes/case-event-history.md
  - notes/sync-ledger-replication.md
  - notes/status-dimension-objects.md
relevant_packages:
  - vultron/core/behaviors/sync
  - vultron/measure/ledger
  - vultron/demo/report
  - test/ci/invariants/common.py
---

# Case Ledger JSONL Parsing — State Extraction and Tolerant Parsing Patterns

The reference implementation is `vultron/measure/ledger/fields.py`
(`candidate_dicts`, `dimension_state`, `read_dimension_state`), which the demo report
and the measure layer share; `test/ci/invariants/common.py` holds the invariant-side
accessors. Reuse them instead of writing a new walker.

## Search Every Layer and Every Spelling

A dimension state in a `payloadSnapshot` can sit at several depths and in several
spellings, all of which occur in real devlogs. A consumer that misses one reports
`None` for every affected row (#2232).

- **Depth**: the snapshot root, `object` / `object_` (an `Add` activity), a
  nested `caseStatus` / `case_status`, and each item of a case's
  `caseStatuses` list.
- **Spelling**: the bare value (`{"rm": "ACCEPTED"}`, ADR-0211), the one-key
  mapping (`{"rm": {"state": "ACCEPTED"}}`, ADR-0036), and the flat keys
  (`rmState`, and the legacy `rm_state`). `ParticipantStatus` no longer accepts
  `rm_state` (SDO-03-003), but a log reader still tolerates it, consistent with
  DRPT-02-003. Logs older than ADR-0075's VF/D split carry `vfd_state`, which
  nothing translates.

Confirm the current shape with `model_dump(by_alias=True)` on the status model
instead of guessing.

## Tolerate One Bad Row

A malformed field inside a parsed entry degrades one timeline row; it does not
abort the report through the `ReportError` boundary. A line that is not JSON at
all still aborts it, with a non-zero exit (DRPT-01-004, `_load_jsonl` in
`vultron/demo/report/timeline.py`):

- A corrupt `logIndex` coerces to a fallback (for example `-1`).
- `payloadSnapshot.actor` may be an inline object; take its `id`
  (DRPT-02-003).
