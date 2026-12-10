---
stakeholder_type: [process-researcher]
level: 500
page_type: explanation
subject: neutral
description: >
  The record of the spike of issue #6450, which tested option bands, and five scalar aggregates, against pathology cases written first.
---

# Option Bands Against Pathology Cases

{% include-markdown "../includes/not_normative.md" %}

This page is the record of a spike, for people who study the Coordinated Vulnerability Disclosure (CVD) process.
The spike of issue [#6450](https://github.com/CERTCC/Vultron/issues/6450){:target="_blank"} asked if option bands, built from the outcome shift of each option for each vendor, serve a case better than one case score.
It tested the option bands of [ADR-0200](../adr/archived/0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md), and five scalar aggregates that give one case score, against the same cases.
The page keeps the method, the results, and the limits of that spike as a record.
It is not the design of case advice: [ADR-0235](../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md) later replaced the option bands.

Read [What Makes a Case Go Well](../topics/measuring_cvd/what_makes_a_case_go_well.md) and [Judging a Case Against Chance](../topics/measuring_cvd/judging_against_chance.md) first.
The chance model and the desiderata weights come from [ADR-0182](../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md).

---

## The method

### Scopes and outcome shifts

A **scope** is one vendor in the case, notified or not.
A vendor's scope holds the desiderata of every theme, for that vendor, as the [catalog](../topics/measuring_cvd/what_makes_a_case_go_well.md#the-catalog) lists them.
It does not hold $\evV_i \prec \evF_j$, which relates two vendors and is contested.
It does not hold $\evF_i \prec \evP$ either, because $\evF \prec \evP$ already holds it for the vendor.
Each group of equivalent desiderata counts once.
For example, $\evE \prec \evP$ stands for $\evE \prec \evX$ and $\evE \prec \evA$, because the three hold in the same histories.

The **chance value** of a desideratum is its expected outcome if the case is left to chance from where it stands.
The walk takes it in the desideratum's chance model, the one-vendor model for all but one desideratum, with the case projected onto that model for the vendor.
A desideratum whose scope the case never enters counts as met.

An option's **outcome shift** is the expected outcome after the option, minus the chance value.
An option can take a desideratum's scope out of reach, for example when a vendor closes a report that it has not accepted.
Then that desideratum adds nothing to the option's shift, neither a gain nor a harm.
Without this rule, the option would get credit for the desideratum that now counts as met.
The case score of a history does not change: in a score, a scope that the case never enters still counts as met.
Each scope has two parts:

- the end part, which adds the shifts of every desideratum except the embargo desiderata;
- the embargo part, which adds the shifts of the embargo desiderata.

Each desideratum has the weight $1 - f_d$, where $f_d$ is its chance frequency.

### Bands, layers, and marks

The end parts decide an option's band.
When every end part is zero, the embargo parts decide.
The sign test is strict.

- A **harm-free option** has a positive deciding part in at least one scope and a negative one in none.
- A **trade-off option** has a positive deciding part in at least one scope and a negative one in at least one.
- An **unhelpful option** has a positive deciding part in no scope.

Option X **dominates** option Y when the end parts of X are at least as good as those of Y in every scope, and better in one.
When all end parts are equal, the embargo parts decide in the same way.
An option's **layer** is its depth in the dominance order.
A **top option** is a harm-free or trade-off option in layer 1.
A coordinator's harm-free or trade-off option is **leading among yours** when no other coordinator option dominates it.

!!! info "In the reference implementation"

    The standing record of a case (`vultron/measure/standing/`) lists the steps that the state machines allow from each state, and names each step by its machine and its trigger.
    Each step that a participant chooses names the participant who can take it.
    In the record, any participant can propose an embargo, and only the Case Owner can accept, reject or end one.
    For each step that changes a state, the record gives each vendor's change in the expected outcome of each desideratum if that step came next (`vultron/measure/baselines/values.py`).
    A step that is an unobservable event, or that changes a desideratum over one, gives the reason instead of a number.
    A desideratum whose scope the case never enters counts as met.
    A step that takes a desideratum's scope out of reach changes that desideratum by 0.
    A vendor that the case has not yet notified, at Report Management (RM) Start, is a vendor of the record too, so its notice has a number.
    A step that changes no state is listed as advice, with no number.
    The record also lists the CVD actions that each vendor's case state makes possible (`vultron/core/states/cs_actions.py`).
    For example, before attacks are observed, the record lists monitoring for attacks.
    These actions change no state, so each one is advice, with no number.
    Case advice puts each open option that has a number in an option band (`vultron/measure/advice/`).

### The spike

The spike did these steps in this sequence:

1. It wrote eight pathology cases, P1 to P8, as tests.
2. It committed the tests before it scored any method.
3. It built synthetic joint states of two to four vendors, with mixed readiness, with and without an active embargo.
4. It put the open options of each state in bands and layers.
5. It scored each option with five scalar aggregates.
6. It recorded the cases that each method fails.

The open options are the allowed steps of the joint model, except a public exploit and observed attacks.
No participant chooses those two events.
The coordinator's options are: notify a vendor, publish, and the embargo options.

An aggregate gives each option one case score.
The score is the aggregate of the notified vendors' scores after the option, as a case score uses the vendors that have a case-state sequence.
A vendor's score is its chance value, with the end part and the embargo part added.
For an aggregate:

- an option is unhelpful when its score is not more than the case score before the option;
- the top options have the highest score;
- one number shows no harm to a vendor.

The five aggregates are the median, the mean, the minimum (maximin), the mean then the smaller spread, and the product (Nash product).

---

## The cases

The vendors of each case are in this sequence: most advanced first.
A vendor is *unaware* (no report), *unready* (report accepted, no fix), *ready* (fix ready), or *deployed* (fix deployed).
Nothing is public in any case.

| Case | Vendors | Embargo |
|---|---|---|
| ready-unready | 2 | active, and none |
| unready-unready | 2 | active, and none |
| ready-unready-unaware | 3 | active, and none |
| deployed-ready-unready-unaware | 4 | active, and none |
| three coordinator options | 2 (ready, unready) | active |

The last case shows only three options: publication now, a proposed embargo revision, and an early end of the embargo.
In it, no option is harm-free.

---

## The pathologies

| Pathology | The advice must show this | For an aggregate |
|---|---|---|
| P1 | An option that notifies a vendor is never unhelpful. Its shift for that vendor is positive. | The same. |
| P2 | When no coordinator option raises an end part, an embargo extension is harm-free and publication now is unhelpful. When publication now raises a ready vendor's end part, it is a trade-off option below every harm-free option. | It does not put publication strictly first among the coordinator's options. |
| P3 | Each negative shift shows on its option, with its vendor. | The same. |
| P4 | An option that dominates a harm-free option is harm-free. | It is not unhelpful and not below the option it dominates. |
| P5 | An option that ends an embargo early shows a negative shift for each vendor that it touches. | The same. |
| P6 | An unhelpful option gets no top mark and no "leading among yours" mark. The harm-free band can be empty. | The same. |
| P7 | An option that raises an end part and lowers none is above every option that changes only the embargo parts. | Its score is higher. |
| P8 | A trade-off option that a harm-free option dominates is not top. | The same. |

P2 reads "no option" as no coordinator option.
A vendor's own fix always raises an end part, so with all options the first condition of P2 never holds while a vendor has no fix.
The coordinator chooses between an extension and publication, so P2 asks about the coordinator's options.

---

## Results

Each cell gives the number of cases that the method fails.
The last row gives the number of cases that give the pathology something to test, of nine.

| Method | P1 | P2 | P3 | P4 | P5 | P6 | P7 | P8 |
|---|---|---|---|---|---|---|---|---|
| Bands | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| Median | 4 | 0 | 9 | 2 | 5 | 2 | 4 | 0 |
| Mean | 4 | 0 | 9 | 2 | 5 | 2 | 4 | 0 |
| Maximin | 4 | 0 | 9 | 4 | 5 | 5 | 6 | 0 |
| Mean then spread | 4 | 0 | 9 | 2 | 5 | 2 | 4 | 0 |
| Nash product | 0 | 0 | 9 | 0 | 5 | 2 | 0 | 0 |
| Cases that test it | 4 | 5 | 9 | 4 | 5 | 9 | 8 | 4 |

The test `test/measure/advice/test_pathologies.py` records the failed cases by name.

### What the bands fail

The bands fail P2 in one case: unready-unready, with an active embargo.
There, the embargo extension is unhelpful, not harm-free.
A proposed revision of the embargo has a shift of zero for every vendor.
The chance model cannot see that an embargo protects the end desiderata (#6492).
[Can a Chance Model See an Embargo's Protection?](../topics/measuring_cvd/embargo_protection_chance.md) shows that a chance baseline cannot see it.
Publication now is unhelpful in that case, as P2 requires.

### What the aggregates fail

- **P1.** The mean, the median, the mean then spread, and the maximin each mark a notice to a new vendor as unhelpful, in every case with an unaware vendor.
  The new vendor starts with a low score, so it pulls the aggregate down.
  The Nash product passes P1, because each new vendor's score is more than one.
- **P3 and P5.** One number names no vendor, so no aggregate shows which vendor an option harms.
- **P4 and P7.** Four aggregates put an embargo option above an option that notifies a vendor.
  The mean puts a notice below an early end of the embargo.
  The maximin puts an embargo proposal above a fix, because a fix for one vendor leaves the lowest vendor where it was.
- **P6.** Each aggregate marks an option with no effect as top or as leading among yours, when the other options are worse than chance.
  The maximin marks a fix as unhelpful and still puts it top.

No method fails P8 in these cases.

---

## The size of the deciding shifts

The table gives the deciding parts of each kind of option, over all nine cases.
The largest deciding parts are near 2.

| Option | Band | Deciding parts |
|---|---|---|
| A vendor deploys its fix | harm-free | end, about 1.64 |
| A vendor's fix is ready | harm-free | end, about 2.32 |
| Notify a vendor | harm-free | end, about 0.96 |
| Propose an embargo | harm-free | embargo, 0.24 to 0.29 |
| Publication now, a ready vendor and no unaware vendor | trade-off | end, +0.029 and −0.080 |
| Publication now, with an unaware vendor | trade-off, top | end, +0.029, −0.080, +0.34 for the unaware vendor, and +0.36 for a vendor that has deployed |
| Publication now, no ready vendor | unhelpful | end, −0.080 |
| End the embargo on its own terms, a vendor with no fix | trade-off | embargo, +0.79, −0.040 for an aware vendor with no fix, and −0.007 for an unaware vendor |
| End the embargo on its own terms, no vendor with a fix | unhelpful | embargo, −0.040 |
| End the embargo early | unhelpful | embargo, about −0.20 |
| Propose an embargo revision | unhelpful | none: all zero |
| Defer or close an accepted report | unhelpful | none: all zero |

Two options have a deciding part of less than 0.05: publication now and an embargo end on its own terms.
Only these two options change band under a threshold of 0.05, and no option changes band under 0.01.

- At 0.05, publication now becomes unhelpful when no vendor is unaware.
- At 0.05, an embargo end on its own terms becomes harm-free when a vendor has no fix.

Thus a threshold hides a gain or a harm in each case where it changes a band: the small gain of publication now, or the small harm of an embargo end on its own terms.
Since the defensive desiderata entered the scope ([Defense Ready Before Exposure](../topics/measuring_cvd/defense_before_exposure.md)), publication now raises a ready vendor's end part by more than 0.05, because a fix is published only once the public is aware.
So at 0.05 only an embargo end on its own terms now changes band.
The bands keep the strict sign test.

In all nine cases, every aware vendor has accepted its report, so deferring or closing it changes nothing.
A vendor that closes a report it has only received ends its chance of a fix, because the walk allows a fix only once a report has passed through Accepted ([Where each desideratum's chance comes from](../topics/measuring_cvd/judging_against_chance.md#where-each-desideratums-chance-comes-from)), so that close is unhelpful.

Publication now helps an unaware vendor when the chance model is the reference.
Public awareness makes that vendor aware at once, before any exploit or attack.
A notice raises the same vendor's end part more, by about 0.96, but publication now also gives a small gain to the ready vendor.
Thus neither option dominates the other, and both are top.

### Inside one scope

For a ready vendor, publication now adds a loss on $\evD \prec \evP$ and gains on $\evP \prec \evX$ and $\evP \prec \evA$.
The sum is +0.029.
The three desiderata are all in the end part.
Thus one scope for each vendor and part does not show this trade-off either.

### Equivalent desiderata

When each of $\evExOwn \prec \evP$, $\evExOwn \prec \evX$, and $\evExOwn \prec \evA$ counts, an embargo end on its own terms adds three times the same gain.
The gain then hides the loss on $\evF_i \prec \evExOwn$ for a vendor with no fix, and the option is harm-free in every case with an embargo.
When each group counts once, the option is a trade-off option with a vendor whose fix is ready, and unhelpful with none.
ADR-0200 now counts each group once.
The case scores of ADR-0182 rule 4 use the same scope: each vendor's score, with an end part and an embargo part.

---

## The depth of the layers

| Case | Layers |
|---|---|
| ready-unready, embargo | 3 |
| ready-unready, no embargo | 3 |
| unready-unready, embargo | 5 |
| unready-unready, no embargo | 4 |
| ready-unready-unaware, embargo | 3 |
| ready-unready-unaware, no embargo | 3 |
| deployed-ready-unready-unaware, embargo | 3 |
| deployed-ready-unready-unaware, no embargo | 3 |
| three coordinator options | 2 |

Layer 1 holds each vendor's fix or deployment, each notice, and publication now when a vendor is unaware.
The options with a shift of zero share one layer, because they do not dominate each other.

---

## Limits

- The chance model cannot see that an embargo protects the end desiderata (#6492).
  An embargo extension has no effect, and an embargo end changes only the embargo parts.
  A chance baseline cannot see this protection, and the walk has no clock to give an extension a value ([Can a Chance Model See an Embargo's Protection?](../topics/measuring_cvd/embargo_protection_chance.md)).
- The chance model cannot see real pressure to publish, for example after one vendor's fix is ready.
- The case has no supply-chain order (#6501), so the advice cannot say which vendor's fix the others need.
- The joint model lets the embargo end on its own terms at any time.
  It does not know the end date or the fix status that the terms name.
- The cases are synthetic, and none is public yet.
  No recorded case was tested.
- The desiderata weights measure how hard a desideratum is to meet by chance, not how much it matters.

---

## How to run the spike

The bands are in `vultron/measure/advice/`.
`case_advice` reads a real case's standing record into the advice record that the case shadow tool shows (#6369).
The cases, the pathologies, and the aggregates are in `test/measure/advice/`.
Run `uv run pytest test/measure/advice` to run the spike.
