---
status: accepted-provisional
status_override: >-
  Revision 3 edited in place for #7125, whose approach asks to "amend ADR-0226,
  ADR-0228 and ADR-0230 where a rule depends on authored rules compared with
  bands": the terms-goal rules sit beside ADR-0235's goal-by-goal case advice.
date: 2026-12-03
created: 2026-12-03
updated: 2026-12-10
revision: 3
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the planning interview of Issue #6715; ADR-0180; ADR-0182;
  ADR-0216; ADR-0220; ADR-0235; specs/vultron-protocol-spec.yaml VP-05, VP-14
informed: []
stakeholder_type: [project-contributor]
---

# An Embargo Proposal and Its Answer Are Judged by Their Terms

## Context and Problem Statement

The authored action rule "the Case Owner rejects a proposed embargo or revision" gives the reason "Coordination; rejection is rarely the advised answer", with the docs' terms advice, and names no desideratum ([ADR-0216](archived/0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md)).
The comparison therefore shows it as an unscored rule.

Two different actors answer a proposal.
The Case Owner decides whether the embargo enters the case at all (`em.accept` or `em.reject`), which changes the case's EM state for every participant ([ADR-0180](archived/0180-the-case-owner-adds-an-embargo-to-the-case-and-answers-a-proposal-by-pointing-at-it.md)).
Each participant answers its own Invite (`pec.agree` or `pec.decline`), which decides only whether that participant is bound; the embargo stays in the case for everyone else.
The CASE_MANAGER relays the proposals and answers and records them, and decides neither.

Whether a rejection is good depends on the proposal's terms: when the embargo would end, compared with the alternatives the case holds.
The chance models that case advice walks hold the order of events and no time ([ADR-0182](0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md)), so every proposal looks the same to them.
The measures have one terms measure, the embargo duration divided by the time until the last vendor's fix is ready.
It is read after the case, and it judges the whole embargo, not one answer.

The docs already advise on terms.
An embargo should be as short as possible (VP-05-008).
A Receiver that finds a proposal too short does better to accept it and propose a longer revision, because when no fix is available any embargo is better than none (`docs/topics/process_models/em/defaults.md`).
Once a fix is ready, an embargo should be brief, though a short one can still let a downstream vendor sync its fix or let deployers deploy (`docs/topics/process_models/em/negotiating.md`).

How do the measures judge the Case Owner's decision on an embargo proposal, and a proposal, by the proposal's terms?

## Decision Drivers

- A rule must have a reason, and the Case Owner's reject rules should name a goal that a measure can check.
- The Case Owner's decision and a participant's consent answer have different consequences, so one mark cannot judge both.
- The ledger records every proposal with its end time, so an answer's terms are known when it is made.
- Rejection is rarely the advised answer while some vendor's fix is not ready yet, and often the right one once every fix is ready.
- The case does not record why an extension or a shortening was asked for, so a decision that turns on why, or on how long, must get no mark.
- An embargo that ends more than one year after it is accepted goes against a stated rule (VP-05-002), which needs no context.
- Once every fix is ready, an embargo should prepare to end soon (VP-14-008), so a long extension then is bad, but how long is too long differs between communities.
- Case advice and its chance models stay as they are.

## Considered Options

- A terms check marks each decision when it is made
- The after-the-case duration ratio is the only terms measure
- The chance models gain time, so case advice scores terms

## Decision Outcome

Chosen option: "A terms check marks each decision when it is made", because it marks the decision the rules name, from dates the ledger already holds, and needs no clock in the chance models.

The decision has five parts.

1. **The terms check is a path preference, not a case-advice desideratum.**
   It reads each Case Owner decision on an embargo proposal, and each proposal, in the case event history, with the proposal's end time and the end times it competes with.
   It gives the decision one mark: good, bad or no mark.
   It marks a decision already made, and recommends nothing ahead of time.
   The chance models hold no time, so case advice does not judge it against chance, and its chance models do not change.
2. **The decisions it marks are the Case Owner's decision on a proposal or a revision, and a proposal.**
   The Case Owner's decision is `em.accept` or `em.reject`; a proposal is any participant's `em.propose`.
   A participant's answer to its own Invite (`pec.agree` or `pec.decline`) is not marked by the terms check: it does not decide whether the case has an embargo, and case advice is to score it as a consent option (#6677).
   An extension is a proposal that ends later than its baseline, and a shortening is one that ends earlier; a proposal is judged against the embargo in force at the ledger entry its `ledgerPosition` names (SYNC-18-001), which states what its proposer could see, and the Case Owner's decision against the embargo in force at the decision.
3. **"Every fix is ready" means every vendor of the case is at `VF`.**
   A vendor is at `VF` only when every planned fix for its affected products is ready ([ADR-0220](0220-affected-products-live-on-the-vendors-participant-record-as-authored-status-claims-and-fix-readiness-stays-binary.md)), so a partly fixed vendor's fix is not ready yet.
   The check reads each vendor's fix readiness as it stands at the decision, and for a proposal as it stands at the entry its `ledgerPosition` names.
4. **The mark follows the terms advice of the EM docs and specs, and only where they settle it from facts the case holds.**
   A decision that turns on why, or on how long, gets no mark, because the case does not record why a change was asked for.
   Proposing and accepting a change take the same mark.
   While some vendor's fix is not ready yet, rejecting the only proposal is bad and accepting it is good, because any embargo is better than none.
   In that window a reasonable extension is good to propose or accept and bad to reject (VP-14-009): it is reasonable when it is small next to the first embargo's length, or when a quorum of participants agreed to it (VP-14-016).
   The small-extension share and the quorum are parameters; this codebase sets them, and their production values are open.
   Once every vendor's fix is ready, rejecting the only proposal is good (VP-14-007), a shortening is good and rejecting one is bad (VP-14-008), and an extension that adds more than an extension threshold is bad.
   The extension threshold is a parameter, and having one is the requirement: its value depends on the community, and this codebase sets it.
   With no embargo in force, the Case Owner should accept the open proposal that ends earliest and resolve the rest as extensions (EP-08-001): its decision on that one is judged as a decision on a first proposal, and its decision on any other gets no mark.
   Open revisions are decided one at a time, earliest-ending first (EP-08-005), and among the revisions open against one embargo only the first rejection is marked.
   Terms that end more than one year after the decision are bad at any time (VP-05-002), and that mark overrides every other rule.
   VP-05-002 counts the year from acceptance, so for a proposal its own time stands in for the acceptance.
   The current marks, and the threshold's value, are in the specs and notes that cite this record.
5. **The Case Owner's reject rules and the "propose shorter terms" rule name the terms goal as their reason.**
   The Case Owner's accept rule keeps its case-advice desiderata, and the vendor's `pec.decline` rule gets its own reason, because the terms check never marks a consent answer.
   A rule may name, in place of desiderata, a path preference that the case shadow tool reads from a case's own dates; [ADR-0235](0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md) sorts every other authored rule into a good practice or an expectation.
   A position of the chance model holds no dates, so the terms check leaves a terms-goal rule undecided there.

### Consequences

- Good, because the Case Owner's reject rules are no longer unscored.
- Neutral, because a participant's `pec.decline` rule stays unscored until case advice judges consent options (#6677), with a reason of its own in place of the Case Owner's reject reason.
- Good, because the mark states the EM docs' advice, so a case that follows the docs scores well.
- Good, because a decision that turns on context the case does not hold is not faulted.
- Neutral, because the extension threshold is a parameter whose value is a community's choice, not part of this decision.
- Neutral, because case advice and its chance models do not change.
- Bad, because a position of the chance model holds no dates, so a terms-goal rule's mark is seen only on a real case.
- Bad, because the 90-day justification rule (VP-05-021) is not checked: whether a reason justifies the length is a judgment the measures cannot make.

## Validation

The requirements that carry each part name their tests.
A test marks one decision of each kind in the plan note's table, both while some vendor's fix is not ready yet and once every vendor's fix is ready: among them rejecting the only proposal (bad, then good), an extension below and above the threshold once every fix is ready (no mark, then bad), a shortening once every fix is ready (good), and terms past one year (bad).
A test also asserts that a participant's `pec.decline` gets no terms mark, and that a decision the table does not name gets no mark.
A test works through several open proposals: accepting the one that ends earliest with no embargo in force is good while some vendor's fix is not ready yet, accepting a later-ending one gets no mark unless its terms are past one year, a proposal whose `ledgerPosition` names an entry with no embargo in force is a first proposal, and only the first rejection among several revisions is marked.

## Pros and Cons of the Options

### A terms check marks each decision when it is made

- Good, because it marks the decision itself, at the moment it is made.
- Good, because it reads only facts the ledger already records.
- Bad, because it is a second kind of goal beside the case-advice desiderata, which the case shadow tool must check apart from the expectations.

### The after-the-case duration ratio is the only terms measure

- Good, because it already exists, so only the rules' reason changes.
- Bad, because it judges the whole embargo after the case, so no single decision ever gets a mark.
- Bad, because a rule that names it claims nothing about the move it advises.

### The chance models gain time, so case advice scores terms

- Good, because case advice would judge every decision against chance, and the rules could be checked at every position.
- Bad, because the models would need durations and an expected time to fix, which the case does not record and which no single choice fits.
- Bad, because it is a rewrite of the chance models that every desideratum depends on.

## More Information

The plan note `notes/embargo-terms.md` holds the rulings with their reasons, the marks for each decision, the extension threshold, the order of the work and the requirement text that each Task adds.
The Tasks that carry this decision are children of Epic #6721.
The planning of Idea #6928 added the reasonable extension, measured by its size against the first embargo's length and by a quorum of participants' agreement, and left the justification unjudged.
