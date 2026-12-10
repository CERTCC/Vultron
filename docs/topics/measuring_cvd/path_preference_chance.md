---
stakeholder_type: [process-researcher]
level: 500
page_type: explanation
subject: neutral
description: >
  A spike that adds embargo Invites, their answers, and joining to the indifference walk, and finds which path preferences get a chance value.
---

# Chance Values for Path Preferences

{% include-markdown "../../includes/not_normative.md" %}

This page records a spike for people who study the Coordinated Vulnerability Disclosure (CVD) process.
The spike adds embargo consent and joining to the indifference walk.
It then asks which path preferences get a chance value from the walk.
The page gives the models, the chance values, and a recommendation for case advice.

Read these pages first:

- [A Random Walk through CVD States](random_walk.md) gives the indifference walk.
- [Judging a Case Against Chance](judging_against_chance.md) gives the one-vendor model and its rules.
- [Embargo](embargo_desiderata.md#path-preferences) defines each path preference about embargoes and its measure.
- [Case Advice](case_advice.md) gives the goal-by-goal comparison of options.

---

## The question

A path preference is a preference about the shape of a case history, not about the order of two events.
[ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md) makes each path preference a count or a ratio.
ADR-0182 gives a count no chance value, so case advice cannot compare a count with chance.
A vendor's desiderata concern that vendor, so a participant with no vendor path, such as a reporter or a coordinator, needs a goal of its own to have anything at stake in case advice.

The spike asks one question for each path preference.
Can the walk give the preference a chance value, when the walk also models embargo consent and joining?
The spike studies three path preferences:

| Path preference | Measure | For |
|---|---|---|
| Answered Invites | Embargo Invites answered before they time out, out of those Invites and the Invites that time out at their RSVP deadline | Each participant |
| Few revisions | The embargo revisions that the Case Owner activates | The case |
| Short embargo | The embargo duration, divided by the time from the embargo start until the last vendor's fix is ready | The case |

The spike does not study the fourth path preference, validation accuracy.
Its measure needs to know whether the vul is real, and the walk does not hold that fact.

---

## What a chance value of a count is

The chance value of a desideratum is the chance that the desideratum holds under the walk.
The chance value of a count is the expected total of the count under the walk.
The walk adds the count up step by step, from the start until the walk ends.
The walk is solved exactly, as an absorbing Markov chain, with no simulation.

A ratio needs one more decision.
Some walks have no counted Invite, and a walk with no counted Invite has no ratio.
Thus the spike uses the **pooled share**: the expected number of Invites answered, divided by the expected number of Invites counted.
The pooled share is the ratio that many cases tend to, when their Invites are added together.

The walk orders events, and it holds no time.
Thus the walk can give a chance value only to a measure that reads the order of events or their number.

---

## The models

ADR-0182 takes each chance value from the smallest model that holds the events of the measure.
The spike adds two extensions to the one-vendor model.
Each extension follows the same rules as the one-vendor model.
The walk obeys every rule that the protocol enforces, and no rule that the protocol states only as a SHOULD.

### A settled revision is an activation or a rejection

The one-vendor model takes a settled revision as one step, from the Embargo Management (EM) state Revise to EM Active.
The EM table reaches EM Active from EM Revise by an accept and by a reject, so the step does not tell the two apart.
The revision count reads which revisions the Case Owner activates.

Thus the first extension splits the step into two steps: an activation and a rejection.
By indifference, the two steps have the same probability.
The one-vendor model splits the embargo exit by its cause in the same way.

### One invitee

The answered-Invite ratio reads the Invites of one participant.
Thus the second extension adds one **invitee** to the model.
The invitee is a participant with no vendor path, such as a reporter or a coordinator.

The model holds three facts about the invitee:

| Fact | Values |
|---|---|
| Where the invitee stands toward the case | A Stub Invite is open, joined, or refused |
| The consent row for the embargo in force | One of the states of Participant Embargo Consent (PEC), or no row |
| The consent row for the pending proposal or revision | One of the PEC states, or no row |

Each change of a row comes from the PEC transition table.
From `INVITED`, a row can change to `AGREED`, `DECLINED`, or `TIMED_OUT`.
A row can also change after the first answer: a late answer, a changed answer, or a withdrawal.
The measure counts each Invite once, by how it first ends, so these later changes add to no count.

The table below gives the rules that connect the invitee to the embargo.

| Event in the model | What happens to the invitee |
|---|---|
| An embargo proposal or a revision proposal | A joined invitee gets an Invite: its row for the new terms is `INVITED` (EP-09-004) |
| A proposal is rejected or canceled, a revision is rejected, or the embargo exits | The row for those terms is gone. An Invite that was open on it is in no count |
| A proposal or a revision is activated | Its row becomes the row for the embargo in force. An open Invite stays open |
| An embargo is activated or revised while a Stub Invite is open | The CASE_MANAGER sends the Stub Invite again, with a deadline (CM-11-016). This Invite is counted |
| The invitee accepts the Stub Invite while an embargo is in force | The invitee joins and agrees to the embargo (CM-11-001) |
| The invitee joins while a proposal or a revision is pending | The invitee gets an Invite for it after it joins (CM-17-014) |
| The joint model forces its next step | The invitee cannot act until that step occurs |

The first Stub Invite has no deadline (CM-23-014).
Thus the model does not count it.

### Two invitees, for two kinds of participant

The spike solves the model with two invitees, one at a time.
A **seated invitee** is a participant from the start, like a reporter that the case seats at its creation.
An **invitee with a Stub Invite** starts outside the case, with an open Stub Invite, like a coordinator that the Case Owner invites.
The second invitee is the one that models joining.

### Three simplifications

The spike keeps the models small with three simplifications:

- Several pending proposals, or several pending revisions, share one row.
  The EM model also gives them one state.
- The model holds no embargo terms.
  Thus no activation carries consent over to a shorter revision (EP-05-003).
  Also, no late Accept of terms that are no longer available gets a new Invite (EMB-17-003).
- The case never closes in the model.
  Thus no Invite is timed out by the close of the case (CM-23-014).
  The ratio does not count those Invites in any case.

### What each extension costs

The table gives the size of each model and the expected counts that each model gives.
"Largest cycle" is the number of states in the largest set of states that the walk can circle through.
The walk solves one linear system for each such set, so this number sets the cost of the solution.
"Answered" and "Timed out" are expected numbers of counted Invites.
"Revisions" is the expected number of activated revisions.

```python exec="true" idprefix=""
from vultron.measure.baselines.render import consent_model_table

print(consent_model_table())
```

Each extension adds states, and the test suite checks that each row of the table has more states than the row above it.
The split adds few states, because the state marks how a revision settled only until the next step.
The seated invitee adds states only where terms are pending or in force, because only there does it hold rows.
Its rows can change back and forth, for example from `AGREED` to `DECLINED` and back, so its largest cycle is larger.
The invitee with a Stub Invite adds the most states, because it also has states outside the case.

Neither extension changes a desideratum's chance value.
The invitee's steps never change the state of the one-vendor model.
A revision state has the same exits as an active embargo, so a settled revision changes only how long the walk stays in the embargo.
Thus each desideratum keeps the chance value that the one-vendor model gives it.

---

## The chance values

### Answered Invites: 2/3

The chance value of the answered-Invite ratio is 2/3, for each counted Invite.
Both invitee models give this share.

The PEC transition table gives this value.
While an Invite is open, three steps can end it and count it: `AGREE`, `DECLINE`, and `TIME_OUT`.
Two of the three steps are answers.

The walk gives each step the same probability, in every state.
Thus each open Invite is answered two times as often as it times out.
Other steps can end the Invite without a count, but these steps remove the same share from the answers and from the timeouts.

This argument does not use the rest of the model.
It needs only one condition: while an Invite is open, the three PEC steps are its only counted ends, each is one step, and in each state the walk allows all three or none of them.
Thus the share is 2/3 in any model that meets this condition, whatever else the model holds.
A model that adds another counted end, such as a carry-over that answers for the participant (EP-05-003), changes the share.
The test suite checks the share from every state that the walk can reach, in both invitee models.

The expected number of counted Invites does depend on the model.
By chance, an embargo seldom starts before a threat signal ends the chance of one.
Thus a walk has few counted Invites, and a walk with a Stub Invite has fewer.

### Few revisions: an expected count

The chance value of the revision count is the expected number of activated revisions in the model with the split.
The table above gives this number, for every case and for the cases that start an embargo.
The invitee does not change it.

A small state of the model can be checked by hand.
Suppose that the vendor is done, nothing is public, and the embargo is in force.

From EM Active, six steps are open: the three threat signals, a revision proposal, and the two exits.
From EM Revise, seven steps are open: the three threat signals, the activation, the rejection, and the two exits.
A threat signal and an exit end the embargo, so no revision can follow them.
Let $a$ be the expected count from EM Active, and $r$ the expected count from EM Revise:

$$
a = \frac{r}{6}, \qquad r = \frac{1 + a}{7} + \frac{a}{7}
$$

Thus $a = 1/40$ and $r = 3/20$.
The test suite checks these two values against the walk.

### Short embargo: no chance value

The walk cannot give the embargo-duration ratio a chance value.
The ratio divides one time by another time, and the walk holds no time.
A count of steps is not a time.
A step of the invitee, for example, would make the embargo longer in steps, but not in time.
A chance value would need a rate for each step, and the principle of indifference does not give rates.

One part of this preference is an order of events.
An embargo that ends on its own terms before a vendor's fix is ready is too short.
The desideratum $\evF_i \prec \evExOwn$ already measures that order, and it has a chance value.

---

## Recommendation for case advice

The table gives the recommendation for each path preference.

| Path preference | Chance value | A goal of case advice |
|---|---|---|
| Answered Invites | 2/3 for each counted Invite | Yes, one for each counted Invite, for its invitee |
| Few revisions | An expected count | No |
| Short embargo | None | No |
| Validation accuracy | Not studied | Not studied |

The spike first made this recommendation for the band design of [ADR-0200](../../adr/archived/0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md), as a scope for each participant.
[ADR-0235](../../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md) replaces that design, so the recommendation is now a goal for each Invite.

### Answered Invites become a goal for each invitee

Case advice gives each embargo Invite one goal of its invitee, a reporter and a coordinator included: the answer comes before the Invite's timeout (#7043).
The goal works like a desideratum:

- An answer makes the goal met.
- A timeout at the deadline makes the goal broken.
- An end that leaves the Invite uncounted makes the goal no longer apply: its embargo is rejected, canceled, replaced or ended before an answer, or the case's close times it out before its deadline.
- While the Invite is open, the goal is in play, with the likelihood 2/3: a toss-up.

The likelihood is 2/3 from every point of the case, for the reason above.
Thus an option that leaves the Invite open marks the goal =.
Each Invite ends once, by its first answer or timeout, so a late answer does not re-open the goal.

An accept and a reject are both answers, so each one meets the goal.
This goal does not choose between them.
Case advice takes an accept as given to advance the embargo goals as well, so for the invitee an accept ranks above a reject, and a reject above leaving the Invite open ([Case Advice](case_advice.md)).

The ratio of Invites answered, for each participant, stays the summary of these goals.
Which answer is better is a question for [case advice](case_advice.md), which judges each answer by what it does to the embargo.
Issue [#7043](https://github.com/CERTCC/Vultron/issues/7043) tracks the amendment of ADR-0235 that adds this goal.

### Few revisions do not become a goal

The revision count has a chance value, but it is not a good goal, for three reasons:

- The count has no upper limit, so it is not a term that holds or fails. The weight $1 - f_d$ of ADR-0182 does not apply to it.
- A lower count is not always better. A case can need a revision to give a vendor whose fix is not ready yet more time (VP-14-009).
- The count belongs to the case, and a goal of case advice concerns one vendor, every vendor, or one invitee.

The chance value is still useful as context.
A reader can compare the observed count of a case with the count that chance gives.

### A short embargo does not become a goal

The embargo-duration ratio has no chance value, so it cannot be a goal of case advice.
Its order part is $\evF_i \prec \evExOwn$, which is already a goal of case advice for each vendor.

---

## In a two-party case

A two-party case has one reporter and one vendor.
The seated invitee of the spike is that reporter.
Thus the reporter's answered-Invite goal has the chance value 2/3, as in a larger case.
The revision count and its chance value do not change.

---

## Further reading

- [Embargo](embargo_desiderata.md#path-preferences) — the measure of each path preference about embargoes, as a count, a ratio or a mark from the event history.
- [Case Advice](case_advice.md) — the goal-by-goal comparison that the answered-Invite goal joins.
- [Judging a Case Against Chance](judging_against_chance.md) — the one-vendor model and the chance values of the desiderata.
- [A Random Walk through CVD States](random_walk.md) — the principle of indifference and the walk.
