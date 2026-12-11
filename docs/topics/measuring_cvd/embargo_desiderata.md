---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  The Embargo theme: the desiderata that put an embargo's start, and its end on its own terms, before public awareness, a public exploit, or attacks, and every fix before that end.
---

# Embargo

{% include-markdown "../../includes/not_normative.md" %}

This page describes the Embargo theme of the Coordinated Vulnerability Disclosure (CVD) desiderata.
Its desiderata put an embargo, and its end on its own terms, before an event that exposes the users of the vulnerable software.
The page is for people who study the CVD process, and no part of it is normative.
[What Makes a Case Go Well](what_makes_a_case_go_well.md) defines a desideratum and the five themes, and [What a Case Records](what_a_case_records.md) gives the events and their symbols and the three ways an embargo ends.

---

## What this theme protects

An embargo is a means, not an end.
It exists to give vendors time for fix readiness ($\evF$) and fix deployment ($\evD$) before public awareness ($\evP$), a public exploit ($\evX$), and observed attacks ($\evA$).
The theme protects that time: an embargo in place before the exposure, an end that the participants planned, and every fix ready by then.
A case that achieves $\evF \prec \evP$ without an embargo is not a worse case.

A score keeps this theme in a part of its own, the embargo part ([Judging a Case Against Chance](judging_against_chance.md#the-end-part-and-the-embargo-part)).
Case advice keeps no such part: it judges every desideratum of the case, this theme's included, goal by goal ([Case Advice](case_advice.md)).

---

## The desiderata

{% include-markdown "./_desiderata_embargo.md" %}

---

## Why each one is here

### An embargo before public awareness

$\evE \prec \evP$, $\evE \prec \evX$, and $\evE \prec \evA$ put an active embargo before each exposure.
They are one desideratum, because an embargo can start only before all three events ([Equivalence and implication](judging_against_chance.md#equivalence-and-implication)).

The prototype assumes that every case starts with an embargo.
The embargo is a default that the participants publish, or the protocol default ([Default Embargoes](../process_models/em/defaults.md)).
Under this assumption, a new case starts in Embargo Management (EM) Active, unless $\evP$, $\evX$, or $\evA$ already occurred.
In that condition, the case stays in EM None (EP-04-008, EP-04-020).
Thus $\evE \prec \evP$ fails only when the report arrives, or the case is created, after $\evP$, $\evX$, or $\evA$ already occurred.

An implementation that does not start every case with an embargo can fail this desideratum in more ways.
For example, the participants can be slow to agree to an embargo, and the vul can become public before they agree.
Thus the desideratum is itself an argument for default embargoes.
A default embargo is a mechanism that makes the case achieve the desideratum more often.

### An embargo that ends on its own terms

$\evExOwn \prec \evP$, $\evExOwn \prec \evX$, and $\evExOwn \prec \evA$ put the end of the embargo on its own terms before each exposure.
They are one desideratum too, and the most useful of the theme.
Public awareness and a public exploit each end an active embargo (VP-09-001).
Thus any embargo exit after $\evP$ or $\evX$ is an exit on a threat signal ($\evExThreat$).
Observed attacks SHOULD also end an active embargo (VP-09-003), and in this codebase the CASE_MANAGER does not commit an active embargo beside observed attacks (CSB-18-004).
Thus, in this codebase, an exit after $\evA$ is also $\evExThreat$.

The desideratum $\evExOwn \prec \evP$ shows that the embargo ended as planned.
Disclosure did not force the end of the embargo.
An embargo that ends early for another reason ($\evExOther$) fails the desideratum, because it did not end as planned.
But $\evExOther$ is not a threat signal, so the measure does not count it as $\evExThreat$.

A publication counts as planned only after a normal end: at the end time, or after an early end because fixes are ready or deployed ([ADR-0226](../../adr/0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md)).
There are two reasons.
The Case Owner tracks the case but does not dictate the behavior of the other participants, so its publication is no more planned than theirs.
And a participant can break an embargo of its own free will and still report that it published, so counting any participant's own publication as planned would score a breach as a planned disclosure.
The CASE_MANAGER checks the end time before it judges a received status, so a publication received at or after the end time follows the end on the ledger.

This desideratum also covers two preferences of the protocol.
Participants SHOULD NOT publish while an embargo is active (VP-05-006, VP-05-014), and exploit publishers SHOULD NOT release exploit code while an embargo is active (VP-14-012).
A participant that publishes during the embargo sets $\evP$ or $\evX$, and the embargo ends on a threat signal.
Thus the case fails $\evExOwn \prec \evP$ or $\evExOwn \prec \evX$.
The path preferences also record that embargo as breached ([An embargo breach](#an-embargo-breach)).

### Every vendor's fix before the embargo ends on its own terms

$\evF_i \prec \evExOwn$ asks every vendor's fix to be ready before the embargo ends on its own terms.
It is stronger than the protocol requires.
VP-09-007 lets an embargo end when a quorum of vendors has a fix ready, and VP-14-009 asks participants to extend for a vendor whose fix is not ready yet.
A case that ends its embargo at a quorum fails the desideratum once for each vendor whose fix is not ready yet, and the measure counts each of these failures.

A lesser outcome is also worth observing.
The Case Owner can end the embargo early because a quorum of vendors has a fix ready.
The terminated embargo then records the cause `FIX_READY`, with the vendors whose readiness made the quorum (EMB-13-010).
But the protocol does not define a quorum.
The `FIX_READY` cause is a claim of the Case Owner, and the CASE_MANAGER records it as given (EMB-13-005).
Thus a measure can count the cases that ended at a claimed quorum, but it cannot judge whether the quorum was sufficient.

In the chance model, $\evExOwn \prec \evP$ holds whenever $\evExOwn$ occurs, so $\evF_i \prec \evExOwn$ alone implies $\evF_i \prec \evP$.

### A rule that this theme does not hold alone

A participant SHOULD NOT close its report while an embargo is active, unless it first tells the others that it is closing and whether its Embargo Consent continues (RMB-14-003).
The theme does not make $\evEx \prec \evC_i$ a desideratum on its own.
Alone, it would reward a bad pattern: a participant publishes early, the embargo ends, and then the participant closes its report.

The embargo exit is instead one of the closer's completion events ([A close after the work is done](handling_and_completion.md#a-close-after-the-work-is-done)).
For a vendor, it is part of $\evP, \evEx \prec \evC_i$, which applies only when the vendor learned of the vul before the public did.
A close after the exit earns nothing in itself; it only avoids a break.
A participant that publishes early still makes the case fail $\evExOwn \prec \evP$.
A close while the embargo is active breaks the completion goal, even when the participant announced it, because the participant is out of the loop if the terms change.

The Case Owner cannot close the case while an embargo is active, because the CASE_MANAGER refuses the close (CM-23-011).
Thus the rule that the Case Owner does not close the case while an embargo is active is a [conformance ordering](what_makes_a_case_go_well.md#conformance-orderings), not a desideratum.

---

## Path preferences

A path preference is a count, a ratio or a mark over the shape of a case's history, not an order of two events ([Path preferences](what_makes_a_case_go_well.md#path-preferences)).
The measure layer computes each preference of this theme from the case's event history (`vultron/measure/preferences/`), with the two extra revision counts that [Embargo revisions](#embargo-revisions) names.
[Chance Values for Path Preferences](path_preference_chance.md) gives the value that chance gives each one, where the indifference walk can give one.

| Preference | Measure | For | Events it reads |
|---|---|---|---|
| A participant answers an embargo Invite before its RSVP deadline | Invites answered before they time out, out of those Invites and the Invites that time out at their RSVP deadline, not counting the Invites that the case's close times out before their deadline | Each participant | The embargo `Invite(EmbargoEvent)`, the participant's `Accept` or `Reject`, the CASE_MANAGER's `Update(EmbargoConsent)`, and the case-close entry |
| A case revises its embargo few times | The number of embargo revisions that the Case Owner activates, not counting the replacement of a default embargo | The case | The revision proposal's `Invite(EmbargoEvent)` and the Case Owner's `Update(EmbargoEvent)` that activates it |
| An embargo is as short as the fixes allow | The embargo duration, divided by the time until the last vendor's fix is ready | The case | Embargo start ($\evE$), embargo exit ($\evEx$), and fix readiness ($\evF_i$) of each vendor |
| The embargo does not outlive public awareness, a public exploit or observed attacks | For each of the three signals whose first report finds an embargo in force: the time from that report to the embargo exit, and that time as a share of the time the embargo had left; and whether the exit came within an allowance of 24 hours | The case | The first status that reports the signal, the embargo exit ($\evEx$), the case-close entry, and the embargo's end time |
| An embargo is not breached | For each embargo that public awareness or a public exploit reached while it was in force, one breach: its signals, when it was first reported, its evidence, and what each status said about it | The case | Every public-state basis that a status states, every status that sets P or X with no basis, and the embargo start ($\evE$) and exit ($\evEx$) |
| Each decision on an embargo proposal follows the advice on embargo length | For each embargo proposal, and each Case Owner acceptance or rejection of one, a terms mark: good, bad or no mark | The case | The embargo proposals with their end times and `ledgerPosition`, the Case Owner's rejections, the embargo starts ($\evE$) and exits ($\evEx$), and fix readiness ($\evF_i$) of each vendor |

The first three grow out of the 2022 criteria for reward functions over EM histories ([Reward Criteria (2022)](origins/reward_criteria_2022.md)), the outlive and breach preferences out of [ADR-0226](../../adr/0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md), and the terms marks out of [ADR-0230](../../adr/0230-an-embargo-proposal-and-its-answer-are-judged-by-their-terms.md).
Each count, ratio or mark stays separate, so a reader can see which preference a case met and which it did not ([ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md)).

### Invites answered before their deadline

An embargo Invite asks a participant to agree to an embargo, and carries an [RSVP deadline](what_a_case_records.md#clock-decisions-are-stamped-when-the-case_manager-next-acts).
A participant that does not answer by the deadline gives a pocket veto: the Invite times out, and the participant is not a signatory.

The Participant Embargo Consent (PEC) model gives each participant one consent row for each embargo in the embargo register.
An Invite sets the row to `INVITED`.
An answer, an `Accept` or a `Reject` of the Invite, sets the row to `AGREED` or `DECLINED`.
An Invite that passes its RSVP deadline without an answer sets the row to `TIMED_OUT`, in an `Update(EmbargoConsent)` entry of the CASE_MANAGER (CM-28-015).
A row can be invited again after it times out (CM-18-003).
For example, when a late `Accept` names an embargo that is no longer available, the CASE_MANAGER invites the participant to the case's current terms, and the participant's row for those terms goes from `TIMED_OUT` to `INVITED` (EMB-17-003).
Thus one row can hold more than one Invite.

The measure counts Invites in the event history, not rows at their last status.
The last status of a row is not enough, because a late answer still changes the row.
A late `Accept` sets a `TIMED_OUT` row to `AGREED` when the embargo is still available.

An Invite is answered before its deadline when the participant's answer comes before any timeout of that Invite in the ledger.
The CASE_MANAGER times out each overdue Invite before it processes any other embargo activity for the case, including the late answer itself (CM-28-015, CM-28-028).
Thus a late answer always comes after the `Update(EmbargoConsent)` that timed out its Invite.
A participant can change its answer, and the ledger records each changed answer (CM-18-003).
A repeat of the same answer adds no ledger entry (CM-13-005).
The measure counts each Invite once, by its first answer.

For participant $i$, the measure is:

$$
\frac{\text{Invites to } i \text{ answered before a timeout}}
     {\text{Invites to } i \text{ answered before a timeout, or timed out at their deadline}}
$$

The ratio does not count the Invites that the case's close timed out.
When the Case Owner closes the case, the CASE_MANAGER times out every Invite that still waits for an answer, without waiting for its RSVP deadline (CM-23-014).
These `Update(EmbargoConsent)` entries come after the case-close entry in the ledger.
Some of these Invites were already past their RSVP deadline, because the CASE_MANAGER times out an Invite only when it next reads the consent rows (CM-28-007).
Thus the measure compares the RSVP deadline of each Invite with the commit stamp of the case-close entry.
An Invite whose deadline is at or before the close counts as a deadline timeout.
An Invite whose deadline is after the close is not counted, because the participant still had time to answer it.

The ratio also does not count an Invite that stays at `INVITED` because its embargo was rejected, canceled, replaced, or ended before the participant answered.
That participant had no Invite left to answer.

The ratio does not count the first Stub Invite to the case.
Its acceptance both joins the case and agrees to an active embargo (CM-11-001), but a case Invite carries no RSVP deadline (CM-23-014).
Thus the first Stub Invite can never time out at a deadline, and counting it would only raise the ratio.
A Stub Invite that the CASE_MANAGER sends again after the embargo changes is different (CM-11-016).
The CASE_MANAGER records the RSVP deadline of that Stub Invite on the consent row for the embargo now in force, so that row can time out at its deadline.
Thus the ratio counts that Stub Invite.

A participant with no counted Invites has no ratio.

Each Invite is also an order goal of its invitee in case advice: the answer comes before the Invite's timeout ([Case Advice](case_advice.md)).
An answer meets the goal, a timeout at the deadline breaks it, and an Invite left uncounted, as above, makes it no longer apply.
The ratio is the summary of these goals for one participant: the goals met, out of those met or broken.

### Embargo revisions

A revision is a proposal to change the embargo in force, for example to change its end time.
The CASE_MANAGER commits each revision proposal as a ledger entry (EP-09-001).
The participants answer the revision, but their answers are only their own consent.
The Case Owner decides the revision: its `Update(EmbargoEvent)` setting `status` to `ACTIVE` activates the revision, and the activated revision replaces the embargo in force (EP-09-005).

For the case, the measure is the number of the Case Owner's activation entries that activate a revision while an embargo is in force.
The revision proposals that the Case Owner did not activate are a second, separate count.
A revision proposal is a proposal made while an embargo is in force, a default embargo included.
The count includes each such proposal that the Case Owner rejected, that the CASE_MANAGER canceled, or that is still open.
Each activation names the proposal that it activates, and the proposal entry names the participant that proposed it.
Thus the count of revisions is also split by the proposing participant.
A relayed copy of a proposal, or a fresh Invite after a late `Accept` (EMB-17-003), is not a new proposal, so the split uses the proposal entry, not every `Invite(EmbargoEvent)`.
The event history records one embargo proposal event for each proposal entry, and that event names the proposer.
When the history has no proposal for a revision, as a merge of replicas can lose one, the revision counts in the total but under no proposer.

A case usually starts with a default embargo ([Default Embargoes](../process_models/em/defaults.md)).
Then the first negotiated embargo is itself a revision, because it replaces the default embargo.
That replacement is the normal path, not churn, so the measure reports it separately and counts the revisions after it, in the count and in its split by proposer.

A low count is the preference.
A count of zero does not mean the case did well, because a case can need a revision to give a vendor whose fix is not ready yet more time (VP-14-009).
Thus a reader compares the count with the embargo-duration ratio below.

### Embargo duration against the time until the last fix

An embargo exists to give vendors time to make their fixes ready.
An embargo that lasts much longer than the fixes need delays public awareness for no gain.
An embargo that ends before every vendor's fix is ready leaves some vendor without a fix.

For the case, the measure is:

$$
\frac{t(\evEx) - t(\evE)}{\max_i t(\evF_i) - t(\evE)}
$$

The numerator is the embargo duration: the time from the embargo start to the embargo exit, across every revision.
The denominator is the time from the embargo start until the last vendor's fix is ready.
The denominator uses every vendor with a fix ready, including a vendor that first decided the report was Invalid.

A ratio near 1 is the preference.
A ratio above 1 shows an embargo that lasted longer than the last fix needed.
A ratio below 1 shows an embargo that ended before the last fix was ready.
When the embargo ended on its own terms ($\evExOwn$), the desideratum $\evF_i \prec \evExOwn$ counts each vendor whose fix was not ready when the embargo ended ([above](#every-vendors-fix-before-the-embargo-ends-on-its-own-terms)).

Each time comes from the commit stamp of the ledger entry for the event, with one exception.
For an embargo that ended because its end time was reached (`END_TIME_REACHED`), the end time on the embargo is the actual end, and the commit stamp is only the latest possible end ([What a Case Records](what_a_case_records.md#clock-decisions-are-stamped-when-the-case_manager-next-acts)).

The ratio is not defined in these conditions:

- The case had no embargo.
- The embargo has not ended yet.
- Every fix was ready before the embargo started, so the denominator is not above zero.
- No vendor has a fix ready.
- The case is still open, and a vendor whose report reaches Valid has no fix ready yet.

After the case closes, a vendor whose report reached Valid and that has no fix is a vendor without a fix.
The measure reports each such vendor beside the ratio, and computes the ratio over the vendors with a fix.

### The embargo does not outlive public awareness, a public exploit or observed attacks

Public awareness makes an embargo moot, and a public exploit implies public awareness, so the protocol ends the embargo then.
Observed attacks should end the embargo, but a case may keep it ([ADR-0226](../../adr/0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md)).
The protocol states the rule as instantaneous, but a case lags the world.
A participant's status that reports the signal is recorded on receipt.
By default the CASE_MANAGER waits for the Case Owner's authorization before it adopts the signal into the case status, and the adoption starts the teardown.

For each of the three signals, the measure starts at the commit stamp of the entry that records the first status that reports the signal.
The measure applies only when an embargo was in force at that entry.
It runs to the commit stamp of the first embargo exit at or after the report.
A revision continues the embargo, so the exit can end a later revision, but an exit of an embargo that a revision already replaced is not its end.
An embargo that starts after the first report is not measured.
With no exit, the measure runs to the case's close, and without a close it runs to the last entry, so the time is a lower bound.

Beside the time, the measure records the time the embargo had left at the report: its end time less the report's commit stamp.
It also gives the time as a share of the time left.
A share near 1 shows an embargo that ran on as scheduled, and a share near 0 shows an embargo that the signal cut short.

For each signal, the goal is met when the exit comes within an allowance after the report.
The allowance is a protocol default of 24 hours, the same for all three signals, and an analyst can set another ([Path preferences](what_makes_a_case_go_well.md#path-preferences)).
An embargo still in force at the last entry has not met the goal, however short the time.

Observed attacks are judged against the same allowance, though the protocol only says that they should end the embargo.
For them, the share of the time left also shows whether the discovery of attacks meaningfully shortened the embargo.

The measure reads the ledger as it happened.
The chance walk instead ends an embargo in force at once when one of the three signals arrives, because this codebase ends the embargo in the act that adopts the signal.
A log from an implementation that waits would read as an immediate end through that step.

### An embargo breach

An embargo is breached when public awareness or a public exploit reaches it while it is in force.
A breach is a fact about the case's embargo, not about a participant.
"I posted it" and "I saw it posted" are two perspectives on one breach, not two breaches.
The measure counts no breach against a participant, and it does not choose one perspective over another.

For each breached embargo, the measure records one breach.
A revision continues the embargo that it replaces, so an embargo revised while P stood is breached once.
The breach holds its signals, the log index and commit stamp of its first report, and every observation of P or X received while the embargo was in force.
Its signals are the ones the case first observed while the embargo was in force, and its first report is the first observation of one of them.
An observation of a signal that was already public before the embargo started is still a perspective on the breach.
Each observation keeps its author and its public-state basis as stated, or records that the status stated none ([Public awareness is one event](what_a_case_records.md#public-awareness-is-one-event)).
The breach also lists the evidence links of those bases, each link once.

Information that was public before an embargo was in force breaks no embargo, and neither does a publication after a normal end.
Observed attacks do not make the information public, so they break no embargo.

The breach is a path preference, not an ordering desideratum, so the chance models do not change.
The desideratum $\evExOwn \prec \evP$ already counts a publication during an embargo as a bad outcome.
The breach adds what is known about it: its evidence, and what each participant said.

### The terms of each embargo decision

The terms check gives each embargo proposal, and each Case Owner acceptance or rejection of one, one mark when it is made: good, bad or no mark.
The mark follows the EM docs' advice on embargo length, read from the end times that the case's ledger records.
The check marks decisions that were made, and it recommends nothing ahead of time.

The check does not mark a participant's answer to its own Invite.
That answer decides only whether the participant is bound, not whether the case has an embargo.
A cancellation is not a decision either, and neither is the default embargo that the case's creation seats.

Two facts decide most marks.
The first fact is whether every vendor's fix is ready: every vendor is at `VF` at the decision.
A vendor that has fixed only some of its products is not at `VF`, so its fix is not ready.
The second fact is how the terms compare with the embargo in force.
With no embargo in force, the terms are a first proposal.
Terms that end later than the embargo in force are an extension, and terms that end earlier are a shortening.

| Decision | Some fix not ready | Every fix ready |
|---|---|---|
| Reject the only proposal, no embargo in force | bad | good |
| Propose or accept a first proposal | good | no mark |
| Propose or accept an extension | good if it is reasonable | bad if it adds more than the extension threshold |
| Reject an extension | bad if it is reasonable | good if it adds more than the extension threshold |
| Propose or accept a shortening | no mark | good |
| Reject a shortening | no mark | bad |
| Propose or accept terms past one year | bad | bad |
| Reject terms past one year | good | good |
| Anything not listed | no mark | no mark |

Terms are past one year when they end more than one year after the decision's commit stamp.
The two rows about terms past one year take precedence over every other row.
The check reads no justification, so terms past 90 days and within one year are marked by the table alone.

The **extension threshold** is a parameter, 30 days in this codebase.
A measure run sets another with the `extension_threshold` argument of `path_preferences()` in `vultron.measure.preferences`.

While some vendor's fix is not ready, an extension is **reasonable** when it is small or when a quorum of participants agreed to it.
Any other extension gets no mark then, because the case does not record why it was asked for.
An extension is small when its end time is at most a share of the first activated embargo's length past that embargo's end time.
The length runs from the moment the activation accepted that embargo, and later revisions change neither the length nor the end time.
So the total time a run of extensions adds is counted, not each step.
A Case Owner decision on an extension is quorum-agreed when at least a share of the counted participants agreed to the extension at the decision.
The counted participants are every joined participant except the Case Owner and any participant whose only role is CASE_MANAGER.
A participant that never answered has not agreed, and with no counted participant there is no quorum.
A proposal is judged before anyone else has answered it, so only the small rule can make a proposal reasonable.

The **small-extension share** is one-quarter in this codebase, and the **quorum share** is one, so every counted participant must agree.
Both are choices of this prototype, and their production values are open policy questions.
A measure run sets them with the `extension_shares` argument of `path_preferences()` or `case_standing()`, an `ExtensionShares` value.

A proposal is judged on what its proposer could see: the embargo in force and each vendor's fix readiness at the ledger entry that its `ledgerPosition` names.
A proposal with no position, or with a position past the entry that records it, is judged at that entry.
A Case Owner decision is judged against the embargo in force at the decision.
With no embargo in force, only the decision on the open proposal that ends earliest is marked, as the first-proposal row or the reject-the-only-proposal row.
Among the revisions open against one embargo, only the Case Owner's first rejection is marked.

---

## Timing

[Margins and Intervals](margins_and_intervals.md) defines a margin and the other shapes of a timing measure, and says which timing measures are built.
The timing measures of this theme describe how an embargo is negotiated, how long it lasts, and how it ends.
EM is per case, and PEC is per participant and per embargo.

!!! note "Embargo terms used in this table"

    | Term | Meaning |
    |---|---|
    | Proposal | A participant proposes an embargo, and the Case Owner accepts or rejects the proposal |
    | Revision, EM Revise | A proposal to change the active embargo; the EM state is Revise while a revision is open |
    | RSVP deadline | The time by which an invited participant must answer an embargo Invite |
    | Pocket veto | An embargo Invite that reaches its RSVP deadline without an answer, so the consent row goes to `TIMED_OUT` |
    | Lapse | A participant lapses when it agreed to an earlier embargo, but has not agreed to the revision that is now active |
    | Threat signal | Public awareness, a public exploit, or observed attacks; the first two end an active embargo early, and observed attacks should (VP-09-003) |

    The [Glossary](../../reference/glossary.md#embargo-and-timing) defines each term.

| Measure | Definition |
|---|---|
| Time to embargo | Case creation to the embargo start ($\evE$), usually zero because a case starts with an active embargo |
| Decision latency | A proposal to the Case Owner's decision on it |
| Proposed revisions and time in Revise | How many revisions were proposed, activated or not, and the dwell time in EM Revise; the path preference above counts only the activated ones |
| Planned and actual length | The embargo's end time minus $t(\evE)$, against the time of the embargo exit ($t(\evEx)$) minus $t(\evE)$ |
| Time left at exit | The embargo's end time minus $t(\evEx)$; zero when the end time was reached |
| Exit cause | Whether the end time was reached, or the embargo ended early, and for an early end its recorded cause |
| Response latency | Each participant's time from an embargo Invite to its answer |
| Pocket-veto rate | The share of embargo Invites that go to `TIMED_OUT` at their RSVP deadline, not counting Invites that time out because the Case Owner closes the case |
| Lapse count | How many participants lapsed when a revision with longer terms came into force |

Time left at exit and exit cause together separate the two ways an embargo ends.
An embargo that ends early because every fix is ready ends on its own terms.
An embargo that ends early because of a threat signal has a margin of about zero against that threat signal.
With commit stamps, this margin is slightly negative, because the CASE_MANAGER commits the termination after the status that reported the threat signal.
The time left at exit of such an embargo is the cost of the threat.

---

## In a two-party case

A two-party case has one reporter and one vendor.
The desiderata, the path preferences, and the timing measures of this theme do not change, and vendor $i$ is always the one vendor.

---

## Planned

- [#6721](https://github.com/CERTCC/Vultron/issues/6721): the measures judge how each embargo ended, so a case gets no credit for an embargo that a leak or a breach ended.
- [#6970](https://github.com/CERTCC/Vultron/issues/6970): the measures mark each Case Owner decision on an embargo proposal, and each proposal, by its terms.

---

## Summary

| Kind of measure | In this theme |
|---|---|
| Ordering desiderata | An embargo, and its end on its own terms, before the exposure, and every vendor's fix before that end |
| Path preferences | Invites answered before their deadline, few revisions, an embargo as short as the fixes allow, an embargo that does not outlive the threat signals, and each embargo breach with its evidence and perspectives |
| Timing | Time to embargo, decision latency, proposed revisions and time in Revise, planned and actual length, time left at exit, exit cause, response latency, pocket-veto rate, lapse count |
| Planned | The terms of each proposal and decision |

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, the kinds of measure, and the catalog.
- [What a Case Records](what_a_case_records.md#splitting-embargo-exit-by-cause) — how the record splits an embargo's end by its cause.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page, and the equivalent groups.
- [Margins and Intervals](margins_and_intervals.md) — the margin of each desideratum, the clocks, and which timing measures are built.
- [EM Principles](../process_models/em/principles.md) — why an embargo exists and what cooperating with one means.
