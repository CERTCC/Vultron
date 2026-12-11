---
title: "A received embargo time with no offset is read as UTC, while DUR-06-003 and DUR-07-001 ask for RFC 3339 and unambiguous instants"
type: learning
timestamp: "2026-12-07T20:40:00Z"
source: ISSUE-5993
signal: spec-contradiction
---

**Trigger.** You test, or change, how a received `EmbargoEvent`'s
`startTime`/`endTime` is read. Or you write a test for DUR-06-003 ("a
timestamp used in interval composition MUST conform to RFC 3339") or
DUR-07-001 ("unambiguous start and end timestamps").

**Question for `learn`.** Should a receiver refuse an embargo time that is not
an RFC 3339 `date-time`, or keep reading it leniently? Today
`CoreObject._normalise_datetime_to_utc` reads an offset-free time as UTC
(CS-13-001, #3784). Pydantic's lax parse also accepts a date-only value
(`2026-03-01`) and a Unix integer as an `endTime`. DUR-06-003's rationale is
that "a timestamp without an offset is read in each participant's local
zone". Vultron reads it as UTC everywhere, so it is not ambiguous between
Vultron nodes, but it is still not RFC 3339. Another implementation that reads
local time would then disagree on the instant.

**Evidence.** #5993's DUR-06-003 tests (PR #7076,
`test/core/behaviors/case/test_dur_embargo_interval.py`) check only the
composition helper `deadline_from`, which refuses a naive instant. The
received-endpoint case was left untested, because the two rules point
different ways: CS-13-001 and CM-28-006 normalise to UTC, while DUR-06-003 and
DUR-07-001 imply refusal.

**How to apply.** Decide whether a received interval endpoint counts as "used
in interval composition". If it does, the parse edge should refuse an
offset-free, date-only or numeric `startTime`/`endTime`, and CS-13-001's note
should say that inbound normalisation applies only to fields DUR does not
govern. If it does not, DUR-06-003 should name the composition helper's input
only, and DUR-07-001 should say what "unambiguous" requires of a received
time.

**Resolved**: 2026-12-11 — maintainer ruling: refuse at the parse edge an embargo start or end time, or an RSVP deadline, that is not an RFC 3339 date-time with a UTC offset; other received times keep the lenient UTC read. Code and spec edits (CM-28-006, CS-13, DUR-06-003, DUR-07-001) are Bug #7333.
Docs PR: https://github.com/CERTCC/Vultron/pull/7336.
