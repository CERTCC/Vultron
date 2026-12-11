---
stakeholder_type: [process-researcher]
level: 500
page_type: explanation
subject: neutral
description: >
  How case advice judges each open option desideratum by desideratum: the state, likelihood zone and move mark of each desideratum, how options are compared, what has to go right, whose options a view lists, whom each desideratum protects, and the hindsight marks.
---

# Case Advice

{% include-markdown "../../includes/not_normative.md" %}

Case advice says what the participants of a Coordinated Vulnerability Disclosure (CVD) case could do next, from one point in the case's history.
It judges each open option on each desideratum of the case, one desideratum at a time.
It informs the person who decides, and it never decides or acts.
The page is for people who study the CVD process, and no part of it is normative.
[ADR-0235](../../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md) records the decision that this page explains.

Read these pages first:

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) defines a desideratum and lists the catalog.
- [Judging a Case Against Chance](judging_against_chance.md) gives the chance model and the [desideratum status](judging_against_chance.md#desideratum-status) that this page uses.

The case shadow tool shows case advice for a real case.
[Run the Case Shadow](../../howto/run_the_case_shadow.md) tells you how to start the tool and read its page.

---

## The goal of the advice

The goal of CVD is not only to do better than chance.
The goal is the best outcome that is still possible from where the case stands.
The best outcome is a future in which every desideratum that is still open ends up met.

To judge an option against that goal, an analyst needs to see three things for each desideratum:

- whether the option meets it now, breaks it, or leaves it open;
- how much has to go right for an open desideratum to be met, and who controls it;
- whether the option takes nothing away from anyone.

One number for each option cannot show these things.
So case advice gives each option a reading for each desideratum, and it compares options by those readings.

An **open option** is a step that a participant chooses in the case's joint model.
An event that no participant chooses, such as a public exploit, is not an open option.
Publishing a mitigation and publishing a detection are open options: each causes its own published fact, and the fact that it is available in the same step when it was not, and neither makes the case public ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md)).
Once a mitigation is published, a later publication of a mitigation changes no state, so it is no longer an open option; the same holds for a detection.
The other defensive facts are not open options: a mitigation or a detection that becomes available only to the participants, and a published fix, which a public patch makes once a fix is ready and the public is aware.
A participant's answer to an embargo Invite that it has not answered is also an open option: it can agree or decline.
The answer changes a desideratum only through the embargo.
The CASE_MANAGER does not start an embargo that the Case Owner declined, so the Case Owner's answer to a proposal changes the chance that the embargo starts.
Any other participant's answer moves nothing in the joint model.
An agreement still binds the participant not to publish, and an embargo makes publication less likely ([ADR-0240](../../adr/0240-an-authored-rule-asserts-a-goal-whose-premise-the-chance-model-leaves-out-and-is-not-checked-on-it.md)).
So every agreement is taken as given to improve the odds of the embargo before public awareness and of the fix deployed before it, and the advice shows the premise in full words.
A decline binds no one, so an agreement beats a decline; both meet the goal of the Invite they answer (below).
The desiderata are the whole catalog: each vendor's desiderata of every theme, with each group of equivalent desiderata counted once.
The contested $\evV_i \prec \evF_j$ is outside every scope ([Handling and Completion](handling_and_completion.md)).

The case's goals also hold one order goal for each embargo Invite, for its invitee, a reporter and a coordinator included: the answer comes before the Invite's timeout.
An answer, agree or decline, meets it, and a timeout at the RSVP deadline breaks it.
It no longer applies when the Invite ends uncounted: its embargo is rejected, canceled, replaced or ended before an answer, or the case's close times it out before its deadline.
While the Invite is open, the goal is in play with the likelihood 2/3, a toss-up, from every point of the case ([Chance Values for Path Preferences](path_preference_chance.md#answered-invites-become-a-goal-for-each-invitee)).
So both answers meet the goal, the agreement also advances the embargo goals, and for the invitee an agreement ranks above a decline, and a decline above leaving the Invite open.
Thus a decline by a participant other than the Case Owner is a no-harm option: it meets its own Invite goal and moves nothing else.
An option that ends a proposal before its Invites are answered, such as its rejection, makes each open Invite goal of it no longer apply.
That is no harm, but [the comparison](#comparing-options-goal-by-goal) ranks "no longer applies" equal to "broken", so on each of those goals the option ranks below an option that leaves the Invite open.

---

## The state of a desideratum after an option

After each option, each desideratum has one of six states.
These are the six statuses that the measures give a case's history ([Desideratum status](judging_against_chance.md#desideratum-status)).
The state after an option is that status, read at the point where the case stands, with the option added.

- **Met**: its first event has happened before its second, so nothing later can break it.
  An option that causes the first event locks the desideratum in.
- **Broken**: its second event came first, so no future can meet it.
  A desideratum that neither event has settled is broken too when some future still enters its scope and no future meets it.
- **No longer applies**: neither event has settled it, and the case's path has left it without a case to answer.
  For example, $\evF_i \prec \evExOwn$ no longer applies once the vul is public, because no embargo can then end on its own terms.
  It is neither met nor broken, and the advice does not count it as a loss.
- **In play**: it is not met and not broken, and some future of the case can still meet it.
- **Unknown**: it orders an event that the case's source cannot observe, so nothing can say whether that event happened.
- **Not scored**: the vendor's case stands in no state of the desideratum's chance model.

---

## Likelihood zones and move marks

An in-play desideratum also gets a likelihood, a zone and a mark.

The **likelihood** is the chance that the desideratum ends up met after the option.
It comes from the chance model of [ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md), in which every allowed next step is equally likely.
The allowed steps include the acts of every participant and the events that no participant chooses.
The likelihood is taken only over the futures that enter the desideratum's scope.

The **likelihood zone** puts the likelihood in one of three ordered labels:

- **likely**: more than 2/3;
- **toss-up**: from 1/3 to 2/3, with both ends included;
- **unlikely**: less than 1/3.

The **chance value** of a desideratum is its likelihood if chance takes the next step from where the case stands.
The **move mark** compares the likelihood after the option with the chance value:

- `=` when the two are exactly equal;
- `+` or `−` for any other rise or fall, however small;
- `++` for a rise from unlikely to likely, and `−−` for a fall from likely to unlikely.

The zones and the marks are labels, not numbers.
The advice never averages them, adds them, or weights them.
The chance model is provisional, so coarse zones keep the advice from depending on small differences in its numbers.
The exact likelihoods are exact fractions, and the tool shows them only when you ask for them.

---

## What an option does to a desideratum

An option can make one of four changes to a desideratum, or none:

- **Meets**: the option makes the desideratum met, for good.
- **Improves odds**: the option puts an in-play desideratum in a higher zone than the zone of its chance value, toward met.
- **Raises risk**: the option puts an in-play desideratum in a lower zone than the zone of its chance value, toward broken.
- **Breaks**: the option makes the desideratum broken, for good.

Meets and breaks are final.
A later step can undo improved odds or raised risk.
A rise or fall inside one zone is not a change: it shows only as its `+` or `−` mark.

An option **gains** on the desiderata that it meets or improves the odds of.
It **gives up** the desiderata that it breaks or raises the risk to.

---

## Comparing options goal by goal

The advice compares two options one desideratum at a time.
The order of the states, from best to worst, is:

1. met;
2. in play and likely;
3. in play and toss-up;
4. in play and unlikely;
5. broken, and no longer applies, which are equal.

An unknown or not-scored desideratum shows with its state, but it is left out of every comparison.
So an option does not look better or worse because of an event that nobody can see.

Option X **beats** option Y when X is at least as good as Y on every desideratum and better on at least one.
When each of two options is better on some desideratum, neither beats the other.
The two options are then a **trade-off**, and the advice shows what each one gives up.
The advice never resolves a trade-off in silence: the person who decides does that.

The order puts "met" above every in-play zone.
So a desideratum that an option meets now is worth more than one that is only still possible.
The advice prefers an option that keeps good outcomes possible over one that closes them, but it never hides what the first option leaves at risk.

---

## The groups of options

The advice shows the open options in four groups, in this order:

1. **No harm**: options that no listed option beats, which meet or improve the odds of at least one desideratum, break none, and raise the risk to none.
2. **Trade-offs**: every other option that no listed option beats and that is not neutral.
   Most of these gain on some desiderata and give up others.
3. **Neutral**: **neutral options**, which no listed option beats and which leave every desideratum in its state and zone.
   A neutral option changes nothing that the advice judges, but it still changes the case.
   Its marks inside a zone still show, and it is not a no-harm option.
4. **Beaten**: options that another listed option beats.
   Each one names every option that beats it, and the desiderata on which that option does better.

The advice compares only the options that the view lists ([Whose options a view lists](#whose-options-a-view-lists)).
In the whole-case view, that is every open option.

The no-harm test reads zones, as the comparison does.
A rise or fall inside a zone is neither a gain nor a harm.

For each option, the advice lists what the option gives up: first what it breaks, then what it raises the risk to.
Then it gives one row for each desideratum: the state, and for an in-play desideratum its zone, its mark, and its change.
The rows start with the best state.

---

## What has to go right

For each desideratum that an option leaves in play, the advice lists the events still needed.
Each event names who controls it:

- the participant in view, when the view lists one participant's options ([Whose options a view lists](#whose-options-a-view-lists));
- another participant;
- nobody, for an event that no participant chooses, such as a public exploit.

Where another participant must act, the advice adds an entry of the form "ask that participant to take that action".
The entry names the action and its stakes: the desiderata that the action would meet or improve the odds of, and for whom.
An ask has no score of its own.

An option that works only when much has to go right shows it in two ways.
Its desiderata stay unlikely, and its list of what has to go right names who must act.

---

## An example: four vendors now, or all five later

This example is based on the one in ADR-0235.
A case has five vendors and an active embargo.
Four vendors have a fix ready and deployed, and vendor 5 has no fix yet.
Nobody has published the vul or an exploit.

**Publish now** makes the public aware of the vul.

- It meets $\evP \prec \evX$ and $\evP \prec \evA$ for every vendor, so the public gets its warning before any exploit or attack.
- It breaks vendor 5's $\evF_i \prec \evP$ and $\evD_i \prec \evP$, so vendor 5's users get no fix before the public knows.
- It ends the embargo early, so it breaks $\evExOwn \prec \evP$ for every vendor.
- Vendor 5's $\evF_i \prec \evExOwn$ no longer applies, because no embargo can now end on its own terms.

**Hold out for all five** is not one step.
It is the choice not to publish while vendor 5 works on its fix: the coordinator keeps or extends the embargo, and vendor 5 makes its fix ready.
An option that keeps the embargo, such as an extension, breaks nothing now.

- It keeps vendor 5's fix before public awareness in play.
- It also keeps the public's warning before an exploit in play.
- Both stay possible only if vendor 5 makes its fix ready and nothing leaks first.

Neither publication nor an extension beats the other.
Publication is better on the warning desiderata, which it meets, and the extension is better on vendor 5's fix desiderata and on $\evExOwn \prec \evP$, which it keeps in play.
So the advice shows publication as a trade-off, with what it gives up.
After an extension, the list of what has to go right names vendor 5's fix as an event that only vendor 5 controls.
The coordinator's view also shows an ask entry such as "Ask Vendor 5 to take that action: Fix Ready (Vendor 5).  At stake: Fix Ready before Public Awareness (Vendor 5); …".
The tool names each participant by its display name.
A sum over the vendors would hide the loss of publication inside a large gain, and it could not show what holding out leaves at risk.

The chance model has no clock, so an extension changes no likelihood and gains on nothing ([#6893](https://github.com/CERTCC/Vultron/issues/6893){:target="_blank"}).
So the advice shows the extension after publication.
In the coordinator's view, no listed option beats the extension, so it is a neutral option.
In the whole-case view, the option in which vendor 5 makes its fix ready beats the extension, because that option gains on vendor 5's desiderata and the extension gains on nothing.
In a case with a vendor that is not yet aware, a notice to that vendor beats the extension too.
[Goal-by-Goal Advice Against the Pathology Cases](../../research/goal_by_goal_pathologies.md#what-the-comparison-fails) records this as a known failure of the comparison.

---

## Whose options a view lists

One picker sets whose options the advice lists.
It offers the whole case, and each participant of the case.

Every view judges the options on the whole case's desiderata.
The picker changes only which options are listed, never which desiderata judge them.
So the advice shows what is good for the case, and a participant's view shows how that participant can contribute to the good of the case.

- **The whole case** lists every open option.
  It is for a person who monitors the case and decides whether to intervene, or who reviews the case later to see who did what and when.
  Its list of what has to go right is sorted by who must act, and it has no ask entries.
- **A participant** lists only the options that the participant controls.
  Its list of what has to go right says whether each event is up to this participant, another participant, or nobody.
  It adds an ask entry where another participant must act.

For example, vendors A and B have their fix ready, and vendor C does not.
Vendor C's view lists "create the fix", and the views of vendors A and B do not.
The whole-case view shows that vendor C can create a fix.

A vendor is named by its participant.
The coordinator is named by each participant with the Case Owner or Case Manager role.

---

## Whom each desideratum protects

Each desideratum records whom it concerns.

- A desideratum about one vendor concerns that vendor, such as vendor 5's $\evF_i \prec \evP$.
  It protects that vendor's users.
- A desideratum of only shared events concerns every vendor, such as $\evP \prec \evX$ or an embargo desideratum.
  The shared events are public awareness, a public exploit, attacks, and the embargo.
  It protects every vendor's users.

So grouping the case's desiderata by whom they concern also groups them by who is protected.
The column "For" on each row gives that group: one vendor, the vendors that share a reading, or every vendor.
For the goal of an embargo Invite, it names the invitee.

Two kinds of desideratum protect users indirectly.
Neither $\evAc_i \prec \evF_i$ nor $\evF_i \prec \evExOwn$ names an exposure event.
$\evAc_i \prec \evF_i$ orders two steps of a vendor's own work, and $\evF_i \prec \evExOwn$ puts a vendor's fix before the end of the embargo that protects it.
Each one is about one vendor, and it protects that vendor's users through that vendor's fix.

No desideratum protects the reporter.
The goal of an embargo Invite concerns its invitee, a reporter or a coordinator included, and it is about that participant's own conduct: its answer before the Invite's deadline.
The grouping never weights one vendor's users above another's.
[Whom does a desideratum protect?](open_questions.md#whom-does-a-desideratum-protect) says when a separate grouping by who is protected would be added.

### A shared desideratum in many vendors

Each vendor's copy of a shared desideratum is read on that vendor's own view of the case, so the copies can differ.
A view shows a shared desideratum in one row for each reading among the vendors' copies.
When every vendor reads it alike, the view shows one row, for every vendor.
Otherwise each row says how many vendors share its reading and names them, the first five and how many more.
So a case with many vendors reads as "73 vendors see this as good, 23 see it as bad", not as one row for each vendor.
The rows come best reading first.

---

## Every report is held to validation and acceptance

Four desiderata are about how a vendor handles its report: $\evVa_i \prec \evP$, $\evAc_i \prec \evP$, $\evAc_i \prec \evX$ and $\evAc_i \prec \evA$.
Case advice judges them for every vendor, whether or not the vendor's report reaches Valid.

So an option that closes a report as invalid breaks these desiderata, and the advice shows the loss.
The loss is real signal: it shows that the process let an invalid report enter.
[Scope](what_makes_a_case_go_well.md#scope) gives the reason in full.

---

## Why there is no single case score

One number could order every option.
But the spike of issue [#6450](https://github.com/CERTCC/Vultron/issues/6450){:target="_blank"} showed that each way to combine the vendors into one number advises against the case in some pathology case.
So case advice adds no desiderata together, and it adds no vendors together.
It uses no weights between desiderata and no weights between vendors.

The weight $1 - f_d$ of a [case score](judging_against_chance.md#the-weight-of-a-desideratum) says how rare a desideratum is by chance, not how much it matters.
So case advice does not use it.
A CVD case is a cooperative game: an option that serves one participant and harms another is a trade-off, not a gain.

Earlier designs put each option in a band by one summed shift from chance ([ADR-0200](../../adr/archived/0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md)), and compared action rules with rules generated from those bands ([ADR-0216](../../adr/archived/0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md)).
ADR-0235 supersedes both.
[Option Bands Against Pathology Cases](../../research/option_bands.md) keeps the spike record as history.
[Goal-by-Goal Advice Against the Pathology Cases](../../research/goal_by_goal_pathologies.md) gives the results of the same cases under the comparison on this page.

---

## Hindsight marks

A hindsight mark grades a step of the case by the options that were open just before it.
The case shadow tool gives each line of the case narrative one mark.

The step is **not beaten** when no open option beat it.
It is **beaten** when an open option beat it, and the mark names each such option, with that option's change on each desideratum on which it does better.
The comparison is the one on this page, over every desideratum of the case and every open option of the case's joint model.
A participant's own answer to an open embargo Invite is graded in the same way, against the options open before it.
The first published mitigation or detection that the case records is graded in the same way, as the option that publishes it.
The grade names the publisher that the reference states, not the participant that offered the reference.
Publishing it never makes the case public.
A later publication of the same kind records no new fact, so it changes no state and its line is neutral.

Every beaten or not-beaten mark says what the step gained and what it lost, each desideratum with its change:

- **gained**: the desiderata that the step met or improved the odds of;
- **lost**: the desiderata that the step broke or raised the risk to.

A step that gained something and lost something is a **trade**.
Its mark answers the question "what was traded?": it names what the step traded for what.
A change inside one zone is neither a gain nor a loss, so it is in neither list.
A desideratum that no longer applies after the step is not a loss either.

Some lines grade no option:

- **Bad** marks a participant's own deliberate publication while an embargo it had agreed to was in force ([ADR-0236](../../adr/0236-a-public-state-basis-states-whether-it-was-made-public-on-purpose-and-a-publishers-own-deliberate-publication-is-graded-as-its-choice.md)).
- **Chance** marks an event that no participant of the case chooses under an embargo it agreed to: an exploit made public, attacks observed, or the public becoming aware of the vul.
  A publication that its publisher states it made on purpose is also chance when the publisher had not agreed to the embargo in force.
  With no embargo in force, such a publication is graded by the publisher's own options only: one that no open option of the publisher makes is not graded.
  Public awareness with or after a public exploit is chance, whatever any participant states.
  Public awareness after an embargo that ended on its own terms, with no exploit public before it, is graded as a participant's publication.
- **Not graded** marks a change that the advice does not grade, and it gives the reason, such as a change to a participant's embargo consent alone that is not that participant's own answer to an open Invite, or a mitigation made available only to the participants.
- **Neutral** marks a line whose entry changes no state, such as a note, or an option that keeps every state.

[Run the Case Shadow](../../howto/run_the_case_shadow.md) lists every mark that the tool shows.

---

## One list of next actions

The case shadow tool shows, for each participant, one list of what it could do next.
The list holds the options that the participant's state machines allow it, then the good practices that apply to it.
Publishing a mitigation and publishing a detection are on the list of each participant with the Case Owner or Case Manager role, as the goal-by-goal advice offers them to the coordinator, until the case has published that fact.
A good practice is an action that changes no state that the chance model holds, such as monitoring for attacks.
A good practice never removes an option from the list.
An option can show a desideratum that an authored rule takes as given, with its premise in full words ([A desideratum taken as given](expectations_and_good_practices.md#a-desideratum-taken-as-given)).

An authored action rule for an action that changes a state is not a second list.
It is an expectation: a test that its option meets or improves the odds of the desiderata it names.
[Expectations and Good Practices](expectations_and_good_practices.md) explains both kinds.

!!! info "In the reference implementation"

    The comparison is in `vultron/measure/advice/judgment.py`, who controls each needed event is in `vultron/measure/advice/needed.py`, and the zones and marks are in `vultron/measure/advice/goals.py`.
    The hindsight marks are in `vultron/measure/advice/hindsight/`.
    The page of the case shadow tool lays out the advice in `vultron/shadow/dashboard/view/goal_advice/` and judges nothing of its own.

---

## Limits

- The likelihoods treat every participant as random, so they are pessimistic about a participant that does its part.
- Two likelihoods in the same zone compare as equal, so the comparison does not see a rise from 0.4 to 0.6.
  The move marks still show it.
- With many vendors, most options are trade-offs, so the options that no option beats can be many.
- The chance model cannot see that an active embargo protects anything ([#6492](https://github.com/CERTCC/Vultron/issues/6492){:target="_blank"}), and it has no clock, so an embargo extension changes no likelihood ([#6893](https://github.com/CERTCC/Vultron/issues/6893){:target="_blank"}).
  [Can a Chance Model See an Embargo's Protection?](embargo_protection_chance.md) gives the reasons.
- A participant with no vendor path, such as a reporter, has only the goals of its embargo Invites: no other path preference of Epic [#6461](https://github.com/CERTCC/Vultron/issues/6461){:target="_blank"} is yet a goal of case advice.
- The case does not record which vendor depends on which, so the advice cannot yet suggest that a vendor ask an upstream vendor for its fix ([#7116](https://github.com/CERTCC/Vultron/issues/7116){:target="_blank"}).

---

## In a two-party case

A two-party case has one reporter and one vendor.
Case advice works in the same way, with fewer rows and fewer trade-offs.

- Every desideratum concerns the one vendor, so each shared desideratum has one copy and one row.
- A trade-off can still occur between two desiderata of the one vendor.
- The whole-case view and the vendor's view list almost the same options, because the vendor controls most of them.

---

## Further reading

- [Judging a Case Against Chance](judging_against_chance.md) — the chance model, the chance baseline of each desideratum, and the desideratum status.
- [Expectations and Good Practices](expectations_and_good_practices.md) — how an action rule becomes an expectation or a good practice, and how expectations are checked.
- [Run the Case Shadow](../../howto/run_the_case_shadow.md) — how to read case advice and the hindsight marks for a real case.
- [Goal-by-Goal Advice Against the Pathology Cases](../../research/goal_by_goal_pathologies.md) — how the comparison does on the pathology cases.
- [Open Questions](open_questions.md) — what the measures still leave open.
