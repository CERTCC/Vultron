---
title: "Case Event Intervals: The Time Between Two Events, Computed on Demand"
status: draft
kind: plan
tracks:
  - "#6717"   # idea: when B comes before A, A follows within a bounded time
  - "#6966"   # the interval query over the case event history
  - "#6891"   # the shadow tool's Margin column reads the query
  - "#6967"   # idea: a service-level expectation judges an interval
  - "#6887"   # epic: options, marks and margins in the shadow tool
  - "#6892"   # epic: timing metrics with chance values
description: >
  The plan for timing a case: one query gives the interval between any two
  event kinds of the case event history, read from the event times it already
  records, as done, open at an as-of time, cut off by the close that stopped
  the second event from being recorded, or unknown. The case shadow tool's
  Margin column (#6891) reads its margins and bounds from the query. Judging an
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
(`docs/topics/measuring_cvd/timing_metrics.md`); this plan adds its size. The
query is built (`case_event_interval` in `vultron.measure.history`, CEH-07);
the display (#6891) is not.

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
  finished cases (`timing_metrics.md` § "Intervals to events that have not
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
  Case Owner can report a deployment for a deployer (`timing_metrics.md`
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
  come from one clock (`timing_metrics.md` § "Which clock to use").
- **An interval carries the gap labels of both its ends** (CEH-03-010). Reason:
  a metric that uses an event with a data gap has the same gap.
- **An end the source cannot observe makes the interval unknown**, never a
  number; the caller passes the set of unobservable event kinds, which the case
  reading declares (`CaseReading.unobservable_events`). Reason: a VINCE export
  cannot show some events, and the shadow tool already marks their desiderata
  unknown, not met or broken.
- **The shadow tool's as-of time is the commit stamp of the last entry the
  reading holds**, for a followed node, a recorded file and a past step alike,
  never the wall clock (#6891, `CONTEXT.md` § Margin). Reason: a followed case's
  bound then moves only when an entry arrives.

## Order

- **The query first.** It reads the case event history and the set of
  unobservable event kinds the caller passes.
- **The shadow tool's Margin column (#6891) reads the query.** A desideratum's
  margin is the query's interval, signed by which event came first; a cut-off
  interval adds a form to that column's bounds, naming the close.
- **The embargo-outlive goal (#6899) does not call the query.** Its allowance
  starts at the entry recording the first status that reports the signal, by
  its commit stamp, and ends at the embargo's exit (ADR-0226). That entry
  is not an event of the history: the case-level P, X or A is stamped when the
  case adopts it (CEH-03-012), which can be the exit's own entry. It shares the
  query's clock rule and its open and cut-off forms
  (`notes/embargo-ending-basis.md`).

## Requirement Text the Work Adds

IDs are proposals; each Task takes the next free ID in the named group.

### The query (case-event-history, new group CEH-07 "Intervals")

- The layer MUST compute, on request, the interval between the first event of
  one kind and the first event of another, scoped to a participant for a
  participant's event, from the event times it records, storing no interval.
- An interval MUST be one of done, open at an as-of time the caller passes,
  cut off by a close, or unknown, and a cut-off interval MUST name its close;
  when neither event is recorded the layer MUST return no interval, whatever
  kinds the caller marks unobservable.
- A participant's event MUST be cut off by that participant's report close or
  the case close, whichever is first; a case-level event only by the case close.
  A second event recorded after that close MUST make the interval done, and a
  close recorded before the first event MUST give a cut-off interval of 0.
- The interval MUST run from whichever of the two events came first by log
  index, and MUST state which came first; when one entry records both, the
  interval MUST be 0 and stated as a tie.
- The layer MUST compute intervals over the event history the caller passes,
  filtering no event by time.
- The layer MUST NOT read a clock to compute an interval.
- The caller MUST choose commit stamps or claimed times, commit stamps by
  default; the layer MUST NOT take the times an interval is measured between
  from different clocks, and MUST report an interval on claimed times as unknown
  when its start, its second event or its close states none.
- An interval MUST carry every gap label of the events it is measured between:
  its start, and its second event or the close that cut it off.
- An interval with an end in the caller's set of unobservable event kinds MUST
  be unknown.
- The layer MUST NOT judge an interval against a limit.

### The display (case-shadow)

The Margin column's requirement text is #6891's. This plan adds one item to
it:

- A bound whose interval a close cut off MUST show the close that cut it off,
  a report close or the case close, measured to that close, not to the last
  entry.

`CONTEXT.md` § Margin measures a bound to the last entry the reading holds; the
Margin column's Task (#6891) extends it with the bound a close cut off, measured
to that close.
