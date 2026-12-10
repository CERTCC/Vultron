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
The measures apply the same walk to the current models of the process, which hold report management and the embargo as well as the six events.
Equal chances are a reasonable starting place for a process that no one directs, and the measures claim no more for them than that ([How far indifference is justified](#how-far-indifference-is-justified)).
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

One model scores every desideratum: the current model of the process ([ADR-0234](../../adr/0234-every-desideratum-takes-chance-from-the-current-model-the-2021-twelve-included.md)).
The twelve desiderata of the 2021 report take their baselines from it like every other desideratum.
A walk over a whole case with all of its participants would grow combinatorially with the number of participants, and its baselines would change with that number ([ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md)).
So the model holds one vendor, or two vendors for the one desideratum that relates two vendors, and one table serves every case.

| Model | Holds | Desiderata |
|---|---|---|
| One vendor | One vendor's Report Management (RM) state and fix path, the case's public awareness, exploit and attack events, the embargo, and the case's mitigation, detection and fix-published facts | Every desideratum that names at most one vendor, the twelve of the 2021 report included |
| Two vendors | Two vendors, with the same shared events and embargo | $\evV_i \prec \evF_j$ |

The one-vendor and two-vendor walks obey these rules:

- The RM, Case State (CS), and Embargo Management (EM) transition tables.
- Vendor awareness and report receipt are one event ([Vendor Notification](../process_models/model_interactions/rm_em_cs.md#vendor-notification)).
- A fix is ready only after the vendor's report has passed through Accepted: a report Deferred or Closed allows a fix only if it was Accepted first (CSB-18-001 and its rationale).
- No embargo is active beside public awareness or a public exploit (CSB-18-002, CSB-18-003), nor, by this codebase's stricter rule, beside observed attacks (CSB-18-004).
  Thus each of these events ends an active embargo in the same step, as $\evExThreat$.
- Each of these events also cancels a pending embargo proposal (EMB-16-001), and after any of them no new embargo is proposed.
- An embargo that ends without a threat signal ends either on its own terms or otherwise, with the same probability.
- A mitigation or a detection can become available, or published, before public awareness too, and a published one is also available from that step on ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md)).
- A fix is published only once a vendor's fix is ready and the public is aware.
- These defensive events are optional: each is allowed only at a step where another event is allowed too, so a walk ends where the other rules end it, with or without them.
- No defensive event is allowed in a state whose next event is forced, such as public awareness while the vendor is unaware.

The defensive events change no other event's chance.
No other rule reads them, so the other events occur in the same order with the same probability, and every baseline of a desideratum that does not name them is the same as in a model without them.
For the same reason, a desideratum is solved over only the defensive facts that it names, which gives it the same value over fewer states.

The models do not hold embargo consent or joining, because no desideratum names those events.
To judge an answer to an embargo Invite, [case advice](case_advice.md) adds only the Case Owner's consent to a proposal, and only while that consent is open or declined.
Every baseline on this page stays the same.
[Chance Values for Path Preferences](path_preference_chance.md) adds them for the path preferences, and the extension changes no baseline on this page.

Every desideratum is scored on the vendor's one-vendor walk, so the completions that a desideratum is judged over ([Scoring a case in progress](#scoring-a-case-in-progress)) are the ends that the walk can still reach.
$\evF \prec \evP$ and $\evF_i \prec \evP$ order the same two events in the same model, so they have one baseline.
A vendor's score counts that ordering once, as $\evF \prec \evP$.

### The twelve in 2021 and now

The 2021 report took the baselines of its twelve desiderata from a walk over its six-event model, and [A Random Walk through CVD States](random_walk.md) gives them as the report wrote them.
The table below gives each of the twelve's 2021 baseline beside its current baseline, in the report's order.
The column "Current / 2021" gives the ratio of the two.

```python exec="true" idprefix=""
from vultron.measure.baselines.render import baseline_comparison_table

print(baseline_comparison_table())
```

In the current model, a fix is ready only after the vendor's report has passed through Accepted.
A report that is Deferred or Closed allows a fix only if it was Accepted before, so the walk follows the report's history, not only its present state (CSB-18-001).
The rule limits only the walk's step to $\evF$.
A case whose vendor made its fix ready after a deferral, with no recorded acceptance, is still scored from where it stands: the fix implies an acceptance that was not observed ([Acceptance before a fix](handling_and_completion.md#acceptance-before-a-fix)).
The walk itself never breaks $\evAc_i \prec \evF_i$, so its baseline is 1 and its weight is 0.
So each of the twelve that orders $\evF$ or $\evD$ is rarer by chance than in 2021, by a fixed factor: 5/64 when it ends at $\evP$, and 4/27 when it ends at $\evX$ or $\evA$.
The other six keep their 2021 baselines.
$\evD \prec \evP$ and $\evF \prec \evP$ are the two rarest of the twelve in both models.
Below those two, the order changes: for example, $\evF \prec \evA$ is now rarer than $\evV \prec \evP$.

### How far indifference is justified

The walk gives each event that the model permits next the same chance.
That is a reasonable starting place for a process that no one directs, and the measures do not claim any justification for it beyond that.
The walk already obeys every rule that the protocol enforces, so an order that the protocol forbids gets chance zero.
It also follows the report's history: a fix comes only after the report has passed through Accepted, which the protocol's state check does not require.
What is open is whether every allowed next event is equally likely.
Causes can change how likely an allowed event is without ruling it out, so fewer events may happen at random than a walk of equal chances assumes.
[How likely is each transition?](open_questions.md#how-likely-is-each-transition) states the objection, for every desideratum.

[ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md) weighed other chance models and chose equal chances among allowed events.
It chose them because their baselines are exact, fixed and independent of how many participants a case has.
Weighting events by frequency needs a corpus of cases that the project does not have.
Thus every baseline on this page is provisional, not settled.

The current model reflects the project's current understanding of the process, so the measures use it for every desideratum ([ADR-0234](../../adr/0234-every-desideratum-takes-chance-from-the-current-model-the-2021-twelve-included.md)).

### Every baseline

The table below gives every desideratum's baseline in its model, by theme.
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
Take the twelve desiderata of the 2021 report, with their current baselines.
The history $(\evV, \evF, \evD, \evP, \evX, \evA)$ meets all twelve and scores about 8.41, and a history that meets none scores 0.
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
Any desideratum that the one-vendor model can state may be either side of a pair.
The walk finds each pair by a search of the model, not by an argument.
The table leaves out a pair in which the weaker desideratum always holds, or never holds, within the scope of the pair.

The table gives the frequency of each desideratum of the pair in the one-vendor model, among histories in the scope of both desiderata.
Thus these frequencies can differ from the baselines above, when the two desiderata have different scopes.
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

A defensive fallback is never equivalent to the desideratum that it falls back from.
$\evF \prec \evP$ implies $(\evF \lor \evM) \prec \evP$, but a mitigation before public awareness meets the fallback alone.
So a score counts both: a fix first earns both, a mitigation only earns the fallback, and a case with neither earns neither.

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

    The vendor is aware, has validated and accepted the report, and has a fix ready, but nothing else has happened: the case so far is $(\evV, \evF)$.
    Over the twelve desiderata of the 2021 report, scored on the one-vendor walk, its worst score is about 4.14, its best about 8.41, and its expected score about 6.16.
    Once the fix is also deployed, the case so far is $(\evV, \evF, \evD)$, and the range narrows to 7.08 through 8.41, with an expected score of 7.80.

The range between the worst and the best score shows how much the outcome of the case is still open.
It shrinks as events happen, and it closes when the history is complete.
The expected score is a forecast under the chance baseline, not a prediction of what the participants will do.

A score counts a desideratum as met in every completion that never enters its scope.
A case whose embargo never ends on its own terms does not lose $\evF_i \prec \evExOwn$, because not taking a path that needs a desideratum is not failing it.
This is a scoring rule, not a status: a desideratum whose scope no completion enters is No longer applies, unless the record has already met or broken it ([Desideratum status](#desideratum-status)).

A sequence that cannot start a valid history gets no score.
It is refused, with the reason the check gives, such as a fix ready before the vendor is aware.
A case whose ledger has holes never reaches the scorer: the [event history](../../adr/0174-cvd-measures-read-a-case-ledger-through-a-read-only-event-history.md) refuses it, so a scored case is incomplete only because its remaining events have not happened yet.

### Desideratum status

For each vendor, the measures mark each desideratum of the vendor's scope with a status.
[Case advice](case_advice.md) uses the same six statuses for the state of a desideratum after an option ([ADR-0235](../../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md)).

| Status | Meaning |
|---|---|
| Met | Its first event has happened, before its second or in the same step, so every completion meets it |
| Broken | Its second event came while its first had not, so no completion meets it, whatever the scope of the completions; or neither event has decided it, some completions enter its scope, and no completion meets it |
| In play | Neither event has decided it, and some completions meet it |
| No longer applies | Neither event has decided it, and no completion that the case can still reach enters its scope, so it is neither met nor broken |
| Unknown | It orders an event that the case's source cannot observe, so the record cannot say whether that event happened |
| Not scored | The vendor's case stands in no state of the one-vendor model |

The completions are the ends that the vendor's one-vendor walk can still reach ([Where each desideratum's chance comes from](#where-each-desideratums-chance-comes-from)).
An event cannot be undone, so a desideratum that the record has met stays met, and one that it has broken stays broken, even when most completions never enter its scope.
For example, once the vul is public, Report Validation before Public Awareness is broken, and a later validation does not change that.
A desideratum with no scope has every completion in its scope, so it is met, broken or in play.

### The end part and the embargo part

A vendor's score has two parts.
The **end part** holds the desiderata of every theme but Embargo.
The **embargo part** holds the desiderata of the Embargo theme.
Each part is one walk of the vendor's one-vendor model, with an expected, a best, and a worst score, and the vendor's total adds up the two parts.

Some desiderata are in neither part.
$\evF_i \prec \evP$ asks the same order as $\evF \prec \evP$, which the end part already counts.
$\evV_i \prec \evF_j$ is contested ([Handling and Completion](handling_and_completion.md)).
The four fix-first desiderata, such as $\evF \prec \evM$, are contested too ([Defense Ready Before Exposure](defense_before_exposure.md#fix-first)).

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

    The measure layer scores each vendor's scope on its one-vendor walk from where the case stands (`vultron/measure/scoring/`).
    The standing record puts these results together for one case at its last entry (`vultron/measure/standing/`).
    It gives each participant's report-management state, and each vendor's case state and score.
    It gives the case's embargo-management state, which it derives from the embargo register that the ledger's steps rebuild, and the case's public state.
    For each vendor, it gives the status of each desideratum of the vendor's scope, the same list that case advice weighs.
    The record also gives the path-preference counts of the [Embargo](embargo_desiderata.md#path-preferences) theme (`vultron/measure/preferences/`).
    For each participant, the counts give the embargo Invites answered before their RSVP deadline, the Invites that timed out at the deadline, and the Invites that the case's close timed out before the deadline.
    For the case, the counts give the embargo revisions, and whether a negotiated embargo replaced the default embargo.
    They also give the embargo duration against the time until the last fix, or the reason that this ratio is not defined.
    A ledger with a gap in its history gives a record that names the gap and holds no score.
    [Case Advice](case_advice.md) judges the options that the record lists.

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
