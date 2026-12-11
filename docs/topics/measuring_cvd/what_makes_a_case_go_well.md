---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
introduces: [Desideratum]
description: >
  What a desideratum is, the five themes that sort every desideratum by the protection it puts before an exposure, the other kinds of measure, and the catalog.
---

# What Makes a Case Go Well

{% include-markdown "../../includes/not_normative.md" %}

This page defines a desideratum, the unit that every measure of a Coordinated Vulnerability Disclosure (CVD) case in this section is built on.
It sorts every desideratum into five themes by the protection that the desideratum puts first, and it names the other kinds of measure that are not desiderata.
It ends with the catalog of every desideratum.
The page is for people who study the CVD process, and no part of it is normative.

The page uses the events and symbols of [What a Case Records](what_a_case_records.md), which also tells how the case ledger records each event.
The table below repeats these events:

{% include-markdown "./_case_events.md" %}

---

## A desideratum

A **desideratum** is an order of two events that a case should achieve.
It is written $a \prec b$, which reads "$a$ before $b$".
For example, $\evF \prec \evP$ is the desideratum that a fix is ready before the vul is public.
The plural is *desiderata*.

The set of desiderata is one set.
The [2021 report](https://doi.org/10.1184/R1/16416771){:target="_blank"} by Householder and Spring listed twelve desiderata over six events.
The protocol's process models, such as Report Management (RM) and Embargo Management (EM), add more.
Every desideratum counts in the same way, whichever report first listed it.
The catalog records that first listing as an origin tag on each row, and no measure reads the tag.

### How a history meets a desideratum

A desideratum $a \prec b$ reads as $\neg(b \prec a)$: "$b$ does not come before $a$" ([ADR-0227](../../adr/0227-a-desideratum-a-before-b-holds-unless-b-comes-first.md)).
A history fails it only when $b$ occurs while $a$ has not yet occurred.
Every other history meets it, so the desideratum is met in four kinds of history:

- $a$ occurs before $b$.
- $a$ and $b$ occur together.
- $a$ occurs and $b$ never does.
- Neither $a$ nor $b$ occurs.

An event that never occurs counts as later than every event that does.
This reading gives an optional event, such as a mitigation that a case may never need, the meaning that its author intends.

In a recorded case, two events occur together only when one ledger entry records both, or when a rule of the chance model puts one at the other's entry.
For example, public awareness ends an active embargo at once, so the embargo's exit counts as part of the entry that records public awareness.
The ledger orders the events of separate entries by their log index, however close their times are.
How soon one event follows another is a separate measure, a path preference with an allowance, such as the embargo-outlive goal below.

The left side of a desideratum can be a group, such as $(\evF \lor \evM) \prec \evP$, "a fix or a mitigation before public awareness".
Here $\evM$ is mitigation available, one of the defensive facts that a case reads from its tagged case references ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md)).
A group orders its first member.
So the desideratum is met unless $\evP$ occurs while no member of the group has occurred yet.
A history that has only the mitigation still meets it.
The group is not the same as "each member before $\evP$", which a mitigation that follows public awareness would fail even when a fix came first.

A desideratum can also leave out the histories in which its first event never occurs.
The completion goal does this for each completion event ([A close after the work is done](handling_and_completion.md#a-close-after-the-work-is-done)).
Its $\evP \prec \evC_i$ breaks only when public awareness comes after the close, so a close before an event that never occurs breaks nothing.

A desideratum's scope can also be an order of events.
The completion goal's $\evP, \evEx \prec \evC_i$ applies only to the cases in which the vendor learned of the vul before the public did, because a vendor that does not know of the vul cannot close.
In a case where the public learned of the vul before the vendor did, the desideratum no longer applies: it is neither met nor broken.

The measures use this one reading for every desideratum, the twelve of the 2021 report included.
The chance walk used to read $a \prec b$ as "$a$ strictly before $b$", which a tie or a history with neither event fails.
For each of the twelve, the two readings give the same baseline, in both the 2021 report's model and the current model.
The twelve's current baselines differ from the 2021 report's only because the current model is different ([The twelve in 2021 and now](judging_against_chance.md#the-twelve-in-2021-and-now)).
One desideratum that the process models added does change: $\evAc_i \prec \evF_i$ now has a baseline of 1 ([Acceptance before a fix](handling_and_completion.md#acceptance-before-a-fix)).

### A desideratum is one that a case can fail

A desideratum is useful as a measure only if a case can fail it.
The measures compare how often a desideratum holds in cases with how often it holds by chance ([Judging a Case Against Chance](judging_against_chance.md)).
If the protocol enforces an order, the order holds in every conforming case, so it tells nothing about how well the case went.
A conforming case is a case in which every participant follows the protocol.

The process models contain rules of two kinds:

- A MUST is a requirement that the implementation enforces.
  An order that a MUST sets is a **conformance ordering**.
  A history that breaks it shows a broken implementation, not a case that went badly.
- A SHOULD, or a preference that a model states without a requirement, is not enforced.
  A conforming case can break it, so it can be a desideratum.

---

## Protection before exposure

Three events expose the users of vulnerable software: public awareness ($\evP$), a public exploit ($\evX$), and observed attacks ($\evA$).
Almost every desideratum puts a protection before one of these exposure events.
The protection can be a fix, a mitigation, a detection, a vendor that knows of the vul, a warning to the public, or an embargo.
The few desiderata with no exposure event on the right order two steps of a vendor's own work, a fix before the end of the embargo that protects it, or a fix before a lesser defense.

Each exposure event exposes some vendor's users, and each kind of desideratum protects a known group of them:

- A desideratum about one vendor, such as $\evF_i \prec \evP$, protects that vendor's users.
- A desideratum of only case-wide events, such as $\evP \prec \evX$ or an embargo desideratum, protects every vendor's users.
- $\evAc_i \prec \evF_i$ and $\evF_i \prec \evExOwn$, which name no exposure event, protect that vendor's users indirectly, through its fix.

No desideratum protects the reporter.
[Whom each desideratum protects](case_advice.md#whom-each-desideratum-protects) shows how case advice groups the desiderata by whom they concern, which is also whom they protect.

---

## Five themes

A desideratum's theme is the protection that the desideratum puts first.
The themes group the desiderata, and the measures read the theme: a score's end part holds every theme but Embargo, and its embargo part holds the Embargo theme ([Judging a Case Against Chance](judging_against_chance.md#the-end-part-and-the-embargo-part)).

| Theme | What comes first | Page |
|---|---|---|
| Defense | A fix is ready, or deployed, or a mitigation or detection is in place, before the exposure; and a fix comes before a mitigation or a detection | [Defense Ready Before Exposure](defense_before_exposure.md) |
| Awareness | A vendor knows of the vul, decides that the report is valid, or accepts the report, before the exposure | [Awareness Before Exposure](awareness_before_exposure.md) |
| Warning | The public learns of the vul before an exploit or attacks, or an exploit is public before attacks | [Warning Before Harm](warning_before_harm.md) |
| Embargo | An embargo starts, or ends on its own terms, before the exposure, and every fix is ready before that end | [Embargo](embargo_desiderata.md) |
| Handling | A vendor accepts its report before its fix is ready, learns of the vul before another vendor's fix is ready, and closes its report only once its work is done | [Handling and Completion](handling_and_completion.md) |

---

## Events that require other events

Some events cannot occur until another event has occurred.
These causal requirements are rules of the models, so a conforming case never breaks them.
The 2021 report gave the first of them: a fix is deployed only after it is ready, and it is ready only after the vendor is aware ($\evD$ requires $\evF$, and $\evF$ requires $\evV$).

| Event | Requires | Rule |
|---|---|---|
| Fix deployed ($\evD_k$) | A fix ready from some vendor ($\evF_i$) | The vendor fix path; CSB-15-004 for a deployer that is not a vendor |
| Fix ready ($\evF_i$) | Vendor awareness ($\evV_i$), and the report Accepted, Deferred, or Closed; in the chance model, a report that has passed through Accepted | The vendor fix path; CSB-18-001 and its rationale |
| Report acceptance ($\evAc_i$) | Report receipt ($\evR_i$), which is vendor awareness for a vendor | The RM model; [Vendor Notification](../process_models/model_interactions/rm_em_cs.md#vendor-notification) |
| Embargo start ($\evE$) | No public awareness, public exploit, or observed attacks yet | CSB-18-002, CSB-18-003, CSB-18-004 |
| Fix published ($\evFpub$) | A fix ready from some vendor ($\evF_i$) and public awareness ($\evP$) | CEH-04-031 |
| Mitigation published ($\evMpub$), detection published ($\evDtpub$) | Mitigation available ($\evM$), detection available ($\evDt$), which the same entry makes true when none came before | CEH-04-032 |

A mitigation, a detection and a published fix are optional: a complete case may never hold them.
A case that never needed a mitigation is not a case that failed to get one, so a desideratum reads an optional event that never occurs as later than every event that does.

Two events also force another event at once in the Case State (CS) model.
A public exploit makes the public aware, and public awareness makes every vendor aware.
The page on Multi-Party CVD (MPCVD) [benchmarks](benchmarking_mpcvd.md) writes the fix path and these two events as the chains $D \Rightarrow F \Rightarrow V$ and $X \Rightarrow P \Rightarrow V$.
In each chain, a case that holds an event also holds every event to its right.

The requirements make some desiderata imply others.
A desideratum $b \prec c$ implies $a \prec c$ when $b$ requires $a$: a case that has $b$ before $c$ also has $a$ before $c$.
For example, $\evF \prec \evP$ implies $\evV \prec \evP$, because a fix requires vendor awareness.
In the same way, $\evAc_i \prec \evP$ implies $\evV_i \prec \evP$, because a vendor cannot accept a report that it has not received.
[Equivalence and implication](judging_against_chance.md#equivalence-and-implication) lists every pair of desiderata in which one implies the other, and the pairs that are the same desideratum.

---

## Kinds of measure

A desideratum is one of four kinds of measure that this section uses.

| Kind | What it measures | Example |
|---|---|---|
| Ordering desideratum | Whether a case puts one event before another | $\evF \prec \evP$ |
| Path preference | A count, a ratio or a mark over the shape of a case's history | The embargo Invites answered before their RSVP deadline |
| Margin | How long before the second event the first event came | The time from fix readiness to public awareness |
| Conformance ordering | An order that the protocol enforces, so a conforming case always meets it | $\evV_i \prec \evF_i$ |

Every desideratum in the catalog is an ordering desideratum.
A margin is the time between the two events of an ordering desideratum, so each desideratum has one ([Margins and Intervals](margins_and_intervals.md)).

### Path preferences

Some preferences are not orders of two events.
These preferences are about the shape of a history: how many steps it has, or how the participants reached a decision.

| Preference | Measure |
|---|---|
| A participant answers an embargo Invite before its RSVP deadline, rather than leaving it to a pocket veto | For each participant, the Invites answered before they time out, out of those Invites and the Invites that time out at their RSVP deadline, not counting the Invites the case's close times out before their deadline (CM-23-014) |
| A case revises its embargo few times | For the case, the number of embargo revisions that the Case Owner activates, not counting the replacement of a default embargo |
| An embargo is as short as the fixes allow ([EM Principles](../process_models/em/principles.md)) | For the case, the embargo duration divided by the time from embargo start until the last vendor's fix is ready |
| A report is judged correctly: a real vul is Valid and a bogus report is Invalid | For each participant, the validation decisions known to be correct out of those whose correctness is known |
| The embargo does not outlive public awareness, a public exploit or observed attacks ([ADR-0226](../../adr/0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md)) | For the case, the time from the first status reporting each signal to the embargo exit, and that time as a share of the time the embargo had left; and whether the exit came within a protocol default allowance of 24 hours |
| An embargo is not breached ([ADR-0226](../../adr/0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md)) | For the case, one breach for each embargo that public awareness or a public exploit reached while it was in force, with its evidence and what each status said about it, never a count against a participant |
| Each decision on an embargo proposal follows the advice on embargo length ([ADR-0230](../../adr/0230-an-embargo-proposal-and-its-answer-are-judged-by-their-terms.md)) | For each embargo proposal, and each Case Owner acceptance or rejection of one, a terms mark: good, bad or no mark, from its end time, whether every vendor's fix was ready, an extension threshold of 30 days, and, before every fix is ready, an extension's size next to the first embargo and the participants' agreement to it |

[Embargo](embargo_desiderata.md#path-preferences) defines the measures about embargoes, and [Awareness Before Exposure](awareness_before_exposure.md#path-preferences) defines the measure of correct validation, each with the events that it reads.
Each measure is a count, a ratio or a mark from the event history, and no measure combines them into one reward function ([ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md)).
Most of the preferences grow out of the criteria for reward functions over RM and EM histories in the 2022 reports ([Reward Criteria (2022)](origins/reward_criteria_2022.md)), the outlive and breach preferences come from ADR-0226, and the terms marks from ADR-0230.
A path preference is not an order of two events, so it has a count, a ratio or a mark of its own instead of a chance baseline.

The answered-Invite ratio sums up an order for each single Invite.
Each embargo Invite is an order goal of its invitee in case advice: the answer comes before the Invite's timeout ([Embargo](embargo_desiderata.md#invites-answered-before-their-deadline)).
The ratio stays the measure for each participant, over all its Invites.
[Chance Values for Path Preferences](path_preference_chance.md) gives the chance value of each count or ratio that the walk can give.

The embargo-outlive goal is a path preference because the chance models hold no time, so case advice does not judge it against chance.
It is read from the ledger as it happened, not through the step of the chance models that ends the embargo at once.
A case lags the world: a participant's status that reports public awareness is recorded on receipt, but adopting it into the case waits for the Case Owner's authorization by default.
So the measure starts at the commit stamp of the first status that reports the signal, and a log from an implementation that waits shows the wait.
Observed attacks are judged against the same 24-hour allowance as public awareness and a public exploit.
For each signal, the measure also reports the time as a share of the time that was left, which shows whether the discovery of attacks meaningfully shortened the embargo.

The 24-hour allowance is a default, and an analyst can set another.
A measure run sets it with the `outlive_allowance` argument of `case_standing()` in `vultron.measure.standing`, or of `path_preferences()` in `vultron.measure.preferences`.
The case shadow tool reads it from the `VULTRON_SHADOW__OUTLIVE_ALLOWANCE` environment variable, an ISO 8601 duration such as `PT48H` for 48 hours.
Its scoreboard shows the allowance beside each verdict, under **Path preferences**.
With no allowance set, both use the 24-hour default.
A negative allowance is refused: the measure raises an error, and the case shadow tool stops with the reason before it reads a case.

The terms marks are a path preference too, because the chance models hold no time, so every proposal looks the same to case advice.
Each mark judges one decision when it is made, not the whole embargo, and a participant's answer to its own Invite gets none.
The **extension threshold** is how much time an extension may add, once every vendor's fix is ready, before proposing or accepting it is bad.
It is 30 days in this codebase, a choice of this prototype that a community may set otherwise; a measure run sets it with the `extension_threshold` argument of `path_preferences()`.
Before every fix is ready, the check marks an extension only when it is reasonable: small next to the first embargo's length, or agreed to by a quorum of participants.
The small-extension share is one-quarter and the quorum share is one in this codebase.
A measure run sets them with the `extension_shares` argument of `path_preferences()` or `case_standing()`.
The case shadow tool reads them from the `VULTRON_SHADOW__SMALL_EXTENSION_SHARE` and `VULTRON_SHADOW__EXTENSION_QUORUM_SHARE` environment variables, each a fraction such as `1/3` or `0.6`.

### Conformance orderings

The orderings below are enforced by the protocol, so a conforming case cannot fail them.
A check of case data against them is still useful, because a history that breaks one shows a defect in an implementation.

| Ordering | Requirement |
|---|---|
| $\evV_i \prec \evF_i$ for every vendor $i$ | The vendor fix path ([History Constraints](possible_histories.md)) |
| $\evF_i \prec \evD_k$ for some vendor $i$, for every deployer $k$ that is not also a vendor | CSB-15-004 |
| $\evF_i$ only once participant $i$'s RM state is Accepted, Deferred, or Closed | CSB-18-001 |
| A report is never closed from Valid | VP-02-004, RMB-14-008 |
| The case is initialized before anyone else is invited and before any embargo change | CM-14-007, CM-14-014 |
| An embargo end time is set before an embargo-eligible case reaches RM Valid | DUR-07-004 |
| $\evS_k$ before any case content sent to $k$, while an embargo is active | CM-10-004, CM-10-005 |
| The Case Owner does not close the case while an embargo is active | CM-23-011 |

Case content includes case ledger entries, case announcements, status broadcasts, and embargo announcements.
Participants SHOULD NOT share the report by other routes with a participant that has not agreed to the embargo either (VP-08-006, EMB-11-001).
The case cannot observe information shared by other routes, so a measure of the case cannot check this preference.

---

## Scope

Each desideratum is measured over a set of cases or vendors, its scope.
A desideratum over only the case's events, such as $\evP \prec \evX$, is measured over every case.
A desideratum about one vendor is measured for every vendor, each scored alone.
A desideratum about a report's validation or acceptance is measured for every vendor, whether or not its report reaches Valid.

The goal is a process in which only valid reports enter, and in which every report is handled.
Thus a report that the vendor decides is invalid misses these desiderata, and the loss shows that the process let an invalid report in.
The decision that a report is invalid uses effort that a valid case could have had, so the loss is a real cost of the process, not a mistake of the measure.
The case does not record which vendors the vul affects, so the path preference for correct validation measures whether each decision was right.

A scope for scoring is one vendor ([ADR-0200](../../adr/archived/0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md)).
A vendor's scope holds every desideratum of every theme, with each group of equivalent desiderata counted once.
It leaves out $\evV_i \prec \evF_j$, which is contested ([Handling and Completion](handling_and_completion.md)).
It also leaves out the four fix-first desiderata, such as $\evF \prec \evM$, which are contested ([Defense Ready Before Exposure](defense_before_exposure.md#fix-first)).
A participant with no vendor path, such as a deployer that is not also a vendor, has no scope of its own yet.
Its only goals in case advice are those of its embargo Invites: the answer comes before the Invite's timeout ([Path preferences](#path-preferences)).

---

## The catalog

The catalog lists every desideratum, grouped by theme.
The code builds the table from its list of desiderata (`uv run desiderata-docs --write`), so the page and the measures cannot disagree.
The column "Model" names the chance model that the desideratum's baseline comes from, as [Where each desideratum's chance comes from](judging_against_chance.md#where-each-desideratums-chance-comes-from) explains.
The column "Origin" names the source that first listed the desideratum: the 2021 report, the process models, or the defensive facts of ADR-0228.

{% include-markdown "./_desiderata_catalog.md" %}

The catalog has no order of desirability.
The twelve desiderata of the 2021 report are in the order that report printed them, which runs from the rarest by chance to the most common in that report's model.
The current model keeps the two rarest first but changes the order below them ([The twelve in 2021 and now](judging_against_chance.md#the-twelve-in-2021-and-now)).
Rarity by chance tells how much skill a met desideratum shows, not how much the desideratum matters ([The chance baseline of a desideratum](judging_against_chance.md#the-chance-baseline-of-a-desideratum)).

---

## In a two-party case

A two-party case has one reporter and one vendor.
A two-party case is a special case of the same model, not a different model.

| Theme | In a two-party case |
|---|---|
| Defense | No change. $\evF_i \prec \evP$ becomes $\evF \prec \evP$ for the one vendor, and the defensive desiderata name that vendor's fix. |
| Awareness | No change. Vendor $i$ is always the one vendor. |
| Warning | No change. |
| Embargo | No change. Vendor $i$ is always the one vendor. |
| Handling | $\evAc_i \prec \evF_i$, $\evF_i \prec \evC_i$ and $\evP, \evEx \prec \evC_i$ do not change. $\evV_i \prec \evF_j$ becomes $\evV \prec \evF$, which the vendor fix path already enforces. |

The conformance ordering of embargo agreement before case content is always true for the reporter.
The case makes the reporter a signatory of any active embargo when the case is created (CM-14-012).

---

## Further reading

- [What a Case Records](what_a_case_records.md) — the events that these desiderata order, and the gaps in the record of them.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline of each desideratum, its weight, and how a case is scored.
- [Margins and Intervals](margins_and_intervals.md) — the margin of each desideratum: how long before its second event its first event came.
- [What Does *Success* Mean in CVD?](../background/cvd_success.md) — the twelve desiderata of the 2021 report in plain words.
- [CVD Case State Interactions with the RM and EM Process Models](../process_models/model_interactions/rm_em_cs.md) — the couplings between the models that these desiderata draw on.
