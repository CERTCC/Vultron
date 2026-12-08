---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  How a case is compared with chance: the indifference walk, each desideratum's chance baseline and weight, the desiderata that imply each other, and the scores of a case in progress and of many vendors.
---

# Judging a Case Against Chance

{% include-markdown "../../includes/not_normative.md" %}

This page explains how the measures judge a Coordinated Vulnerability Disclosure (CVD) case against chance.
It gives the chance model, the chance baseline and the weight of each desideratum, and the desiderata that imply each other.
It then shows how a case that is still in progress is scored, and how a case with many vendors is summarized.
The page is for people who study the CVD process, and no part of it is normative.

The page uses the desiderata and themes of [What Makes a Case Go Well](what_makes_a_case_go_well.md), and the events of [What a Case Records](what_a_case_records.md):

{% include-markdown "./_case_events.md" %}

---

## Chance as a baseline

A desideratum that a case meets can show skill, or only luck.
To tell them apart, the measures need a model of a case that no one coordinates.
No one can observe such a case, so the 2021 report took the model from the principle of indifference: with no evidence for one event over another, each event that can come next is equally likely.

The model is a random walk over the states of a case.
At each state, each event that the model permits next has the same probability.
The measures apply the same walk to the larger models of the process, where whether the principle is justified is still open ([How far indifference is justified](#how-far-indifference-is-justified)).
The walk obeys every rule that the protocol enforces, so it never reaches a state that a conforming case cannot reach.
A preference that the protocol states only as a SHOULD does not constrain the walk, because the desiderata measure exactly those preferences.
[A Random Walk through CVD States](random_walk.md) gives the walk of the 2021 report over the six-event model, as the report wrote it.

The walk is solved exactly, as an absorbing Markov chain, and not by simulation.

---

## The chance baseline of a desideratum

The **chance baseline** $f_d$ of a desideratum $d$ is the probability that the walk's history meets $d$.
A desideratum with a low baseline is rare by chance, so a case that meets it shows more skill than a case that meets a common one.

Rarity is not desirability.
The baseline says how hard a desideratum is to meet by chance, not how much it matters.
The 2021 report ordered its twelve desiderata by their baselines, and that order is a partial order by rarity, not a ranking of what a case should want most.
The report left three pairs of its twelve without a preference, and [Which desiderata matter more?](open_questions.md#which-desiderata-matter-more) keeps them open.

---

## Where each desideratum's chance comes from

Each desideratum takes its baseline from the smallest model that holds its events ([ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md)).
A walk over a whole case with all of its participants would grow combinatorially with the number of participants, and its baselines would change with that number.
A smaller model gives one table that serves every case.

Today the code takes the baselines from three models:

| Model | Holds | Desiderata |
|---|---|---|
| Six-event case state | The six events of the 2021 report, one of each | The twelve desiderata of the 2021 report |
| One vendor | One vendor's Report Management (RM) state and fix path, the case's public awareness, exploit and attack events, and the embargo | Every other desideratum that names at most one vendor |
| Two vendors | Two vendors, with the same shared events and embargo | $\evV_i \prec \evF_j$ |

The one-vendor and two-vendor walks obey these rules:

- The RM, Case State (CS), and Embargo Management (EM) transition tables.
- Vendor awareness and report receipt are one event ([Vendor Notification](../process_models/model_interactions/rm_em_cs.md#vendor-notification)).
- A fix is ready only after the vendor's report is Accepted, Deferred, or Closed (CSB-18-001).
- No embargo is active beside public awareness or a public exploit (CSB-18-002, CSB-18-003), nor, by this codebase's stricter rule, beside observed attacks (CSB-18-004).
  Thus each of these events ends an active embargo in the same step, as $\evExThreat$.
- Each of these events also cancels a pending embargo proposal (EMB-16-001), and after any of them no new embargo is proposed.
- An embargo that ends without a threat signal ends either on its own terms or otherwise, with the same probability.

The models do not hold embargo consent or joining, because no desideratum names those events.
[Chance Values for Path Preferences](path_preference_chance.md) adds them for the path preferences, and the extension changes no baseline on this page.

The twelve desiderata of the 2021 report are scored on a vendor's case-state sequence, through the histories that the sequence can still become.
Every other desideratum is scored on the vendor's one-vendor walk.
So the completions that a desideratum is judged over ([Scoring a case in progress](#scoring-a-case-in-progress)) come from its model too: for the twelve, the histories that the vendor's case-state sequence can still become, and for every other desideratum, the ends that the vendor's one-vendor walk can still reach.
The two models can give the same ordering different baselines, as the rows of $\evF \prec \evP$ and $\evF_i \prec \evP$ in [Every baseline](#every-baseline) show.
A vendor's score counts that ordering once, as $\evF \prec \evP$ with the six-event baseline.

### How far indifference is justified

The 2021 model was built on a simplified set of assumptions about the process.
At that level, the principle of indifference suits it: with six events, treating each allowed next event as equally likely is a fair picture of a case that no one coordinates.

The one-vendor and two-vendor walks apply the same indifference to many more options at each step.
They already obey every rule that the protocol enforces, so an order that the protocol forbids gets chance zero.
What is open is whether every allowed next event is equally likely.
Causes can change how likely an allowed event is without ruling it out, so fewer events may happen at random than a walk of equal chances assumes.

[ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md) weighed other chance models and chose equal chances among allowed events.
It chose them because their baselines are exact, fixed and independent of how many participants a case has.
The alternatives would have broken comparability with the twelve, and weighting events by frequency needs a corpus of cases that the project does not have.
Whether equal chances are realistic for a model with this many options is unsettled, and no one has yet shown that they are justified there.
[How likely is each transition?](open_questions.md#how-likely-is-each-transition) states the objection, for the twelve and for every other desideratum.
Thus the baselines from the larger models are provisional, not settled.

The twelve desiderata of the 2021 report stay on the 2021 model until that reasoning is done.
That is a property of the models' assumptions, not a class apart for the twelve: each of the twelve is a row of the one catalog and counts like every other desideratum.

The larger model grew out of the 2021 model, so we expect it to agree with the 2021 model in the large and to refine its details.
On that expectation, $\evD \prec \evP$ stays among the hardest desiderata to meet.
It is an expectation, not a result.
[Equivalence and implication](#equivalence-and-implication) gives the frequency of $\evD \prec \evP$ in the one-vendor model beside the desiderata it implies, but those frequencies come from the provisional walk.

### Every baseline

The table below gives every desideratum's baseline in its own model, by theme.
The column "Exact" gives the baseline as a fraction when the fraction is short.

```python exec="true" idprefix=""
from vultron.measure.baselines.render import baseline_table

print(baseline_table())
```

The baseline of $\evV_i \prec \evF_j$ is near 1.
By chance, a second vendor seldom has a fix ready before the first vendor learns of the vul.
Thus a case can show skill on this desideratum only by a small margin, and a case that fails it is notable.

---

## The weight of a desideratum

A met desideratum adds its **weight** $1 - f_d$ to a score.
A rare desideratum adds nearly 1, and a common one adds little.
A desideratum that chance always meets would add 0.
The weight is at most 1, so a desideratum that is very rare by chance still adds a bounded amount.

A history's score is the sum of the weights of the desiderata that it meets.
Over the twelve desiderata of the 2021 report, the history $(\evV, \evF, \evD, \evP, \evX, \evA)$ meets all twelve and scores about 7.37, and a history that meets none scores 0.
The 2021 report ranked its histories by another sum, of $-\log(f_d)$, which [Reasoning over Possible Histories](reasoning_over_histories.md) gives as the report wrote it.
That term grows without bound as $f_d$ nears 0, while $1 - f_d$ never passes 1.
No measure on these pages scores with that sum.

---

## Equivalence and implication

The desiderata are not independent.
A desideratum implies another when every history that meets the first also meets the second.
Most implications follow from the [events that require other events](what_makes_a_case_go_well.md#events-that-require-other-events).
For example, $\evAc_i \prec \evP$ implies $\evV_i \prec \evP$, because a vendor cannot accept a report that it has not received.

A stronger desideratum holds less often by chance than a weaker one that it implies, so it has the larger weight.
Thus a score that adds both gives the stronger one more credit, which is the intent.
But when the two have nearly the same baseline, the score counts nearly the same skill two times.

The table below lists each pair in which one desideratum implies another in the one-vendor model.
Any desideratum that the one-vendor model can state may be either side of a pair, whichever model its own baseline comes from.
The walk finds each pair by a search of the model, not by an argument.
The table leaves out a pair in which the weaker desideratum always holds, or never holds, within the scope of the pair.

The table gives the frequency of each desideratum of the pair in the one-vendor model, among histories in the scope of both desiderata.
Thus these frequencies can differ from the baselines above, when the two desiderata have different scopes or different models.
The column "Share" is the ratio of the two frequencies.
It gives the chance that a history that meets the weaker desideratum also meets the stronger desideratum.
The table flags a pair whose share is 90% or more as counting the same skill twice.

```python exec="true" idprefix=""
from vultron.measure.baselines.render import implication_table

print(implication_table())
```

The flagged pairs are equivalent: each desideratum of the pair implies the other.
No embargo is active beside $\evP$, $\evX$, or $\evA$.
Thus an embargo can start only before all three events, and it can end on its own terms only before all three events.
So $\evE \prec \evP$, $\evE \prec \evX$, and $\evE \prec \evA$ are one desideratum, and the three $\evExOwn$ desiderata are one desideratum.
A score counts each group once.
$\evF \prec \evP$ and $\evF_i \prec \evP$ order the same two events, so a score counts them once too.

In the model, $\evExOwn \prec \evP$ holds whenever $\evExOwn$ occurs.
Thus $\evF_i \prec \evExOwn$ alone implies $\evF_i \prec \evP$.

---

## Scoring a case in progress

A real case is almost always still in progress: some of its events have not happened yet.
The measures score such a case through the histories it can still become ([ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md)).

!!! note "Scoring a prefix through its completions"

    A *completion* of a case is a complete history that starts with what the case has recorded so far.
    Every valid case has at least one completion.
    Each completion is weighted by the probability that the walk reaches it from where the case stands, so the weights of a case's completions sum to 1.
    The case then reports three scores:

    - The **expected score** is the weighted mean of the completions' scores.
      It is what the case would score if every remaining event happened by chance.
    - The **best score** is the highest score of any completion.
      It is the most the case can still reach.
    - The **worst score** is the lowest score of any completion.
      It is the least the case can still fall to.

    A complete history is its own only completion, so its expected, best and worst scores are all equal to its score.

!!! example "A case in which the vendor has a fix ready"

    The vendor is aware and a fix is ready, but nothing else has happened: the case so far is $(\evV, \evF)$.
    Over the twelve desiderata of the 2021 report, it has 18 completions.
    Its worst score is about 3.43, its best about 7.37, and its expected score about 5.30.
    Once the fix is also deployed, $(\evV, \evF, \evD)$ has 5 completions, and the range narrows to 6.04 through 7.37, with an expected score of 6.76.

The range between the worst and the best score shows how much the outcome of the case is still open.
It shrinks as events happen, and it closes when the history is complete.
The expected score is a forecast under the chance baseline, not a prediction of what the participants will do.

A desideratum whose scope the case never enters counts as met.
A report that is never validated does not lose the desiderata for valid reports, because not taking a path that needs a desideratum is not failing it.

A sequence that cannot start a valid history gets no score.
It is refused, with the reason the check gives, such as a fix ready before the vendor is aware.
A case whose ledger has holes never reaches the scorer: the [event history](../../adr/0174-cvd-measures-read-a-case-ledger-through-a-read-only-event-history.md) refuses it, so a scored case is incomplete only because its remaining events have not happened yet.

### Desideratum status

For each vendor, the measures mark each desideratum of the vendor's scope with a status.

| Status | Meaning |
|---|---|
| Met | Every completion that the case can still reach meets the desideratum, or never enters its scope |
| Broken | No completion that the case can still reach meets it |
| Open | Some completions meet it and some do not |
| Unknown | It orders an event that the case's source cannot observe, so the record cannot say whether that event happened |
| Not scored | The vendor's case stands in no state of the desideratum's chance model |

The completions are those of the desideratum's own chance model ([Where each desideratum's chance comes from](#where-each-desideratums-chance-comes-from)).

### The end part and the embargo part

A vendor's score has two parts.
The **end part** holds the desiderata of every theme but Embargo.
The **embargo part** holds the desiderata of the Embargo theme.
Each part has an expected, a best, and a worst score, and the vendor's total adds up the two parts.

Two desiderata are in neither part.
$\evF_i \prec \evP$ asks the same order as $\evF \prec \evP$, which the end part already counts.
$\evV_i \prec \evF_j$ is contested ([Handling and Completion](handling_and_completion.md)).

Each walk reads one vendor and the case's events, so the measures never combine the events of two vendors.
When a score adds up more than one walk, its best and worst scores are bounds, not scores that a completion reaches, because the walks share the events of the case.

---

## Many vendors

The measures score a multi-party case one vendor at a time.
Each vendor's score uses that vendor's own events and the case's shared events, against the baseline of a case with one vendor.
No score for the whole case is built, because no rule yet says which vendor's events stand for the case.

The vendors' scores are not independent.
Public awareness, a public exploit, and attacks happen once for the case, and every vendor's score holds each of those events that has happened.
So the scores do not form a statistical sample, and a variance or standard deviation across them would describe a sampling distribution that the case does not have.

For each of the expected, best, and worst totals, the case reports the unweighted median across its vendors and the spread.
The spread is the highest vendor's score minus the lowest vendor's score.
It shows how evenly the case served its vendors: a spread of zero means that every vendor got the same score.
The spread measures evenness across vendors, not across users.
A vendor with few users counts as much as a vendor with many, and [Is the multi-party measure fair?](open_questions.md#is-the-multi-party-measure-fair) shows how that can mislead.

A vendor whose state the joint model has no place for has no total.
Then the case has no median and no spread, because a median over the other vendors would look like a median over all of them.

A participant with no vendor path, such as a deployer that does not hold the Vendor role, is out of scope.
The case-state model has no state for a fix path that the participant does not have, so that participant has nothing to score.
The summary lists every participant that has nothing to score, with the reason: no vendor awareness, no case-state events of its own, or events that do not form a valid case history.

!!! info "In the reference implementation"

    The measure layer scores each vendor's case-state sequence through its completions (`vultron/measure/scoring/`), and its one-vendor walk from where the case stands.
    The standing record puts these results together for one case at its last entry (`vultron/measure/standing/`).
    It gives each participant's report-management state, and each vendor's case state and score.
    It gives the case's embargo-management state, which it derives from the embargo register that the ledger's steps rebuild, and the case's public state.
    For each vendor, it gives the status of each desideratum of the vendor's scope, the same list that case advice weighs.
    The record also gives the path-preference counts of the [Embargo](embargo_desiderata.md#path-preferences) theme (`vultron/measure/preferences/`).
    For each participant, the counts give the embargo Invites answered before their RSVP deadline, the Invites that timed out at the deadline, and the Invites that the case's close timed out before the deadline.
    For the case, the counts give the embargo revisions, and whether a negotiated embargo replaced the default embargo.
    They also give the embargo duration against the time until the last fix, or the reason that this ratio is not defined.
    A ledger with a gap in its history gives a record that names the gap and holds no score.
    The record of the spike that tested option bands, [Option Bands Against Pathology Cases](../../research/option_bands.md), describes the options that the record lists.

---

## In a two-party case

A two-party case has one vendor, so its summary is that vendor's score, with a spread of zero.
The two-vendor desideratum $\evV_i \prec \evF_j$ becomes $\evV \prec \evF$, which the vendor fix path already enforces.
Every other part of this page applies unchanged.

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the desiderata, their themes, and the catalog.
- [A Random Walk through CVD States](random_walk.md) — the walk of the 2021 report over the six-event model.
- [Option Bands Against Pathology Cases](../../research/option_bands.md) — the record of the spike that compared the options open to a case by these chance values.
- [Chance Values for Path Preferences](path_preference_chance.md) — the walk extended with embargo Invites, their answers, and joining.
- [Open Questions](open_questions.md) — what measuring CVD still leaves open.
