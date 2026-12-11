---
status: accepted-provisional
date: 2026-12-10
created: 2026-12-10
updated: 2026-12-10
revision: 2
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the plan-issue interview on #7245 of 2026-12-09 and
  2026-12-10; spike #6492; #6893 (a clock for the chance model); #7157
  (expectations); ADR-0182; ADR-0234; ADR-0235
informed: Vultron implementers
partially_supersedes: [0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md]
stakeholder_type: [project-contributor]
---

# An Authored Rule Asserts a Goal Whose Premise the Chance Model Leaves Out, and Is Not Checked on It

## Context and Problem Statement

ADR-0235 makes each authored action rule for a state-changing action an expectation: a test that, at the positions its pattern matches, its option meets the desiderata it names or moves them to a higher likelihood zone.
The likelihoods come from the indifference walk (ADR-0182, ADR-0234), in which every allowed next step is equally likely.

Four embargo rules name the desideratum that the fix is deployed before the vul is public (`D ≺ P`):

- propose an embargo, where no embargo exists;
- accept the proposed embargo;
- propose a revision that extends the active embargo;
- accept the proposed revision.

Each fails its check at every position where `D ≺ P` is still in play.

The reason is a premise that the walk leaves out by design.
In the walk, public awareness is a background event with the same weight whether an embargo is in place or not.
The walk has no world in which the absence of an embargo makes publication come sooner, so it cannot show that an embargo makes publication less likely.
Spike #6492 found that adding this premise to chance needs a slowdown number that the state model does not give, and puts into chance the behavior that the Embargo theme measures.
Reading the walk only among the futures in which the embargo is kept does not help either: that reading still treats publication as background, and its rise stays inside one zone (from 1/3 to 4/9 with the fix ready, from 1/9 to 1/6 without).
An extension adds time, and the walk has no clock (#6893).

The claim of these rules is a premise of CVD practice, not a result the walk can test.
It needs no number.
Public awareness has two sources: a participant publishes, or someone outside the case publishes.
If the first has chance `p1` and the second `p2`, and they are independent, public awareness has chance `p1 + p2 − p1·p2`.
An embargo lowers `p1` and leaves `p2` as it is, and a lower `p1` gives a lower total whenever `p2` is less than 1.
Thus the direction of the claim follows from the structure, whatever the values are.
The walk cannot show it because it holds public awareness as one source, and no one can measure `p1` or `p2`, so neither is given a value.
The question: **what does case advice do with an authored rule whose claim rests on a premise that the chance model leaves out?**

## Decision Drivers

- The chance model does not change (ADR-0182, spike #6492).
- A check tests what the model can judge, so a failure means something about the rule or the model.
- A rule's author can state a premise the model leaves out, and the reader sees that premise in plain words.
- An assertion is not a way to excuse any failure: each premise is named, stated and fixed in one list.
- No judgement rests on a likelihood difference finer than a zone.

## Considered Options

- An authored rule asserts a desideratum under a named premise that the chance model leaves out, and the desideratum is not checked
- Keep every named desideratum checked, and list the failures as a blind spot that cites an open issue
- Check embargo rules on a reading of the walk among the futures in which the embargo is kept
- Remove the desideratum from the rules

## Decision Outcome

Chosen option: "An authored rule asserts a desideratum under a named premise that the chance model leaves out, and the desideratum is not checked", because the walk cannot judge the claim by construction, and a check that cannot pass says nothing about the rule.

1. **A rule can assert a desideratum.**
   Each desideratum a rule names is either checked, as ADR-0235 rule 9 decides, or asserted under a premise.
   An asserted desideratum is not checked at any position.
   The generated page and the option list show it as taken as given, with its premise in full.
2. **A premise comes from one fixed list.**
   Each premise on the list states, in plain words, what CVD practice holds and what the chance model leaves out.
   A rule cannot name a premise that is not on the list.
   The list starts with two premises:
   - An embargo makes publication less likely than no embargo would: it lowers the chance that a participant publishes and leaves the chance that someone outside the case publishes as it is. The chance model holds public awareness as one source, with the same weight with or without an embargo.
   - More time lets a vendor deploy a fix before the embargo ends. The chance model has no clock.
3. **The embargo rules assert `D ≺ P`.**
   The proposal and the acceptance of an embargo assert it under the first premise.
   The proposal and the acceptance of a revision assert it under both premises.
   Their other desiderata stay checked: the proposal and the acceptance of an embargo are still checked on the embargo before public (`E ≺ P`).
   The vendor's agreement to an embargo Invite (`pec.agree`) asserts `D ≺ P` as the acceptance of the same embargo or revision does: an agreement binds the participant not to publish.
4. **A blind-spot citation is for a gap, not a premise.**
   A rule cites an open issue only for a gap in the chance model that work could close.
   A premise the model leaves out on purpose is asserted, not cited.
5. **Case advice takes an agreement as given too.**
   Each participant's agreement to an embargo Invite is taken as given to improve the odds of `E ≺ P` and `D ≺ P` under the first premise, where the chance model does not read it (SHD-03-029).
   The chance model reads the Case Owner's agreement to a proposal on `E ≺ P` itself (MSM-07-037), so only `D ≺ P` is taken as given there.
   In the comparison of options, a desideratum taken as given ranks above the same zone not taken as given, so an agreement beats a decline, which binds no one and asserts nothing.

### Consequences

- Good, because each check that remains tests something the chance model can judge.
- Good, because the reader sees the premise behind each embargo rule, in plain words.
- Good, because chance, the baselines and the zones stay as ADR-0182 and ADR-0235 decide; the comparison of options changes only where an option is taken as given to advance a desideratum.
- Bad, because an asserted desideratum is never tested, so a wrong premise is caught only by a person.
  The fixed list keeps each premise in one place where a person reviews it.
- Neutral, because a chance model that holds publication by a participant and publication from outside the case as two sources could move the first premise from asserted to checked, with no value given to either source.
- Neutral, because a clock in the chance model (#6893) could move the second premise from asserted to checked.

## Validation

- A test holds that no asserted desideratum is checked, and that each premise a rule names is on the list.
- A test holds that the proposal and the acceptance of an embargo are still checked on `E ≺ P`.
- With the four rules asserting `D ≺ P`, no embargo rule fails or cites the embargo blind spot.

## Pros and Cons of the Options

### Assert a desideratum under a named premise

- Good, because the premise is stated where the rule is read.
- Bad, because the rules have two kinds of named desiderata.

### Keep the check, and cite an open issue

- Good, because every named desideratum reads one rule.
- Bad, because the cited issue can never close: the premise is left out on purpose, so no work fixes it.

### Check on a reading among the futures in which the embargo is kept

- Good, because it reuses the walk of spike #6492.
- Bad, because the reading still treats publication as a background event, so it does not measure what the embargo does.
- Bad, because its rises stay inside one zone, so no check passes on it.

### Remove the desideratum from the rules

- Good, because every named desideratum is checked.
- Bad, because the rules then hide the reason that a person proposes or extends an embargo.

## More Information

Decided by the maintainer in the plan-issue interview on #7245.
This record replaces one part of [ADR-0235](0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md) rule 9: an action rule for a state-changing action is an expectation on each desideratum it checks, and asserts the others.
The chance model is [ADR-0182](0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md), with [ADR-0234](0234-every-desideratum-takes-chance-from-the-current-model-the-2021-twelve-included.md).
The spike record is [Can a Chance Model See an Embargo's Protection?](../topics/measuring_cvd/embargo_protection_chance.md).
The build rulings are in `notes/case-advice-goal-by-goal.md`.
