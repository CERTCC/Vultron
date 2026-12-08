---
source: NOTES-case-event-intervals--whole-note
timestamp: '2026-12-08T19:04:00.232777+00:00'
title: Case Event Intervals (whole note)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — the plan reports its own work built; #6717, #6887, #6966, #6891 and #6899 closed; every ruling is now spec text. #6967 and #6892 are separate Ideas the plan deferred.
**Superseded by:** CEH-07-001 to CEH-07-018 (specs/case-event-history.yaml); SHD-07-001 to SHD-07-010 (specs/case-shadow.yaml); vultron/measure/history/intervals.py; vultron/measure/standing/margins.py; docs/topics/measuring_cvd/margins_and_intervals.md

---

---
title: "Case Event Intervals: The Time Between Two Events, Computed on Demand"
status: draft
kind: plan
tracks:
  - "#6717"   # idea: when B comes before A, A follows within a bounded time
  - "#6967"   # idea: a service-level expectation judges an interval
  - "#6887"   # epic: options, marks and margins in the shadow tool
  - "#6892"   # epic: timing metrics with chance values
description: >
  The plan for timing a case: one query gives the interval between any two
  event kinds of the case event history, read from the event times it already
  records, as done, open at an as-of time, cut off by the close that stopped
  the second event from being recorded, or unknown. The case shadow tool's
  Margin column reads its margins and bounds from the query (SHD-07). Judging an
  interval good or bad (a service-level expectation) is left for later. Holds
  each ruling with its reason, the order of the work and the requirement text
  each Task adds.
related_specs:
  - specs/case-event-history.yaml
  - specs/case-shadow.yaml
  - specs/case-ledger-processing.yaml
  - specs/case-management.yaml
related_notes:
  - notes/case-event-history.md
  - notes/embargo-ending-basis.md
  - notes/case-completion.md
  - notes/defensive-case-facts.md
related_adrs:
  - docs/adr/0176-an-act-reads-the-clock-once-at-its-edge.md
  - docs/adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md
  - docs/adr/0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md
  - docs/adr/0227-a-desideratum-a-before-b-holds-unless-b-comes-first.md
relevant_packages:
  - vultron.measure
  - vultron.shadow
---

# Case Event Intervals: The Time Between Two Events, Computed on Demand

The measures keep only the sign of a desideratum's margin
(`docs/topics/measuring_cvd/margins_and_intervals.md`); this plan adds its size. The
query is built (`case_event_interval` in `vultron.measure.history`, CEH-07),
and so is the display (`desiderata_margins` in `vultron.measure.standing`,
SHD-07).

## Rulings and Their Reasons

- **No pairs are fixed in advance.** The query takes any two event kinds and
  computes their interval from the event times the case event history already
  records (CEH-03-006, CEH-03-007). Reason: the times are the stored facts; which
  pair to show is a choice of the reader, made when the data is displayed, so
  nothing is lost by not choosing now (#6966).
- **An interval is done, open, cut off by a close, or unknown; with neither
  event there is none.** Done: both events are recorded, `t(B) − t(A)`. Open:
  only A is, `as_of − t(A)`. Cut off: only A is, and a close stopped B from being
  recorded, `t(close) − t(A)`, naming that close. Unknown: an end has no time to
  read (see "Means"). Reason: an interval to an event that has not happened is
  censored, not missing, and treating it as missing biases every average toward
  finished cases (`margins_and_intervals.md` § "Intervals to events that have not
  happened").
- **The close that cuts off is the event owner's.** A participant's own event
  (a participant's F or D, its report events) is cut off by that participant's
  report close or the case close, whichever is first; a case-level event (P, X,
  A, `EMBARGO_START`, `EMBARGO_EXIT`) only by the case close. Reason: the
  CASE_MANAGER refuses every later activity of a closed sender, so a closed
  participant can no longer report its own F or D, while the case still records
  attacks until it closes (CM-23-018).
- **Both directions, from whichever came first.** For `F ≺ A` the query gives
  the warning time when F came first and the recovery time when A came first.
  Reason: both are the same computation, and a later expectation may limit
  either (#6967).
- **The query judges no interval.** Judging an interval acceptable is a
  service-level expectation, deferred to its own Idea (#6967). Reason: the user
  does not yet declare expectation values; shipped values would become the
  numbers cases are judged by (#6717). The 24-hour allowance of ADR-0226 is a
  limit, but it belongs to the outlive goal's path preference (#6899), not to
  this query.

## Means Decided Without a Ruling

- **Margin is the glossary's word for a desideratum's interval** (`CONTEXT.md`);
  avoid "delta-t" and "gap" in code and docs.
- **The caller passes the as-of time; the query never reads a clock.** Reason: a
  recorded case gives the same intervals on every run, as act times never come
  from a clock read elsewhere (ADR-0176).
- **Each event kind counts from its first occurrence**, scoped to the
  participant for a participant's event. When the ordering reading of ADR-0227
  lands, a group on the left counts from its first member, the same way.
  Reason: the desiderata order first occurrences.
- **Which came first is read by log index, not by time; one entry recording
  both is a tie**, an interval of 0 that names neither end first. Reason: events
  of separate entries are ordered by log index however close their times, and a
  tie is one entry (ADR-0227).
- **An event recorded after the close that cut it off makes the interval
  done.** Another sender can still report for a closed participant, as the
  Case Owner can report a deployment for a deployer (`margins_and_intervals.md`
  § "Which clock to use"). Reason: cut off means B is not recorded, so a
  recorded B ends it.
- **The query reads the history the caller passes**, ending at the entry the
  reading holds, so a past narrative step passes that step's prefix; the as-of
  time is on the chosen clock and is no earlier than that entry. Reason: the
  query never filters by time, so a reading and its intervals cannot disagree
  about which events exist.
- **Commit stamps by default, claimed times on request, never one end on each
  clock.** On claimed times an end with none makes the interval unknown.
  Reason: CEH-03-008 forbids combining the two times, and all commit stamps
  come from one clock (`margins_and_intervals.md` § "Which clock to use").
- **An interval carries the gap labels of both its ends** (CEH-03-010). Reason:
  a metric that uses an event with a data gap has the same gap.
- **An end the source cannot observe makes the interval unknown**, never a
  number; the caller passes the set of unobservable event kinds, which the case
  reading declares (`CaseReading.unobservable_events`). Reason: a VINCE export
  cannot show some events, and the shadow tool already marks their desiderata
  unknown, not met or broken.
- **A margin reads only recorded events**, never where the scoring places an
  event the ledger does not record, such as P at an X that arrives without it;
  so a margin can read P as not seen beside a status scored as if P had
  happened. Reason: the interval query reads the events it is passed and
  infers none (CEH-07-005).
- **A missing implied entry is flagged as a ledger error** (SHD-07-010): a
  margin over public awareness that the scoring places at an exploit going
  public, where the ledger records none there, says the entry is missing.
  Reason: a ledger the protocol writes records P with X (CSB-13-001), so the
  status and the margin should never disagree silently. Only P is checked: no
  rule puts an embargo exit or a forced vendor awareness in the entry where
  the scoring places it.
- **The shadow tool's as-of time is the commit stamp of the last entry the
  reading holds**, for a followed node, a recorded file and a past step alike,
  never the wall clock (#6891, `CONTEXT.md` § Margin). Reason: a followed case's
  bound then moves only when an entry arrives.

## Order

- **The query is built** (`case_event_interval`, CEH-07). It reads the case
  event history and the set of unobservable event kinds the caller passes.
- **The shadow tool's Margin column reads the query** (SHD-07). A desideratum's
  margin is the query's interval, signed by which event came first; a cut-off
  interval adds a form to that column's bounds, naming the close. An exit by
  cause, such as `ExOwn`, is the first embargo exit whose cause the scoring
  reads as that cause (`exit_end`), so a later timing metric over exits by
  cause reads the same events.
- **The embargo-outlive goal (#6899) does not call the query.** Its allowance
  starts at the entry recording the first status that reports the signal, by
  its commit stamp, and ends at the embargo's exit (ADR-0226). That entry
  is not an event of the history: the case-level P, X or A is stamped when the
  case adopts it (CEH-03-012), which can be the exit's own entry. It shares the
  query's clock rule and its open and cut-off forms
  (`notes/embargo-ending-basis.md`).

## Requirement Text the Work Adds

IDs are proposals; each Task takes the next free ID in the named group.

### The query (case-event-history, CEH-07 "Intervals")

Landed as group CEH-07 in `specs/case-event-history.yaml`; the spec is the
requirement text.

### The display (case-shadow, SHD-07 "Desiderata Margins")

Landed as group SHD-07 in `specs/case-shadow.yaml`, with the cut-off bound as
SHD-07-003; the spec is the requirement text. `CONTEXT.md` § Margin names the
bound a close cut off.
