---
title: "Embargo Terms: Judging an Answer to an Embargo Proposal"
status: draft
kind: plan
tracks:
  - "#6715"   # idea: a desideratum judges an embargo's terms
  - "#6925"   # the history records rejections, cancellations and end times
  - "#6926"   # the terms check and its verdicts
  - "#6927"   # the Case Owner's reject rules name the terms goal
  - "#6677"   # move advice scores a participant's consent answers
  - "#6928"   # idea: weigh an extension by size and consent
  - "#6559"   # the history records embargo proposals
  - "#5637"   # an embargo carries a justification
  - "#6721"   # epic: desiderata beyond event order
description: >
  The plan for ADR-0230: a terms check judges each Case Owner decision on an embargo
  proposal, and each counter-proposal, when it is made, from the end times the ledger
  records, as a path preference beside move advice. Every fix is ready when every
  vendor is at VF; a choice that needs judgement gets no verdict while a vendor is
  trailing; terms past one year are egregious. It judges the Case Owner's decision and
  counter-proposals, not a participant's consent answer. The Case Owner's reject rules
  name the terms goal. Holds each ruling with its reason, the verdict table, the order
  of the work and the requirement text each Task adds.
related_specs:
  - specs/case-event-history.yaml
  - specs/case-shadow.yaml
  - specs/vultron-protocol-spec.yaml
related_notes:
  - notes/case-event-history.md
  - notes/affected-products.md
  - notes/case-completion.md
  - notes/embargo-ending-basis.md
related_adrs:
  - docs/adr/0230-an-embargo-proposal-is-judged-by-its-terms-when-it-is-answered.md
  - docs/adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md
  - docs/adr/0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md
  - docs/adr/0220-affected-products-live-on-the-vendors-participant-record-as-authored-status-claims-and-fix-readiness-stays-binary.md
relevant_packages:
  - vultron.measure
  - vultron.shadow
---

# Embargo Terms: Judging an Answer to an Embargo Proposal

The measures judge each Case Owner decision on an embargo proposal, and each
counter-proposal, by the proposal's terms when the answer is made (ADR-0230).
A participant's consent answer is not judged here. None of this is built yet.

## Rulings and Their Reasons

- **The check judges the Case Owner's decision, not a participant's consent.**
  It judges `em.accept`, `em.reject` and a counter-proposal (`em.propose`), and
  never `pec.agree` or `pec.decline`. Reason: the Case Owner decides whether the
  embargo enters the case at all (ADR-0180), for everyone. A participant's answer
  to its own Invite decides only whether that participant is bound, so the
  reasons below do not hold for it; move advice is to score it as a consent move
  (#6677). The CASE_MANAGER relays and records, and decides neither.
- **The check judges the answer when it is made.** Reason: the Case Owner's
  reject rules name a decision, and the after-the-case duration ratio judges the
  whole embargo, so no single answer gets a verdict from it.
- **It is a path preference, not a move-advice desideratum.** Reason: the chance
  models hold event order and no time (ADR-0182), so every proposal looks the
  same to move advice. Adding time to them is a research job, and they stay as
  they are.
- **The check reads the ledger's own dates.** Reason: each `EmbargoEvent` carries
  its `end_time`, and the ledger records every proposal, so nothing new is sent
  or stored. The deriver already reads end times; only the projection's events
  must carry them.
- **"Every fix is ready" means every vendor is at `VF`.** Reason: `VF` already
  means every planned fix for the vendor's affected products is ready (ADR-0220),
  so a partly fixed vendor is trailing, and it still needs the embargo.
- **While a vendor is trailing, rejecting the only proposal counts against the
  answerer.** Reason: when no fix is available, any embargo is better than none;
  a Receiver that finds the proposal too short accepts it and proposes a longer
  revision (`docs/topics/process_models/em/defaults.md`).
- **Once every vendor is at `VF`, rejecting a proposal or an extension counts
  for the answerer and accepting is not penalized.** Reason: at Fix Ready a
  participant should reject a pending proposal (VP-14-007), but a short embargo
  can still let a downstream vendor sync its fix or deployers deploy
  (`docs/topics/process_models/em/negotiating.md`, "Counterexamples").
- **Once every vendor is at `VF`, rejecting a shortening counts against the
  answerer.** Reason: an embargo in force at Fix Ready should prepare to end
  soon (VP-14-008), and a shortening does that.
- **While several proposals are open, the shortest one should be accepted.**
  So rejecting the shorter one while a vendor is trailing counts against the
  answerer, and rejecting the longer one gets no verdict. Reason: participants
  should accept the shortest open proposal and propose the rest as revisions
  (`docs/topics/process_models/em/defaults.md`, "Resolving Proposals and
  Revisions"); once every vendor is at `VF`, either rejection counts for the
  answerer (VP-14-007).
- **A choice that needs judgement gets no verdict while a vendor is trailing.**
  Rejecting an extension or a shortening are such choices. Reason: participants
  should accept a *reasonable* extension for a trailing vendor (VP-14-009) and
  may propose one (VP-14-014); whether the trailing vendor needs the extra time,
  or would lose time it needs, is a judgement the case cannot check.
- **Terms that end more than one year after the answer are egregious at any
  time.** Reason: VP-05-002 states the limit, so the verdict needs no judgement.
  The year counts from the answer's commit stamp, the time the terms would have
  been accepted.
- **The 90-day justification rule is not read.** Reason: VP-05-021 asks for a
  justification past 90 days, but no record holds one until #5637 adds it.

## The Verdict for Each Situation

Each row is the Case Owner's decision, except the counter-proposal row, which
any participant can make. "Trailing" means some vendor of the case is not at
`VF` at the answer. "One year" means the terms end more than one year after the
answer.

| Situation | While a vendor is trailing | Once every vendor is at `VF` |
|---|---|---|
| Reject the only proposal, no embargo in force | against | for |
| Accept a proposal or revision | for | no verdict |
| Reject an extension | no verdict | for |
| Reject a shortening | no verdict | against |
| Reject a proposal while a shorter one stays open | no verdict | for |
| Reject the shorter proposal while a longer one stays open | against | for |
| Counter-propose shorter terms against terms past one year | for | for |
| Reject terms past one year | for | for |
| Accept terms past one year | against | against |

A row about terms past one year takes precedence over the rows above it.

## Means Decided Without a Ruling

- **The check reads commit stamps.** The answer's time is its entry's commit
  stamp, on the CASE_MANAGER's clock (CLP-14-003), as the sibling measures do.
- **Fix readiness is read at the answer's log index.** A `VF` that comes later
  does not change the verdict.
- **The generated action-rules page shows a terms-goal rule as undecided.** A
  position holds no dates, as it holds no consent state for a PEC part
  (SHD-06-007). The case shadow tool scores the rule from a real case's dates.

## Order of the Work

1. The proposal event (#6559), then rejections, cancellations and end times
   in the projection (#6925).
2. The terms check (#6926) follows step 1.
3. The action rules and the case shadow tool (#6927) follow step 2.
4. Weighing an extension by its size and by consent (#6928) is a later Idea.

## Requirement Text the Work Adds

IDs are proposals; each Task takes the next free ID in the named group.

### The projection (case-event-history, CEH-04)

- The layer MUST emit an embargo-proposed event for each embargo register entry
  that enters `PROPOSED`, naming the entry, its proposer, its end time and the
  embargo it would replace, if any.
- The layer MUST emit an embargo-rejected event and an embargo-cancelled event
  for each entry that leaves `PROPOSED` that way, naming the entry and the actor
  whose entry recorded it.
- An embargo start event MUST carry the started embargo's end time.

### The terms check (case-event-history, a new path-preference group)

- The measures MUST give each Case Owner decision on an embargo proposal, and
  each counter-proposal, one terms verdict: for the answerer, against it, or
  none, as § "The Verdict for Each Situation" gives it.
- The terms check MUST treat a vendor as trailing when it is not at `VF` at the
  answer's log index.
- The terms check MUST treat terms as egregious when they end more than one year
  after the answer's commit stamp (VP-05-002).
- The terms check MUST NOT read a justification for terms past 90 days.
- The terms check MUST NOT judge a participant's answer to its own Invite.

### The action rules (case-shadow, SHD-05 and SHD-06)

- An authored action rule MAY name a path preference as its reason, in place of
  a desideratum from the move-advice list.
- The comparison MUST judge a rule that names the terms goal on the terms
  verdict of the answer the rule names, read from the case's own dates.
- The generated page MUST show a rule that names the terms goal as undecided.
- The carried-over Case Owner reject rules MUST name the terms goal.
- The vendor's `pec.decline` rule MUST NOT reuse the Case Owner's reject reason;
  it stays unscored until move advice scores consent moves (#6677).
