---
stakeholder_type: [process-researcher]
level: 500
page_type: explanation
subject: neutral
description: >
  A spike that asks if a chance model can show that an active embargo protects the fix desiderata, and finds that a chance baseline cannot.
---

# Can a Chance Model See an Embargo's Protection?

{% include-markdown "../../includes/not_normative.md" %}

This page records a spike for people who study the Coordinated Vulnerability Disclosure (CVD) process.
An embargo gives the vendors time to make a fix ready and deployed before the vul is public.
The spike asks if a chance model can show this protection and still be a chance baseline.
The answer is no.
The page gives the reasons, the numbers, and what the walk can show in place of a baseline.

Read these pages first:

- [A Random Walk through CVD States](random_walk.md) gives the indifference walk.
- [Judging a Case Against Chance](judging_against_chance.md) gives the one-vendor model, and [Embargo](embargo_desiderata.md) gives the embargo desiderata.
- [Option Bands Against Pathology Cases](../../research/option_bands.md) gives the case that this spike studies.

---

## The question

[ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md) takes chance from the indifference walk.
At each step of the walk, each step that the rules allow is equally likely.
Thus an active embargo does not make public awareness ($\evP$) less likely.

When this spike ran, case advice compared each option of a case with chance by one shift from chance for each vendor ([ADR-0200](../../adr/archived/0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md), now replaced by [ADR-0235](../../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md)).
The shift had an end part, for the desiderata of every theme but Embargo, such as $\evD \prec \evP$, and an embargo part, for the desiderata of the Embargo theme, such as $\evE \prec \evP$.
An embargo proposal raised only the embargo part, because an embargo option does not change the twelve desiderata of the 2021 report.
A proposed revision of an active embargo changed neither part, for every vendor.
Thus case advice found that an embargo extension did nothing, when a vendor's fix was not ready.
[Case Advice](case_advice.md) now judges each option goal by goal, and the same limit holds: chance gives an extension no change in $\evD \prec \evP$.
An analyst expects the extension to help, because it gives the vendor more time.

The spike asks one question.
Can a chance model let an active embargo lower the chance of public awareness, and still be a chance baseline?

---

## Three walks

The spike compares three walks on the one-vendor model.
The one-vendor model holds one vendor, the public events, and the embargo.

| Walk | What it does |
|---|---|
| Indifference walk | Each allowed step is equally likely. This is the walk of ADR-0182. |
| Slowed walk | While the embargo is active, public awareness is $k$ times less likely than each other step. Each other step stays equally likely. |
| Kept reading | The indifference walk, read only among the walks in which the embargo ends on its own terms ($\evExOwn$). |

The slowed walk is the change that the question names.
The number $k$ is its slowdown, and $k = 1$ is the indifference walk.

In the kept reading, the embargo ends on its own terms.
Thus no public awareness occurs while the embargo is active.
The walks that the kept reading counts are the walks in which $\evExOwn \prec \evP$ holds.
The kept reading compares two plans from one point of the case: start the embargo and keep it, or reject the embargo.

---

## The numbers

Each row starts from one vendor whose report is accepted, with an embargo proposed.
The "change" is the value of $\evD \prec \evP$ after the option, minus its value before the option.

| Start | Option | Indifference walk | Slowed walk, $k = 2$ |
|---|---|---|---|
| Fix ready | Start the embargo | change 0 | change $+4/187$ |
| Fix ready | Reject the embargo | change 0 | change $-4/561$ |
| Fix not ready | Start the embargo | change 0 | not computed |
| Fix not ready, embargo active | Propose a revision | change 0 | not computed |

The kept reading gives the value of $\evD \prec \evP$ for each of the two plans:

| Start | Reject the embargo | Start the embargo and keep it |
|---|---|---|
| Fix ready | 1/3 | 4/9 |
| Fix not ready | 1/9 | 1/6 |

Without the condition, the value after the start is the same as the value after the rejection: 1/3 when the fix is ready, and 1/9 when it is not.
After the start, the indifference walk keeps the embargo in one walk of five.

The baselines of two embargo desiderata, from the start of the walk:

| Desideratum | $k = 1$ | $k = 2$ | $k = 4$ |
|---|---|---|---|
| $\evExOwn \prec \evP$ | 2/115 | 4/207 | 8/391 |
| $\evE \prec \evP$ | 2/23 | 2/23 | 2/23 |

The baseline of $\evE \prec \evP$ does not change, because no step is slowed before an embargo starts.

The test `test/measure/baselines/test_embargo_protection.py` checks each number on this page.

---

## The answer: a chance baseline cannot show the protection

### The indifference walk does not see the embargo

The embargo does not change which vendor steps or public steps the rules allow.
Public awareness ends an active embargo, but public awareness stays allowed.
Thus each embargo step has a change of zero for each of the twelve desiderata of the 2021 report.
The test checks this claim for every embargo step of the one-vendor model, from each state where neither of the desideratum's events has happened.
It also checks $\evD \prec \evP$ for every embargo step of the two-vendor model.

### Public awareness must stay allowed

A chance model under rule 1 of ADR-0182 has one lever: the set of allowed steps.
The protocol cannot stop public awareness during an embargo.
A party can leak the vul, and a person outside the embargo can find it.
Thus the model cannot remove public awareness from the allowed steps.

### A slowdown is a free number

The slowed walk needs a number $k$, and the state model does not give it.
Each $k$ gives a different baseline for $\evExOwn \prec \evP$.
ADR-0182 chose the indifference walk because its baselines are exact and fixed.
A baseline that depends on a chosen $k$ is not fixed.

### A slowdown builds in the skill that the measures must find

The slowdown stands for the parties of the embargo: they do not publish while the embargo is active.
That behavior is the preference that $\evExOwn \prec \evP$ measures.
The slowed walk raises the baseline of $\evExOwn \prec \evP$, from 2/115 at $k = 1$ to 8/391 at $k = 4$.
A higher baseline gives a case that keeps its embargo a lower skill score.
Thus the slowed walk puts the skill into chance, and the measure can see less of it.

The one-vendor model already follows this principle: no rule that the protocol states only as a SHOULD constrains the walk.

### Every desideratum of the end part takes chance from a model with the embargo

Every desideratum takes its chance from the one-vendor model or the two-vendor model, and both models have the embargo ([ADR-0234](../../adr/0234-every-desideratum-takes-chance-from-the-current-model-the-2021-twelve-included.md)).
$\evD \prec \evP$ is one of the twelve desiderata of the 2021 report, and it takes its chance from the one-vendor model, like the other desiderata of the end part.
Under the indifference walk, an embargo step does not change the twelve, as the section above shows.
But a slowdown would change the chance of the twelve and of every other desideratum of the end part.
Thus the reasons above apply to each of them.

### The walk has no clock

An extension gives the vendor more time.
The walk counts steps and orders events, but it has no time and no end date.
In the kept reading, a revision has a change of zero.
Thus no walk over orderings can show that an extension helps, kept or not.

---

## Why the protection is real

The walk cannot show the protection, but the protection does not depend on the walk.

{% include-markdown "../../includes/embargo_lowers_public_awareness.md" %}

---

## What the walk can show

The kept reading shows the protection without a new number and without a new baseline.
When the fix is ready, the plan "start the embargo and keep it" gives $\evD \prec \evP$ the value 4/9.
The plan "reject the embargo" gives it 1/3.
When the fix is not ready, the two plans give 1/6 and 1/9.

The kept reading is not a chance baseline.
It is a chance value with a stated condition: the parties keep the embargo.
The condition is the skill, and the condition has a name.
The kept reading changes no baseline, so the baseline of $\evExOwn \prec \evP$ stays 2/115.

---

## Recommendation for case advice

Case advice is a practical guide.
An analyst can decide only with what is known at the point of the decision.
Two kinds of information serve that decision:

- **Better than chance.** Does the option make the desiderata likelier than leaving the case to chance? Case advice gives this answer goal by goal ([ADR-0235](../../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md)).
- **Outcomes still in reach.** Which preferred outcomes can the case still reach after the option, and how likely are they? The kept reading is one answer of this kind.

Case advice shows both, so that the analyst sees each trade-off.
When two options are close, prefer the option that keeps more good paths open.
That option leaves the highest chance to reach the preferred outcomes.
An option that closes good paths is worse, even when its comparison with chance is equal.
Issue [#7115](https://github.com/CERTCC/Vultron/issues/7115) tracks the design of this display.

1. Keep the indifference walk as the one chance model.
   Do not slow public awareness under an embargo.
2. Keep the goal-by-goal comparison with chance.
   Chance does not see the protection, and case advice does not pretend that it does.
3. Show the kept reading beside case advice, with its condition, so that the analyst sees what an embargo option serves.
   For example: "If the embargo is started and kept, $\evD \prec \evP$ is 4/9. If the embargo is rejected, it is 1/3."
   Do not add the kept reading into the comparison with chance, because the kept reading assumes that the parties keep the embargo.
4. An extension needs a model with time.
   No walk over orderings can give an extension a value.
   Issue [#6893](https://github.com/CERTCC/Vultron/issues/6893) asks if the chance model can carry a clock.

The authored rules that start, accept or extend an embargo do not check $\evD \prec \evP$, because the indifference walk cannot judge it, as issue [#6492](https://github.com/CERTCC/Vultron/issues/6492) records.
These rules assert $\evD \prec \evP$ under a premise that the chance model leaves out, and the pages show that premise in full words ([ADR-0240](../../adr/0240-an-authored-rule-asserts-a-goal-whose-premise-the-chance-model-leaves-out-and-is-not-checked-on-it.md)).
The rules that start or accept an embargo are still checked on $\evE \prec \evP$ ([Expectations and Good Practices](expectations_and_good_practices.md#a-desideratum-taken-as-given)).

---

## Limits

- The spike computes the slowed walk and the kept reading for one vendor only.
  For two vendors, it checks only that the indifference walk gives each embargo step a change of zero in $\evD \prec \evP$.
- The spike tests one slowdown pattern: public awareness alone is slowed, while the embargo is active.
  An exploit ($\evX$) or an attack ($\evA$) under an active embargo keeps its full weight and ends the embargo, and an exploit makes public awareness the next step.
  Thus public awareness by way of an exploit is not slowed.
  The reasons above apply to each pattern that makes public awareness less likely under an embargo.
- The kept reading uses $\evExOwn$, which in the walk can occur at any step.
  The walk does not know the end date or the fix status that the embargo terms name.

---

## Further reading

- [Option Bands Against Pathology Cases](../../research/option_bands.md) — the spike that found the extension case.
- [Chance Values for Path Preferences](path_preference_chance.md) — a spike that adds embargo consent and joining to the walk.
- [Judging a Case Against Chance](judging_against_chance.md) — the one-vendor model and the chance values of the desiderata.
- [Embargo](embargo_desiderata.md) — the embargo desiderata.
- [A Random Walk through CVD States](random_walk.md) — the principle of indifference and the walk.
