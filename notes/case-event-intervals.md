---
title: "Case Event Intervals: The Time Between Two Events, Computed on Demand"
status: draft
kind: plan
tracks:
  - "#6717"   # idea: when B comes before A, A follows within a bounded time
  - "#6966"   # the interval query over the case event history
  - "#6891"   # the shadow tool's Margin column reads the query
  - "#6967"   # idea: a service-level expectation judges an interval
  - "#6721"   # epic: desiderata beyond event order
description: >
  The plan for timing a case: one query gives the interval between any two
  event kinds of the case event history, read from the event times it already
  records, as done, open at an as-of time, or cut off by the close that stopped
  the second event from being recorded. The case shadow tool's Margin column
  (#6891) reads its margins and bounds from the query. Judging an interval good
  or bad (a service-level expectation) is left for later. Holds each ruling with its
  reason, the order of the work and the requirement text each Task adds.
related_specs:
  - specs/case-event-history.yaml
  - specs/case-shadow.yaml
  - specs/case-ledger-processing.yaml
related_notes:
  - notes/case-event-history.md
  - notes/embargo-ending-basis.md
  - notes/case-completion.md
  - notes/defensive-case-facts.md
related_adrs:
  - docs/adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md
  - docs/adr/0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md
  - docs/adr/0227-a-desideratum-a-before-b-holds-unless-b-comes-first.md
relevant_packages:
  - vultron.measure
  - vultron.shadow
---

# Case Event Intervals: The Time Between Two Events, Computed on Demand

The measures keep only the sign of a desideratum's margin
(`docs/topics/measuring_cvd/timing_metrics.md`); this plan adds its size. None
of it is built yet.

## Rulings and Their Reasons

- **No pairs are fixed in advance.** The query takes any two event kinds and
  computes their interval from the event times the case event history already
  records (CEH-03-006, CEH-03-007). Reason: the times are the stored facts; which
  pair to show is a choice of the reader, made when the data is displayed, so
  nothing is lost by not choosing now (#6717).
- **An interval is done, open or cut off by a close.** Done: both events
  happened, `t(B) − t(A)`. Open: only A happened, `as_of − t(A)`. Cut off: a
  close stopped B from being recorded, `t(close) − t(A)`, naming that close.
  Reason: an interval to an event that has not happened is censored, not
  missing, and treating it as missing biases every average toward finished cases
  (`timing_metrics.md` § "Intervals to events that have not happened").
- **The close that cuts off is the event owner's.** A participant's own event
  (a vendor's F or D) is cut off by that participant's report close or the case
  close, whichever is first; a case-wide event (P, X, A, an embargo event) only
  by the case close. Reason: the CASE_MANAGER refuses a closed participant's
  later activity, so its F can never be recorded, while the case still records
  attacks until it closes (#6717).
- **Both directions, from whichever came first.** For `F ≺ A` the query gives
  the warning time when F came first and the recovery time when A came first.
  Reason: both are the same computation, and a later expectation may limit
  either (#6717).
- **No limit, level or colour yet.** Judging an interval acceptable is a
  service-level expectation, deferred to its own Idea (#6967). Reason: the user
  does not yet declare expectation values; shipped values would become the
  numbers cases are judged by (#6717).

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
- **Commit stamps by default, claimed times on request, never one end on each
  clock.** On claimed times an end with none makes the interval unknown.
  Reason: CEH-03-008 forbids combining the two times, and all commit stamps
  come from one clock (`timing_metrics.md` § "Which clock to use").
- **An interval carries the gap labels of both its ends** (CEH-03-010). Reason:
  a metric that uses an event with a data gap has the same gap.
- **An end the source cannot observe makes the interval unknown**, never a
  number. Reason: a VINCE export cannot show some events, and the shadow tool
  already marks their desiderata unknown, not met or broken.
- **The shadow tool's as-of time is the commit stamp of the last entry the
  reading holds**, for a followed node, a recorded file and a past step alike,
  never the wall clock (#6891, `CONTEXT.md` § Margin). Reason: a followed case's
  bound then moves only when an entry arrives.

## Order

- **The query first.** It reads only the case event history.
- **The shadow tool's Margin column (#6891) reads the query.** A desideratum's
  margin is the query's interval, signed by which event came first; a cut-off
  interval adds a form to that column's bounds, naming the close.
- **The embargo-outlive goal (#6899) reuses the query** if it lands second: its
  measure is the interval from the first P, X or A to the embargo's exit on commit
  stamps, with the 24-hour allowance as the first limit on an interval
  (`notes/embargo-ending-basis.md`). If it lands first, the query generalizes
  what it built.

## Requirement Text the Work Adds

IDs are proposals; each Task takes the next free ID in the named group.

### The query (case-event-history, new group CEH-07 "Intervals")

- The layer MUST compute, on request, the interval between the first event of
  one kind and the first event of another, scoped to a participant for a
  participant's event, from the event times it records, storing no interval.
- An interval MUST be one of done, open at an as-of time the caller passes, or
  cut off by a close, and a cut-off interval MUST name its close.
- A participant's event MUST be cut off by that participant's report close or
  the case close, whichever is first; a case-level event only by the case close.
- The interval MUST run from whichever of the two events came first, and MUST
  state which came first.
- The layer MUST NOT read a clock to compute an interval.
- The caller MUST choose commit stamps or claimed times, commit stamps by
  default; the layer MUST NOT take the two ends from different clocks, and MUST
  report an interval on claimed times as unknown when an end states none.
- An interval MUST carry every gap label of its two ends.
- An interval with an end the source cannot observe MUST be unknown.
- The layer MUST NOT judge an interval against a limit.

### The display (case-shadow)

The Margin column's requirement text is #6891's. This plan adds one item to
it:

- A bound whose interval a close cut off MUST show the close that cut it off,
  a report close or the case close, measured to that close, not to the last
  entry.
