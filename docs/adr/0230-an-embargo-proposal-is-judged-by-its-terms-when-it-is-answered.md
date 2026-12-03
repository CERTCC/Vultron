---
status: proposed
date: 2026-12-03
created: 2026-12-03
updated: 2026-12-03
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the planning interview of Issue #6715; ADR-0182; ADR-0200;
  ADR-0216; ADR-0220; specs/vultron-protocol-spec.yaml VP-05, VP-14
informed: []
stakeholder_type: [project-contributor]
---

# An Embargo Proposal Is Judged by Its Terms When It Is Answered

## Context and Problem Statement

The authored action rule "the Case Owner rejects a proposed embargo or revision" gives the reason "Coordination; rejection is rarely the advised answer", with the docs' terms advice, and names no desideratum ([ADR-0216](0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md)).
The comparison therefore shows it as an unscored rule.

Two different actors answer a proposal.
The Case Owner decides whether the embargo enters the case at all (`em.accept` or `em.reject`), which changes the case's EM state for every participant ([ADR-0180](0180-the-case-owner-adds-an-embargo-to-the-case-and-answers-a-proposal-by-pointing-at-it.md)).
Each participant answers its own Invite (`pec.agree` or `pec.decline`), which decides only whether that participant is bound; the embargo stays in the case for everyone else.
The CASE_MANAGER relays the proposals and answers and records them, and decides neither.

Whether a rejection is good depends on the proposal's terms: when the embargo would end, compared with the alternatives the case holds.
The chance models that move advice walks hold the order of events and no time ([ADR-0182](0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md)), so every proposal looks the same to them.
The measures have one terms measure, the embargo duration divided by the time until the last vendor's fix is ready.
It is read after the case, and it judges the whole embargo, not one answer.

The docs already advise on terms.
An embargo should be as short as possible (VP-05-008).
A Receiver that finds a proposal too short does better to accept it and propose a longer revision, because when no fix is available any embargo is better than none (`docs/topics/process_models/em/defaults.md`).
Once a fix is ready, an embargo should be brief, though a short one can still let a downstream vendor sync its fix or let deployers deploy (`docs/topics/process_models/em/negotiating.md`).

How do the measures judge the Case Owner's decision on an embargo proposal, and a counter-proposal to it, by the proposal's terms?

## Decision Drivers

- A rule must have a reason, and the Case Owner's reject rules should name a goal that a measure can check.
- The Case Owner's decision and a participant's consent answer have different consequences, so one verdict cannot judge both.
- The ledger records every proposal with its end time, so an answer's terms are known when it is made.
- Rejection is rarely the advised answer while a vendor still needs time to fix, and often the right one once every fix is ready.
- Whether a vendor that is still fixing needs a longer embargo is a judgement the case cannot check, so the measure must not fault it.
- An embargo that ends more than one year after it is accepted goes against a stated rule (VP-05-002), which needs no judgement.
- Move advice and its chance models stay as they are.

## Considered Options

- A terms check judges each answer when it is made
- The after-the-case duration ratio is the only terms measure
- The chance models gain time, so move advice scores terms

## Decision Outcome

Chosen option: "A terms check judges each answer when it is made", because it judges the decision the rules name, from dates the ledger already holds, and needs no clock in the chance models.

The decision has five parts.

1. **The terms check is a path preference, not a move-advice desideratum.**
   It reads each Case Owner decision on an embargo proposal, and each counter-proposal, in the case event history, with the proposal's end time and the end times it competes with.
   It gives the answer one verdict: for the answerer, against the answerer, or no verdict.
   The chance models hold no time, so move advice does not band it, and its chance models do not change.
2. **The answers it judges are the Case Owner's decision on a proposal or a revision, and a counter-proposal.**
   The Case Owner's decision is `em.accept` or `em.reject`; a counter-proposal is any participant's `em.propose` that answers an open proposal or the embargo in force.
   A participant's answer to its own Invite (`pec.agree` or `pec.decline`) is not judged by the terms check: it does not decide whether the case has an embargo, and move advice is to score it as a consent move (#6677).
   An extension is a revision that ends later than the embargo in force; a shortening is one that ends earlier.
3. **"Every fix is ready" means every vendor of the case is at `VF`.**
   A vendor is at `VF` only when every planned fix for its affected products is ready ([ADR-0220](0220-affected-products-live-on-the-vendors-participant-record-as-authored-status-claims-and-fix-readiness-stays-binary.md)), so a partly fixed vendor is trailing.
   The check reads each vendor's fix readiness as it stands at the answer.
4. **The verdict follows the terms advice of the EM docs.**
   While a vendor is trailing, the Case Owner's rejecting the only proposal counts against it, and accepting counts for it.
   Once every vendor is at `VF`, rejecting a proposal or an extension counts for the Case Owner, and accepting is not penalized (VP-14-007).
   Rejecting a shortening then counts against the Case Owner, because an embargo in force should prepare to end soon (VP-14-008).
   A choice that needs judgement gets no verdict while a vendor is trailing: rejecting an extension, or rejecting a shortening, because whether an extension is reasonable for a trailing vendor is a judgement (VP-14-009).
   Terms that end more than one year after the answer are egregious at any time: rejecting them counts for the answerer, and accepting them counts against it.
   The current verdict for each situation is in the specs and notes that cite this record.
5. **The Case Owner's reject rules name the terms goal as their reason.**
   This extends ADR-0216, whose rules name desiderata from the move-advice list: a rule may also name a path preference that the case shadow tool reads from a case's own dates.
   A position holds no dates, so the generated action-rules page shows a terms-goal rule as undecided.

### Consequences

- Good, because the Case Owner's reject rules are no longer unscored.
- Neutral, because a participant's `pec.decline` rule stays unscored until move advice scores consent moves (#6677).
- Good, because the verdict states the EM docs' advice, so a case that follows the docs scores well.
- Good, because a vendor's judgement about needing more time is not faulted.
- Neutral, because move advice and its chance models do not change.
- Bad, because the generated action-rules page cannot score a terms-goal rule, so its verdict is seen only on a real case.
- Bad, because the 90-day justification rule (VP-05-021) is not checked: no record holds a justification.

## Validation

The requirements that carry each part name their tests.
A test judges one Case Owner decision of each kind: rejecting the only proposal while a vendor is trailing (against) and once every vendor is at `VF` (for); accepting once every vendor is at `VF` (no verdict); rejecting an extension while a vendor is trailing (no verdict); rejecting a shortening once every vendor is at `VF` (against); rejecting and accepting terms that end more than one year out; and a counter-proposal of shorter terms against terms that end more than one year out (for).
A test also asserts that a participant's `pec.decline` gets no terms verdict.

## Pros and Cons of the Options

### A terms check judges each answer when it is made

- Good, because it judges the decision itself, at the moment it is made.
- Good, because it reads only facts the ledger already records.
- Bad, because it is a second kind of goal beside the move-advice desiderata, which the action-rule comparison must handle.

### The after-the-case duration ratio is the only terms measure

- Good, because it already exists, so only the rules' reason changes.
- Bad, because it judges the whole embargo after the case, so no single answer ever gets a verdict.
- Bad, because a rule that names it claims nothing about the move it advises.

### The chance models gain time, so move advice scores terms

- Good, because move advice would band every answer, and the generated page would score the rules.
- Bad, because the models would need durations and an expected time to fix, which the case does not record and which no single choice fits.
- Bad, because it is a rewrite of the chance models that every desideratum depends on.

## More Information

The plan note `notes/embargo-terms.md` holds the rulings with their reasons, the verdict for each situation, the order of the work and the requirement text that each Task adds.
The Tasks that carry this decision are children of Epic #6721.
A later Idea weighs an extension by its size against the embargo's original length and by how many participants have agreed to it, and reads the justification that #5637 adds to an embargo, so the 90-day rule can be checked.
