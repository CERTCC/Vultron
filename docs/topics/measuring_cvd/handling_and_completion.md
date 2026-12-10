---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  The Handling theme: the desiderata about how a vendor handles its report, accepting it before its fix is ready, and learning of the vul before another vendor's fix is ready.
---

# Handling and Completion

{% include-markdown "../../includes/not_normative.md" %}

This page describes the Handling theme of the Coordinated Vulnerability Disclosure (CVD) desiderata.
Its desiderata are about how a vendor handles its report on the way to a fix, rather than about an exposure event.
The page is for people who study the CVD process, and no part of it is normative.
[What Makes a Case Go Well](what_makes_a_case_go_well.md) defines a desideratum and the five themes, and [What a Case Records](what_a_case_records.md) gives the events and their symbols.

---

## What this theme protects

A vendor's fix is the result of the vendor's work on the report.
The theme protects the order of that work: the vendor commits to the report before it releases a fix, and no vendor starts late because another vendor's fix came first.
Neither desideratum names an exposure event, so both order steps of the vendors' own work.

---

## The desiderata

{% include-markdown "./_desiderata_handling.md" %}

---

## Why each one is here

### Acceptance before a fix

$\evAc_i \prec \evF_i$ asks a vendor to accept its report before its fix is ready, rather than defer or close it first.
The process model requires it: a fix can be ready only when the vendor is in the Report Management (RM) Accepted state ([RM, EM and CS interactions](../process_models/model_interactions/rm_em_cs.md)).
The protocol accepts a forward move that skips transitions nobody observed (RSH-09).
So a fix that is ready implies that the report passed through Accepted at or before $\evF_i$, whether or not the history records the acceptance.
A vendor whose history shows a deferral and then a fix did accept its report, though the acceptance was not observed.
The chance model follows the process model: in it, a fix is ready only after the report has passed through Accepted.
A history in which the vendor never accepts its report and never makes a fix ready meets the desideratum, because $\evF_i$ does not come first ([How a history meets a desideratum](what_makes_a_case_go_well.md#how-a-history-meets-a-desideratum)).
So $\evAc_i \prec \evF_i$ always holds: its baseline is 1, and its weight is 0.
The measures do not yet read the implied acceptance.
A recorded case whose vendor makes its fix ready after a deferral, with no recorded acceptance, still shows $\evAc_i \prec \evF_i$ as broken, but at weight 0 this costs the score nothing.

### Every vendor aware before any fix is ready is contested

$\evV_i \prec \evF_j$ asks every vendor whose report reaches Valid to learn of the vul before any vendor's fix is ready.
It relates two vendors, so a history of one vendor cannot express it, and its chance baseline comes from a two-vendor model.
Its intent is to keep a later vendor's time to fix from starting late.

The desideratum is contested.
The planning interview for issue [#6450](https://github.com/CERTCC/Vultron/issues/6450) found three objections:

- It is a proxy for an interest the per-vendor desiderata already measure.
  For the vendor that learns later, its own $\evF_i \prec \evP$ and $\evD_i \prec \evP$ measure what matters to it.
  A fix that is ready but not released costs that vendor nothing in itself.
- It is backwards in supply-chain cases.
  A downstream vendor often cannot fix until the upstream fix exists, and often learns of the vul because of the upstream fix.
- Its chance baseline is near 1 ([Every baseline](judging_against_chance.md#every-baseline)), so it holds almost always by chance, and its weight tells little.

The desideratum remains in the catalog because the research may still use it.
It is outside every vendor's scope, so no score uses it ([ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md)), and case advice leaves it out ([ADR-0235](../../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md)).
Issue [#6501](https://github.com/CERTCC/Vultron/issues/6501) proposes an optional dependency graph between participants, which could replace it.

---

## Path preferences

This theme has no path preference.

---

## Timing

[Margins and Intervals](margins_and_intervals.md) defines a margin and the other shapes of a timing measure, and says which timing measures are built.
The timing measures of this theme are of two families: how a case closes, and how well the protocol itself ran in the case.

### Closure and case administration

| Measure | Definition |
|---|---|
| Case duration | Case creation to the case being fully closed |
| Time open after disclosure | Public awareness ($\evP$) to the case being fully closed |
| Embargo Invites timed out at close | Every embargo Invite still awaiting a reply that the owner's close sets to `TIMED_OUT` (CM-23-014), including Invites already past their RSVP deadline |
| Ownership transfer latency | An offer to transfer case ownership to its acceptance, rejection, withdrawal, or expiry |

A case is fully closed when the Case Owner leaves the case and the CASE_MANAGER closes its own report (CM-23-002).
The Embargo theme's Invite ratio leaves out only the Invites that the close timed out before their deadline ([Invites answered before their deadline](embargo_desiderata.md#invites-answered-before-their-deadline)).
An ownership-transfer expiry has no ledger entry, so its time comes from the end time on the offer ([What a Case Records](what_a_case_records.md#an-ownership-transfer-expiry-is-not-ledgered)).

### Process health

These measures describe the protocol's own operation in a case, not the CVD outcome.
They help separate a slow case from a case whose messages went missing.

| Measure | Definition |
|---|---|
| Gap rate | RM status updates from participants that skip a step, which the CASE_MANAGER accepts and notes on the case (RSH-06-004) |
| Regression count | RM status updates from participants that go backward, which the CASE_MANAGER refuses and notes (RSH-06-002) |
| Refusal count | Assertions the CASE_MANAGER refused rather than admitted |
| Replay count | Requests from participants to send missed ledger entries again, because their replica fell behind |
| Clock skew | Commit stamp minus claimed time, per participant |

A gap is a forward step that skips a step the CASE_MANAGER never saw.
Either a message was lost, or the participant took the step locally and reported only its latest state.
Thus a rising gap rate is a reason to look for lost messages, but it does not prove that messages were lost.
The ledger does not hold refusals or replays, so their counts come from the CASE_MANAGER's own logs or its outbox ([What a Case Records](what_a_case_records.md#refusals-and-replays-are-not-on-the-ledger)).
A large clock skew alone does not mean that the claimed times of a participant are wrong ([Which clock to use](margins_and_intervals.md#which-clock-to-use)).

---

## In a two-party case

A two-party case has one reporter and one vendor.

| Measure | In a two-party case |
|---|---|
| $\evAc_i \prec \evF_i$, closure, process health | No change |
| $\evV_i \prec \evF_j$ | Becomes $\evV \prec \evF$, which the vendor fix path already enforces |

---

## Planned

- [#6969](https://github.com/CERTCC/Vultron/issues/6969): the measures tell a close that came too early from one that came after the closer's work was done.

---

## Summary

| Kind of measure | In this theme |
|---|---|
| Ordering desiderata | Report acceptance before the vendor's fix, and every vendor aware before any fix is ready (contested) |
| Path preferences | None |
| Timing | Case duration, time open after disclosure, Invites timed out at close, transfer latency, and the process-health counts |
| Planned | A close that came too early |

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, and the catalog.
- [Awareness Before Exposure](awareness_before_exposure.md) — the theme for a vendor's acceptance of its report before an exposure.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page, and the score parts they belong to.
- [Margins and Intervals](margins_and_intervals.md) — the clocks, the shapes of a timing measure, and which timing measures are built.
