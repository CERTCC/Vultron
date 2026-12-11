---
title: "DUR-01-001's `P[n]DT[n]H[n]M[n]S` does not say which units may carry a decimal fraction"
type: learning
timestamp: "2026-12-09T00:23:04Z"
source: ISSUE-7048
signal: spec-ambiguity
---

**Trigger.** You change `parse_duration` in
`vultron/core/models/_helpers/duration.py`, or you write a test or a spec item
for a duration with a fraction, such as `PT1.5S`, `P1.5D` or `PT1,5S`.

**Question for `learn`.** Does `[n]` in DUR-01-001 admit a decimal fraction,
and on which units? ISO 8601 allows a fraction on the lowest-order component
of any unit, with a point or a comma. The grammar #7048 built accepts a
fraction on seconds only, written with a point. `P1.5D`, `PT1.5H`, `PT1.5M`
and `PT1,5S` are refused (DUR-04-002). The other reading would accept a
fraction on any last unit. A related reading: a fraction finer than a
microsecond is rounded to the nearest one, so `PT0.0000004S` reads as zero.

**Evidence.** The seconds-only reading matches the `_GRAMMAR` pattern in
`test/wire/as2/vocab/test_dur_duration_grammar.py`, which #5993 wrote from
the spec. It is also the only form a writer here produces: Pydantic and
`isodate.duration_isoformat` write whole days, hours and minutes, and
fractional seconds. No spec item says it, so a peer that writes `P1.5D` has
its message refused, with no rule it could have read in advance.

**How to apply.** If seconds-only is the rule, add it to DUR-01-001 or DUR-02
in a statement, so a peer implementer can read it. If any unit may carry a
fraction, change `_GRAMMAR` and
`test_a_fraction_on_a_unit_other_than_seconds_is_refused` together.

**Resolved**: 2026-12-11 — maintainer ruling: the protocol does not narrow ISO 8601; a duration is any ISO 8601 duration with a fixed length, read by the standard parser with no hand-written grammar (fractions on any unit allowed; years and months refused). Code and DUR spec edits are Task #7334.
Docs PR: https://github.com/CERTCC/Vultron/pull/7336.
