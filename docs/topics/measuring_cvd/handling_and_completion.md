---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  The Handling theme: the desiderata about how a vendor handles its report, accepting it before its fix is ready, learning of the vul before another vendor's fix is ready, and closing it only once its work is done.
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
It also protects the end of that work: a participant closes its report only once nothing it could still want done is left.
None of these desiderata puts a protection before an exposure event, so each orders steps of the participants' own work.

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

### A close after the work is done

A vendor should close its report only after the work that the close would cut short ([ADR-0229](../../adr/0229-a-close-is-judged-against-the-closers-completion-events.md)).
These are the vendor's completion events: its fix ready, its own deployment when it is also a deployer, public awareness, and the end of the embargo.
A close breaks the goal when a completion event comes after the close.
The time of the close does not matter: a case can stay open long after public awareness, as one in which the public learned of the vul before the vendor did ([Zero Day Vulnerability Type 2](../other_uses/zero_day.md)) does, and a close then is not too late.

The goal is two desiderata, because the completion events are of two kinds.

- $\evF_i \prec \evC_i$ orders the vendor's own events before its close.
  A vendor that also deploys has $\evF_i, \evD_i \prec \evC_i$ in its place.
  Each of these events needs the vendor to know of the vul, so the desideratum applies to every case.
- $\evP, \evEx \prec \evC_i$ orders public awareness and the end of the embargo before the close.
  It applies only to the cases in which the vendor learned of the vul before the public did.

The second desideratum has that scope because neither of its events needs the vendor, but the close does.
A vendor that does not know of the vul cannot close.
So in every case where the public learns of the vul before the vendor does, the close comes after public awareness by necessity, and the vendor did nothing to earn it.
Without the scope, chance would credit that free win to every unaware vendor: telling the vendor of the vul would lower the goal, although telling the vendor comes before everything else the vendor can do.
With the scope, a case where the public learned of the vul before the vendor did reads "no longer applies" for this desideratum, neither met nor broken, and the notice changes neither desideratum's chance value.
A vendor awareness that ties with public awareness counts as after it, because the history places an unrecorded vendor awareness at the public awareness that forces it.
A vendor's fix implies its awareness, so an awareness that the history does not record is read at the fix's entry, or earlier at the public awareness that forces it.

Only the completion events that the history contains, or that an event it contains implies, count.
A vendor that closes an invalid report has no fix, and no fix comes later, so the close breaks nothing.
The published fix is a completion event of the vendor's close as a path preference ([Each report closure](#each-report-closure-against-the-closers-completion-events)), but not of $\evF_i \prec \evC_i$.
Most chance walks never publish a fix, so a goal that counted the published fix only where it occurs would give a case with no published fix a larger weight for that absence.
A report that is never closed breaks nothing either.
A service-level expectation can judge a case that is left open ([#6717](https://github.com/CERTCC/Vultron/issues/6717)).

A public exploit and observed attacks are not completion events.
A close before an exploit or attacks is a good close, because an attack after the close is not a fault of the closer.

The action rules that close the case claim that they break this goal nowhere they match, rather than claiming that they serve it, because a close after the work is done earns nothing in itself.
[Expectations and Good Practices](expectations_and_good_practices.md) explains how case advice checks that claim.

A vendor's own deployment counts only when the vendor is also a deployer.
The history records a vendor's deployment only while the vendor also holds the Deployer role, or no role at all.
In the chance walk, every history reaches deployment, so a vendor that deploys nothing would break a goal that held deployment with every close.

The chance model's $\evD$ is a local deployment: one deployer installs the fix, not every deployer.
If $\evD$ meant global deployment, no attack could follow it, so $\evD \prec \evA$ would hold by logic and would measure no skill.
Thus the walk allows attacks after $\evD$.

---

## Path preferences

### Each report closure against the closer's completion events

Each participant's close is judged against its own completion events, read from its roles at the close.
A participant that holds several roles takes the union of their sets, so a vendor that is also a deployer adds its own deployment.

| Closer | Completion events |
|---|---|
| Vendor | its fix ready, the published fix, public awareness, the embargo exit |
| Deployer | its own deployment, the embargo exit |
| Reporter | every vendor aware, public awareness, the embargo exit |
| Coordinator | every completion event in the case, each publication included |
| Any participant | the first published mitigation and detection, when it published them, the embargo exit |

A published fix is the case's first public fix for a vul that is public.
The history records one for the case, and its patch reference does not say which Vendor's fix it is, so it counts for every Vendor.
A mitigation or a detection can come from any participant, so it counts for the participant that published it.
The history records only the first published mitigation and the first published detection in the case, so those are the ones a close is judged against.
The publisher is the actor that the reference states in its `attributedTo` field, not the participant that offered the reference.
For example, a Vendor publishes a workaround on its website and a Reporter offers a reference to it: the Vendor's close waits for the publication, and the Reporter's does not.
A public reference tagged `mitigation` or `signature` must state its publisher (CM-05-031), so the measures never guess one.
A publisher that is not a participant is no closer's own, so only a Coordinator waits for that publication.
Like every completion event, a publication counts only when the history contains it, so a mitigation that was never needed breaks nothing.

The embargo exit is the end of the embargo in force at the close.
A participant that closes while an embargo is active breaks the goal when the embargo ends, even when it announced its close as RMB-14-003 asks.
The announcement keeps the close conforming, but the participant is out of the loop if the terms change.
An embargo ends at its recorded exit, or at the first public awareness, public exploit or observed attacks while it is in force, as the scoring places it.

The record of each close names the completion events that came after it, and whose each one was.
An event in the same ledger entry as the close ties with it and does not break it.
A fix that is ready implies that its Vendor was aware, whether or not the history records the awareness.
So a Vendor's fix after a Reporter's close breaks that close as the Vendor's awareness, unless the history records the awareness before the close.

The Case Owner's close is not judged.
Nothing is recorded after the case is fully closed (CM-23-013), so no completion event can follow the Case Owner's close.
That order is a [conformance ordering](what_makes_a_case_go_well.md#conformance-orderings).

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
| $\evF_i \prec \evC_i$, $\evP, \evEx \prec \evC_i$ and each closure | No change: the reporter waits for the one vendor's awareness |
| $\evV_i \prec \evF_j$ | Becomes $\evV \prec \evF$, which the vendor fix path already enforces |

---

## Planned

- [#6919](https://github.com/CERTCC/Vultron/issues/6919): the close rules claim that a close breaks no goal.
- [#7326](https://github.com/CERTCC/Vultron/issues/7326): $\evF_i \prec \evC_i$ takes the published fix, once [Epic #7293](https://github.com/CERTCC/Vultron/issues/7293) sets how the measures read an event that never happens.

---

## Summary

| Kind of measure | In this theme |
|---|---|
| Ordering desiderata | Report acceptance before the vendor's fix, every vendor aware before any fix is ready (contested), and the vendor's close after its completion events |
| Path preferences | Each report closure against the closer's completion events |
| Timing | Case duration, time open after disclosure, Invites timed out at close, transfer latency, and the process-health counts |
| Planned | The close rules' claim |

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, and the catalog.
- [Awareness Before Exposure](awareness_before_exposure.md) — the theme for a vendor's acceptance of its report before an exposure.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page, and the score parts they belong to.
- [Margins and Intervals](margins_and_intervals.md) — the clocks, the shapes of a timing measure, and which timing measures are built.
