---
status: proposed
date: 2026-12-08
created: 2026-12-08
updated: 2026-12-08
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; Epic #6989; Task #7113; Issue #6990; ADR-0182; ADR-0200;
  docs/topics/measuring_cvd/ (judging a case against chance, a random walk
  through CVD states)
informed: []
partially_supersedes: [0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md]
stakeholder_type: [project-contributor]
---

# Every Desideratum Takes Chance From the Current Model, the 2021 Twelve Included

## Context and Problem Statement

[ADR-0182](0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md) takes each desideratum's chance baseline from the smallest model that holds its events.
Under that rule, the twelve desiderata of the 2021 report take chance from the six-event case-state model, and every other desideratum takes it from the one-vendor or the two-vendor joint model.

So the measures read two chance models side by side.
A vendor's score adds a sequence score over the six-event model to a walk score over the one-vendor model, the desideratum status reads the twelve from one model and the rest from the other, and case advice weighs the twelve against a model that cannot see report handling or the embargo.
The same ordering can then have two baselines: $F \prec P$ is 1/9 over the six-event model and less than a tenth of that over the one-vendor model.

The maintainer has ruled that the twelve are not special: "There is nothing special about the twelve compared to the others. We should just have a set of desiderata, and they should be counted the same." ([#6990](https://github.com/CERTCC/Vultron/issues/6990#issuecomment-7519608179))

The question: **which model gives the twelve their chance, and does the six-event model still score anything?**

## Decision Drivers

- Every desideratum counts the same, whatever report first listed it (#6990).
- A vendor's score, its desiderata's statuses, case advice and the advice bands read one baseline for each desideratum, from one walk.
- The model reflects the project's current understanding of the process, which is the joint model of report management, case state and embargo.
- The principle of indifference is a reasonable starting place for a process that no one directs, and the pages do not claim more for it than that.
- The 2021 report stays readable as it was written.

## Considered Options

- Take chance from the current model for every desideratum, the twelve included, and keep the six-event model only for the pages that show the 2021 report.
- Keep the smallest-model rule of ADR-0182, so the twelve stay on the six-event model.
- Score the twelve on both models, and show both.

## Decision Outcome

Chosen option: "Take chance from the current model for every desideratum, the twelve included", because it is the only option that counts every desideratum the same way, from one walk.

1. **One chance model for every desideratum.**
   A desideratum takes its chance from the current model of the process: the one-vendor joint model, or the two-vendor joint model for a desideratum that relates two vendors.
   The twelve desiderata of the 2021 report are stated for one vendor and take their chance from the one-vendor model, like every other desideratum that names at most one vendor.
   This replaces ADR-0182 rule 2, "the smallest model that holds the desideratum", for the twelve; every other part of ADR-0182 stands.
2. **The six-event model scores nothing.**
   No baseline, weight, score, status or advice comes from the six-event case-state model.
   A vendor's case-state sequence stays the input of the walk, because the walk's state is read from it, but the sequence is not scored on its own.
3. **The 2021 report's numbers stay where they show the report.**
   The pages that show the 2021 report as written keep the report's six-event baselines, and the page that compares the twelve's 2021 baselines with their current ones computes both.
4. **Indifference is a starting place, not a result.**
   The walk gives each allowed next event the same chance because that is a reasonable starting place for a process that no one directs.
   The pages say so, and claim no further justification for it.
5. **The walk follows the report's history.**
   A vendor's fix is allowed only once its report has passed through RM Accepted, and each vendor's model state records whether it has.
   CSB-18-001's state check is sound but not complete: a report Deferred or Closed passes it whether or not it was ever Accepted, while its rationale is that a fix needs an accepted report.
   The chance model follows that rationale ([#7113](https://github.com/CERTCC/Vultron/issues/7113#issuecomment-7526044848)); the protocol's runtime check is unchanged.

### Consequences

- Good, because every desideratum is counted the same, and an ordering has one baseline.
- Good, because a vendor's end part is one walk, so its best and worst are exact, not a bound added up from two models.
- Good, because the twelve now see report handling and the embargo: a fix waits for the report to pass through Accepted, so each of the twelve that orders a fix or a deployment is rarer by chance.
- Good, because a report closed without ever being accepted allows no fix, so case advice does not favor closing a report that was never validated.
- Bad, because the twelve's baselines change from those the 2021 report published, so a reader must look to the comparison table to relate the two.
- Bad, because a model state holds one more fact for each vendor, whether its report has passed through Accepted, so the joint models have more states.
- Neutral, because $D \prec P$ and $F \prec P$ stay the two rarest of the twelve in both models, though the order below them changes.

## Validation

The decision is confirmed when every desideratum's model is a joint model, no walk reaches a fix whose report never passed through Accepted, the case score and the desideratum status read every desideratum from one walk, and the page "Judging a Case Against Chance" shows each of the twelve's 2021 baseline beside its current one from computed values.

## Pros and Cons of the Options

### Take chance from the current model for every desideratum

- Good, because one walk serves every desideratum, and the twelve are rows of one catalog.
- Bad, because the twelve's published 2021 baselines no longer score a case.

### Keep the smallest-model rule

- Good, because the twelve keep the baselines the 2021 report published.
- Bad, because the measures read two chance models, an ordering can have two baselines, and the twelve stay a class apart, against the maintainer's ruling on #6990.

### Score the twelve on both models

- Good, because nothing is lost from either model.
- Bad, because two scores for one desideratum count it twice or make a reader choose, and the measures still read two models.

## More Information

The chance model, the walk and the other rules of ADR-0182 stand: one indifference walk, an incomplete case scored through its completions, a vendor's score in an end part and an embargo part ([ADR-0200](archived/0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md)), and path preferences as counts.
The 2021 report's walk is on the Measuring CVD page [A Random Walk through CVD States](../topics/measuring_cvd/random_walk.md).
