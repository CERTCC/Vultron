---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  How long one case event came before another: margins as signed intervals, which clock to read, the five shapes of a timing measure, intervals to events that have not happened, and where each theme's timing measures are.
---

# Margins and Intervals

{% include-markdown "../../includes/not_normative.md" %}

This page describes how to measure the time between the events of a Coordinated Vulnerability Disclosure (CVD) case, not only their order.
It is for people who study the CVD process, and no part of it is normative.
[What a Case Records](what_a_case_records.md) gives the events, their symbols, and the two clocks, and [What Makes a Case Go Well](what_makes_a_case_go_well.md) defines a desideratum.
Each theme page gives the timing measures of its own theme, and this page gives what those measures share.

---

## What is built

The interval query is built.
It computes the time between any two kinds of event in a case's event history ([Computing an interval](#computing-an-interval)).
The case shadow tool reads that query to show the margin of each desideratum of a vendor's scope, on commit stamps ([Run the Case Shadow](../../howto/run_the_case_shadow.md)).
Two path preferences of the Embargo theme also read times: the embargo duration against the time until the last fix, and how long an embargo outlived a threat signal ([Embargo](embargo_desiderata.md#path-preferences)).

No other timing measure is built.
No code computes the timing families of the theme pages, such as the time to fix or the embargo's time left at exit.
A benchmark profile judges an interval against a limit that the profile's source sets ([Service-level expectations](#service-level-expectations)).
No code gives a margin a chance value ([Planned](#planned)).

---

## A margin is a signed interval

An ordering desideratum says whether one event came before another, and not by how long.
Consider two cases in which fix readiness comes before public awareness ($\evF \prec \evP$).
In one case, defenders had a month of warning, and in the other case, one minute.
The desideratum gives the two cases the same result.

Let $\sigma_1 \prec \sigma_2$ be a desideratum, and let $t(\sigma)$ be the time at which an event $\sigma$ occurred.
The **margin** of the desideratum is

$$m(\sigma_1 \prec \sigma_2) = t(\sigma_2) - t(\sigma_1)$$

A positive margin means that the desideratum held, and its size says by how much.
A negative margin means that the desideratum failed, and its size says how badly.
The desideratum keeps only the sign of the margin.
Thus every desideratum has a margin, and the margin adds detail to the desideratum without replacing it.

When the first side is a group, such as $(\evF \lor \evM) \prec \evP$, the margin counts from the member that came first.
When the source cannot observe a member of the group, the margin is unknown, because that member might have come before the others.

Some desiderata order several events before one event.
For example, the completion goal's $\evP, \evEx \prec \evC_i$ orders public awareness and the end of the embargo before the Vendor's close ([Handling and Completion](handling_and_completion.md)).
The margin of such a desideratum is the margin of the ordering that binds it, which is the smallest margin, the one closest to failing.
If one ordering's margin is unknown, the margin of the desideratum is unknown.
The completion goal counts only the completion events that the history contains.
Thus an ordering whose first event has not come yet gives no bound.
The column shows that the event was not seen only when no ordering has a measured margin.
Its public part applies only where the Vendor learned of the vul before the public.
Where the public learned of the vul before the Vendor did, that part no longer applies, so the column shows no margin for it.

A margin says how long, not whether that was long enough.

---

## Which clock to use

Each case ledger entry carries two times: the commit stamp of the CASE_MANAGER, and the claimed time of the sender ([Two clocks](what_a_case_records.md#two-clocks)).
An interval uses the commit stamps by default, because all commit stamps in a case come from one clock.
A commit stamp shows when the CASE_MANAGER learned of an event, and the CASE_MANAGER can learn of an event late.

Some intervals start and end at entries that the same participant sent, for example the time to fix of vendor $i$.
For these intervals, both claimed times come from the clock of that participant, and the claimed time should be the time that the event occurred (CLP-15-004).
A fixed offset in the clock of that participant cancels out of the interval.
Thus the claimed times are often the better data for an interval inside one participant.

An event of a participant is not always in an entry that the participant sent.
For example, the CASE_MANAGER or the Case Owner can report a deployment for a deployer, and the CASE_MANAGER records the join of an Invitee.
An interval with ends from two senders mixes two clocks.

A large clock skew, the commit stamp minus the claimed time, is not by itself a sign that a participant's clock is wrong.
It can mean only that the participant reported its events late, and then its claimed times are the better data.
Some signs do show a clock that is wrong:

- A negative skew: a claimed time after the commit of its entry.
- Claimed times that decrease across activities that depend on each other (CLP-15-003).
- A skew that changes much from one entry of the participant to the next.

An interval on claimed times and the same interval on commit stamps can differ.
A large difference is itself worth reporting.
It shows that the two ends of the interval reached the ledger with different delays, or that the clock of the participant drifted.
The delay can be on the side of the participant, or on the side of the CASE_MANAGER, for example when the CASE_MANAGER was down.

A few measures use a third time: the time on an object inside an activity, such as the time on a report.
The CASE_MANAGER carries this time as the sender put it (CLP-15-007), so it comes from the clock of the author of the object.

The theme pages do not choose a clock for each measure.
An implementer can use commit stamps, claimed times, or both, and names the clock it used.

---

## Five shapes of a timing measure

Every timing measure on the theme pages has one of five shapes.

| Shape | Definition | Example |
|---|---|---|
| Interval | Time from one event to another | Time from awareness of vendor $i$ ($\evV_i$) to its fix readiness ($\evF_i$) |
| Margin | A signed interval for an ordering desideratum | $m(\evF \prec \evP)$ |
| Dwell time | Total time the case spends in a state | Time with an embargo revision open |
| Spread | Time between the first and the last participant to reach the same event | Fix readiness of the first vendor to fix readiness of the last vendor |
| Count or rate | How often something happens in one case | Embargo Invites that end in a pocket veto |

Some measures are about the case, and some are about one participant.
An event of the case, such as public awareness or the end of the embargo, occurs at most once in the case.
An event of a participant, such as fix readiness or report acceptance, can occur once for each participant.

---

## Where each theme's timing measures are

Each family of timing measures is on the page of the theme that it measures.
Every desideratum has a margin ([A margin is a signed interval](#a-margin-is-a-signed-interval)), and a theme page lists the margins that matter most to its theme.

| Family | Theme page |
|---|---|
| Fix and deployment: time to fix, time to deploy, notification spread, fix spread, last-fix gap; the margins of $\evF \prec \evP$ and $\evD \prec \evP$ | [Defense Ready Before Exposure](defense_before_exposure.md#timing) |
| Intake and triage: time to validate, accept, join and judge; report to case | [Awareness Before Exposure](awareness_before_exposure.md#timing) |
| Exposure: public, exploit and unfixed exposure; the margins of $\evP \prec \evX$ and $\evX \prec \evA$ | [Warning Before Harm](warning_before_harm.md#timing) |
| Embargo: time to embargo, decision latency, revisions, planned and actual length, time left at exit, exit cause, response latency, pocket-veto rate, lapse count | [Embargo](embargo_desiderata.md#timing) |
| Closure and case administration; process health | [Handling and Completion](handling_and_completion.md#timing) |

---

## Intervals to events that have not happened

Many cases never see a public exploit ($\evX$) or observed attacks ($\evA$), and an open case has not yet closed.
An interval that ends at an event that has not occurred is **censored**.
A censored interval is not missing: the interval is at least as long as the time from its first event to now, or to the close of the case.
A measure that treats censored intervals as missing biases every average toward the cases that finished.

The close of a case censors its intervals for good.
After the case closes, the ledger cannot record $\evX$ or $\evA$, even if a public exploit or attacks occur later.
A margin whose second event never occurred is censored in the same way.
For example, a closed case with $\evF$ and no $\evX$ on its ledger achieved $\evF \prec \evX$, by at least the time from $\evF$ to the close of the case.
This result is only as good as the reports: a public exploit that no participant reported is not on the ledger.

This page does not choose a method for censored data across many cases.
Survival-analysis methods, such as a Kaplan–Meier estimate of time to fix, are one idea, as are medians rather than means.

---

## Computing an interval

The `case_event_interval` query in `vultron.measure.history` computes the interval between any two event kinds of the case event history (CEH-07).
Each end of the interval is the first event of its kind.
For an event that belongs to a participant, the end is the first such event of one participant that the caller names.
The caller passes the event history, the as-of time, and the clock.
The clock is the commit stamp by default, or the claimed time on request, and the two ends always use the same clock.
The query reads no clock, stores no interval, and does not compare an interval with a limit.

The interval starts at the event that came first by log index, and the result states which event came first.
When one ledger entry records both events, the interval is a tie with a length of zero.
The interval has one of four forms:

| Form | When | Length |
|---|---|---|
| Done | The ledger records both events | The time of the later event minus the time of the first event |
| Open | The ledger records one event, and no close stopped the other event | The as-of time minus the time of the first event |
| Cut off | The ledger records one event, and a close stopped the other event | The time of the close minus the time of the first event, and the result names the close |
| Unknown | On the claimed-time clock, the first event, the later event or the close has no claimed time, or the source cannot observe the kind of an end | No length |

When the ledger records neither event, the query returns no interval.
On the claimed-time clock, an interval is negative when the later event or the as-of time comes before the claimed time of the first event.
The caller passes an as-of time with a time zone, and on the commit-stamp clock the as-of time is no earlier than the last entry of the history.

A close stops an event of a participant when the close is the report close of that participant or the case close, whichever came first.
A close stops an event of the case, such as $\evX$ or $\evA$, only when the close is the case close.
When the close came before the first event, the cut-off interval has a length of zero.
Another sender can report an event for a participant after that participant closed its report, and the interval is then done.

---

## Gaps in the data

The ledger stamps some events late, stamps some events with the time the case was created, and does not record some events at all.
[Data gaps](what_a_case_records.md#data-gaps) lists these gaps.
A timing measure that uses an event with a data gap has the same gap.
An interval carries every data gap of its first event and of its later event or close.

---

## Service-level expectations

A Service Level Expectation (SLE) is a limit on an interval, such as a limit on the time from $\evV$ to $\evF$.
[Open Questions](open_questions.md#what-timing-should-a-case-meet) and [Policy Formalization](../other_uses/policy_formalization.md) describe SLEs as timers that start and stop on transitions.

When an interval has a definition first, a program can state an SLE as a number against that interval.
The program can also report the distribution of an interval across its cases, rather than only how often it met a limit.
An SLE uses the same clock as its interval, so the program must say whether the SLE is on commit stamps or claimed times.

A benchmark profile holds limits like these as data, one entry per rule of its source ([ADR-0239](../../adr/0239-a-benchmark-profile-judges-a-case-by-its-recorded-events-entry-by-entry-and-the-eu-cra-profile-is-its-first-instance.md)).
A limit entry judges the signed interval from its start event to its end event against a lower bound, an upper bound or both, on the clock that the entry names.
An upper bound beside a lower bound can cap how long publication may trail a fix, which the desiderata alone cannot say.

The verdict is met, missed, open, does not apply (a close stopped the start event from being recorded), or unknown.
A limit whose source sets no number, such as "without delay", gives no verdict.
It still reports the interval the case measured, as evidence a reader can weigh against the source's words.
A source can also ask whether an act happens at all, with no number for how soon.
A presence-by-close entry checks that, once one event is in the case, another is in it by the case's close, in either order.
A case that closes without the second event misses it.
The interval query itself still compares no interval with a limit.

A profile states only the limits that its source sets, and a CVD program that sets its own numbers writes its own profile.
The [EU CRA Profile](../../reference/cra_crosswalk/profile.md), for the EU Cyber Resilience Act, is the one profile so far.
Its numbered deadlines end at reports to authorities, which no case records, so those entries give no verdict and name the missing event.

---

## A starting set for a CVD program

The theme pages list many timing measures.
A CVD program that wants a short set can start with the measures below.

| Measure | Why it is in the starting set | Theme page |
|---|---|---|
| Time to fix | The vendor's response, and the interval that SLEs most often limit | [Defense](defense_before_exposure.md#timing) |
| $m(\evF \prec \evP)$ | The warning that defenders get before the vul is public | [Defense](defense_before_exposure.md#timing) |
| Time to deploy | How fast a fix reaches the deployers, where the risk is | [Defense](defense_before_exposure.md#timing) |
| Notification spread | How fast a Multi-Party CVD (MPCVD) case reaches every vendor | [Defense](defense_before_exposure.md#timing) |
| Planned and actual embargo length | Whether embargoes last as long as they were planned to last | [Embargo](embargo_desiderata.md#timing) |
| Time left at exit and exit cause | Why an embargo ended, and what an early end cost | [Embargo](embargo_desiderata.md#timing) |
| Case duration | The total effort and time that a case takes | [Handling and Completion](handling_and_completion.md#timing) |

The other measures are mainly for research or for tuning the protocol.
These measures include the process-health counts, the pocket-veto rate, the lapse count, the exposure dwell times, and report to case.

---

## In a two-party case

A two-party case has one reporter and one vendor.
A two-party case is a special case of the same model, not a different model.
A margin, an interval, the clocks, and censoring do not change.
A spread is always zero, because the case has one vendor.
Each theme page says how its own measures change.

---

## Planned

- [#6967](https://github.com/CERTCC/Vultron/issues/6967): the case shadow tool marks an interval that is outside its limit.
- [#6892](https://github.com/CERTCC/Vultron/issues/6892): margins and intervals get chance values, so case advice can weigh how long an option makes a case take.

---

## Further reading

- [What a Case Records](what_a_case_records.md) — the events, the two clocks, and the data gaps.
- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the desiderata whose margins this page defines.
- [Judging a Case Against Chance](judging_against_chance.md) — how the order of the events, not their timing, is compared with chance.
- [Open Questions](open_questions.md) — the difference between order and time, and the first proposal for SLEs.
- [The CASE_MANAGER and the Case Ledger](../case_lifecycle/case_manager_and_ledger.md) — the ledger that supplies every timestamp.
