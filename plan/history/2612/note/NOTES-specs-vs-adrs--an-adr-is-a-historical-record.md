---
source: NOTES-specs-vs-adrs--an-adr-is-a-historical-record
timestamp: '2026-12-08T18:58:52.706902+00:00'
title: An ADR Is a Historical Record (body and no-scrub subsection)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — `docs/adr/index.md` § "Revising vs. amending an ADR" states each consequence (refactor never obliges an ADR edit, constraints in specs/notes citing the ADR, no pointing into a body, MS-11-007 and its test, aged references not a defect, forward-only `adr-added-reference-check`, `lint_suppress` opt-out, what stays in the body), and ADR-0127 holds the no-advisory and no-merge-blocking-check reasoning.
**Superseded by:** `docs/adr/index.md` § "Revising vs. amending an ADR"; ADR-0127; MS-11-004/007/011; MS-15-006/007.

---

## An ADR Is a Historical Record; Specs and Notes Are the Current State

An ADR answers what we decided and why, given what we knew at the time — an
answer that cannot go stale, because the past does not change (ADR-0127). Specs
and notes describe the current codebase and carry a currency obligation an ADR
does not. Consequences:

- **A refactor is never responsible for updating an ADR.** When an ADR names a
  function or path later renamed or deleted, the decision still stands; only its
  description of the code has aged. Nothing fails on a stale symbol in an ADR
  body, deliberately.
- **A constraint future code must obey does not live in an ADR body.** Put it in
  a spec requirement when testable, or a `notes/` file when design insight, and
  cite the ADR as provenance (MS-11-004).
- **A spec or note must not resolve its meaning by pointing into an ADR body.**
  Cite the ADR for *why*; state the rule where the reader already is
  (MS-11-011). MS-11-007 forbids citing any numbered part of a record (a
  detail, rule, step, option, part, invariant or section number), and
  `test/metadata/test_no_decision_record_part_citations.py` fails one under
  `specs/` or `notes/`.

What stays in the body: the reasoning, the rejected options, and how the code
looked then, written to read as of its time, with removed symbols annotated in
the ADR-0063 style rather than deleted. What does not: project tracking and
drift-prone detail (counts, metrics, `file.py:line`). The editing mechanics are
the Edit Tiers below.

### An aged code reference in an ADR body is not a defect, and there is no scrub

The corpus's existing stale code references are **not** a backlog: each is an
accurate account of the code as it then stood. No issue owns scrubbing them and
no advisory counts them, since a count would re-describe the same sentences as
debt and invite the scrub back. Enforcement is **forward-only**: the
`adr-added-reference-check` hook fails a backticked path or symbol that an ADR
edit *adds* and that resolves nowhere (MS-15-006); a reference already on the
base never fails, so no refactor can trip it. A record that annotates a removed
name opts out with `lint_suppress: [phantom_symbol_ref]` or `[phantom_path_ref]`
(MS-15-007). A merge-blocking check keyed on code changes is rejected; it would
reinstate the refactor obligation.

