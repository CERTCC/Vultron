---
title: "Embargo Terms: Marking a Decision on an Embargo Proposal"
status: draft
kind: plan
tracks:
  - "#6715"   # idea: a desideratum judges an embargo's terms
  - "#6925"   # the history records rejections, cancellations and end times
  - "#6926"   # the terms check and its marks
  - "#6927"   # the Case Owner's reject rules name the terms goal
  - "#6677"   # case advice scores a participant's consent answers
  - "#6928"   # idea: weigh an extension by size and consent
  - "#7123"   # the reasonable extension: small, or agreed by a quorum
  - "#6559"   # the history records embargo proposals
  - "#5637"   # an embargo carries a justification (not judged here)
  - "#6970"   # epic: each Case Owner decision on a proposal marked by its terms
description: >
  The plan for ADR-0230: a terms check marks each Case Owner decision on an
  embargo proposal, and each proposal, good, bad or no mark when it is made,
  from the end times the ledger records, as a path preference beside case
  advice. Every fix is ready when every vendor is at VF. A decision that turns
  on why or how long gets no mark; terms past one year are bad; before every
  fix is ready, a reasonable extension (small, or agreed by a quorum) is good
  to propose or accept and bad to reject; once every fix is ready, an
  extension longer than a parameter (30 days here) is bad. It never marks a
  participant's consent answer, nor judges a justification. Holds each ruling with its
  reason, the marks table, the order of the work and the requirement text each
  Task adds.
related_specs:
  - specs/case-event-history.yaml
  - specs/case-shadow.yaml
  - specs/vultron-protocol-spec.yaml
related_notes:
  - notes/case-event-history.md
  - notes/affected-products.md
  - notes/case-completion.md
  - notes/embargo-ending-basis.md
  - notes/embargo-lifecycle.md
related_adrs:
  - docs/adr/0230-an-embargo-proposal-and-its-answer-are-judged-by-their-terms.md
  - docs/adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md
  - docs/adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md
  - docs/adr/0220-affected-products-live-on-the-vendors-participant-record-as-authored-status-claims-and-fix-readiness-stays-binary.md
relevant_packages:
  - vultron.measure
  - vultron.shadow
---

# Embargo Terms: Marking a Decision on an Embargo Proposal

The measures mark each Case Owner decision on an embargo proposal, and each
proposal, by its terms when it is made (ADR-0230).
A participant's consent answer is not judged here. None of this is built yet.

## Rulings and Their Reasons

- **The check marks the Case Owner's decision and proposals, not a
  participant's consent.** It marks `em.accept`, `em.reject` and `em.propose`,
  and never `pec.agree` or `pec.decline`. Reason: the Case Owner decides whether
  the embargo enters the case at all (ADR-0212), for everyone. A participant's
  answer to its own Invite decides only whether that participant is bound, so
  the reasons below do not hold for it; case advice is to score it as a consent
  option (#6677). The CASE_MANAGER relays and records, and decides neither.
- **The check marks a decision when it is made: good, bad or no mark.** Reason:
  the after-the-case duration ratio judges the whole embargo, so no single
  decision gets a mark from it. The check does not recommend anything ahead of
  time.
- **It is a path preference, not a case-advice desideratum.** Reason: the chance
  models hold event order and no time (ADR-0182), so every proposal looks the
  same to case advice. Adding time to them is a research job, and they stay as
  they are.
- **The check reads the ledger's own dates.** Reason: each `EmbargoEvent` carries
  its `end_time`, and the ledger records every proposal, so nothing new is sent
  or stored. The deriver already reads end times; only the projection's events
  must carry them.
- **"Every fix is ready" means every vendor is at `VF`.** Reason: `VF` already
  means every planned fix for the vendor's affected products is ready (ADR-0220).
  A partly fixed vendor's fix is not ready yet, and it still needs the embargo.
- **A decision that turns on why, or on how long, gets no mark.** Reason: the
  case does not record why an extension or a shortening was asked for. A vendor
  may need time to fix, a deployer time to deploy, or the request may be
  padding. The check marks only what the docs and specs settle from the facts
  the case holds, and anything the table below does not name gets no mark.
- **Proposing and accepting take the same mark.** Reason: when proposing a
  change is bad, accepting it is bad too, and the same holds for good.
- **While some vendor's fix is not ready yet, rejecting the only proposal is
  bad and accepting it is good.** Reason: when no fix is available, any embargo
  is better than none; a Receiver that finds the proposal too short accepts it
  and proposes a longer revision (`docs/topics/process_models/em/defaults.md`).
- **Once every vendor's fix is ready, rejecting the only proposal is good and
  accepting it gets no mark.** Reason: at Fix Ready a participant should reject
  a pending proposal (VP-14-007), but a short embargo can still let a downstream
  vendor sync its fix or deployers deploy
  (`docs/topics/process_models/em/negotiating.md`, "Counterexamples").
  VP-14-007 allows that brief embargo (VP-06-008), but the case does not record
  whether a proposal is one, so the reject mark follows the main rule.
- **While some vendor's fix is not ready yet, a reasonable extension is good to
  propose or accept, and bad to reject; any other extension gets no mark.**
  Reason: participants should accept a *reasonable* extension so a vendor can
  finish its fix (VP-14-009) and may propose one (VP-14-014). The case does not
  record why an extension was asked for, so the check counts an extension as
  reasonable only on two facts it holds: the extension is small, or a quorum
  of participants agreed to it. An extension that is neither may still meet a
  real vendor need, so it gets no mark.
- **An extension is small when the time it adds in total is at most a share of
  the first embargo's length.** The total runs from the end time the case's
  first activated embargo was accepted with to the extension's end time; the
  length runs from that embargo's start to that same end time. The start is the
  one its register entry holds, the moment the activation accepted it, not a
  start its proposal stated (VP-05-003). Later revisions change neither.
  Reason: an extra week on a five-month embargo is a small change, and an
  extra month on a one-week embargo is a large one. Counting the
  total, not each step, keeps a run of small extensions from each being marked
  good on the way to a long embargo. The cost is that a late one-week extension
  on an embargo already extended gets no mark in place of good.
- **The small-extension share is a parameter; this prototype sets it to
  one-quarter.** The protocol's docs give no figure for a reasonable extension:
  on a 90-day embargo one-quarter allows about three weeks, and on a 45-day one
  about eleven days, below the 30-day extension threshold either way. The value
  is a choice of this prototype, not a protocol rule.
- **An extension a quorum of participants agreed to is reasonable (VP-14-016).**
  The protocol states the rule and leaves the quorum's size open, as it does for
  the quorum of vendors whose fixes are ready (VP-09-007). Reason: the
  participants' answers are an input to judging the Case Owner's decision, not
  a decision the check marks; scoring a participant's own answer is #6677.
- **This prototype's quorum is every participant except the Case Owner and any
  participant whose only role is CASE_MANAGER, each with an `AGREED` consent row
  for the proposal at the decision's log index.** Reason: "everyone agreed" is a
  fact the consent rows hold exactly, and a share would be a second number with
  no basis in the docs. A participant that never answered has not agreed, so
  silence cannot make a rejection bad. The CASE_MANAGER relays and never
  answers, so counting it would make a quorum unreachable. With no counted
  participant there is no quorum, because no one agreed. The production value
  (a majority, 60 %, …) is an open policy question; a community, or a single
  Case Owner, may set it. A proposal is judged on its proposer's view, before
  anyone else has answered, so only the small rule can make one good.
- **Once every vendor's fix is ready, an extension is marked by how much time it
  adds.** Proposing or accepting one that adds more than the extension threshold
  is bad, and rejecting it is good; below the threshold, each gets no mark.
  Reason: an embargo in force at Fix Ready should prepare to end soon
  (VP-14-008), so an extension then should be short: days may be fine, weeks are
  doubtful, and months need a reason the case does not hold.
- **The extension threshold is a parameter, and having one is the requirement.**
  This codebase sets it to 30 days. Reason: the right value depends on the
  community; a slower-moving sector may allow more. 30 days is a choice of this
  prototype, like the small-extension share and the quorum, and its production
  value is an open policy question. Open question: once every fix is ready,
  30 days may be too long, so a short range below it where rejecting is good
  may exist; that is a question of the value, not of the rule.
- **A shortening is good once every vendor's fix is ready, and gets no mark
  before.** Proposing or accepting it is good then, and rejecting it is bad.
  Reason: it does what VP-14-008 asks. Before every fix is ready, an earlier end
  could cut a vendor's time, or the vendor may be nearly done.
- **A proposal is judged on what its proposer could see.** Its view is the
  ledger entry its `ledgerPosition` names (SYNC-18-001), which stays in its
  ledger entry (SYNC-18-006): a proposal made when no embargo was in force at
  that entry is a first proposal, and one made when an embargo was in force is
  an extension or a shortening of it. Each vendor's fix readiness is also read
  at that entry. A proposal with no position, or a split one (SYNC-18-005), is
  judged as at the entry that records it. Reason: the proposer may be behind on
  the case. It may propose just after the CASE_MANAGER recorded another
  acceptance it has not seen yet, so it is judged on its own view. The proposal
  itself names no embargo to replace: `replaces` is set only when an embargo is
  activated. A first proposal that joins other open first proposals is still
  good: the Case Owner accepts the one that ends earliest, so another one cannot
  slow the case down.
- **With no embargo in force, the Case Owner should accept the open proposal
  that ends earliest.** Accepting it is the first-proposal row, and rejecting it
  is the reject-the-only-proposal row. Accepting or rejecting any other open
  first proposal gets no mark. Reason: any embargo is better than none, so the
  rule is to leave the no-embargo state as soon as possible, by accepting the
  one that ends earliest, and then to resolve the rest as extensions
  (`docs/topics/process_models/em/defaults.md` § "Resolving Proposals and
  Revisions", EP-08-001). Accepting one that ends later first does not follow
  the rule, but its terms are not wrong in themselves, so it gets no mark.
- **With an embargo in force, open revisions are decided one at a time,
  earliest-ending first (EP-08-005).** Each Case Owner decision is judged
  against the embargo in force at that decision, and each acceptance moves it.
  Among the revisions open against one embargo, only the first rejection is
  marked. Reason: the docs stop at the first rejected revision. A participant
  that will not wait until Tuesday will not wait until next month either, so
  the later, longer ones are rejected by implication, as its consequence, not
  decisions of their own.
- **Terms that end more than one year after the decision are bad at any time.**
  Proposing or accepting them is bad, and rejecting them is good. This mark
  overrides every other rule, including the two no-mark rules above for a
  later-ending first proposal and a later rejection. Reason:
  VP-05-002 states the limit, so the mark needs no context. The year counts from
  the decision's commit stamp, the time the terms would have been accepted.
  VP-05-002 counts from acceptance, so for a proposal its own stamp stands in on
  purpose: terms under one year when proposed can be past it when accepted.
- **The check does not judge a justification.** VP-05-021 asks an embargo past
  90 days to carry one that all participants agree to, and a proposer can state
  it in the embargo's own `content` or `summary`. Reason: whether a reason
  justifies the length depends on the case and on what the reason says. That is
  a judgment for a person or a model, not a presence check the measures can
  make, so terms past 90 days are marked by the table alone.
- **The rules that the check scores name the terms goal.** These are the Case
  Owner's reject rules and the "propose shorter terms" rule, an `em.propose` the
  check marks. Their reasons name no case-advice desideratum today. The Case
  Owner's accept rule keeps its case-advice desiderata. Reason: a rule must
  have a reason a measure can check (ADR-0216).
- **The vendor's `pec.decline` rule gets its own reason.** It stays unscored
  until case advice scores consent options (#6677). Reason: the reject reason
  will name the terms goal, which a consent answer must not claim, since the
  check never marks one.

## The Marks for Each Decision

Each row is the Case Owner's decision, except where it says "propose", which
any participant can do. "Not ready" means some vendor of the case is not at
`VF` at the decision; "ready" means every vendor is. "Past one year" means the
terms end more than one year after the decision. "The threshold" is the
extension threshold, 30 days in this codebase.
A proposal is judged against the embargo in force at the ledger entry its
`ledgerPosition` names, or as a first proposal when none was in force there.
A Case Owner decision is judged against the embargo in force at the decision.
With no embargo in force, "the only proposal" and "a first proposal" mean the
open proposal that ends earliest for the Case Owner's decision; its decision on
any other open first proposal gets no mark.
"Reasonable" means small, or agreed by a quorum of participants at the Case
Owner's decision; a proposal is reasonable only when it is small.

| Decision | Not ready | Ready |
|---|---|---|
| Reject the only proposal, no embargo in force | bad | good |
| Propose or accept a first proposal | good | no mark |
| Propose or accept an extension | good if it is reasonable | bad if it adds more than the threshold |
| Reject an extension | bad if it is reasonable | good if it adds more than the threshold |
| Propose or accept a shortening | no mark | good |
| Reject a shortening | no mark | bad |
| Propose or accept terms past one year | bad | bad |
| Reject terms past one year | good | good |
| Anything not listed | no mark | no mark |

The rows about terms past one year take precedence over every other row and
rule.

## Means Decided Without a Ruling

- **The check reads commit stamps.** The decision's time is its entry's commit
  stamp, on the CASE_MANAGER's clock (CLP-14-003), as the sibling measures do.
- **Fix readiness is read at the decision's log index.** For a proposal, that
  is the entry its `ledgerPosition` names. A `VF` that comes later does not
  change the mark.
- **The generated action-rules page shows a terms-goal rule as undecided.** A
  position holds no dates, as it holds no consent state for a PEC part
  (SHD-06-007). The case shadow tool scores the rule from a real case's dates.

## Order of the Work

1. The proposal event (#6559), then rejections, cancellations and end times
   in the projection (#6925).
2. The terms check (#6926) follows step 1.
3. The action rules and the case shadow tool (#6927) follow step 2.
4. The reasonable extension (#7123) follows step 2.

## Requirement Text the Work Adds

IDs are proposals; each Task takes the next free ID in the named group.

### The projection (case-event-history, CEH-04)

- The layer MUST emit an embargo-proposed event for each embargo register entry
  that enters `PROPOSED`, naming the entry, its proposer, its end time and the
  `ledgerPosition` the proposal carries, if any (SYNC-18-006).
- The layer MUST emit an embargo-rejected event and an embargo-cancelled event
  for each entry that leaves `PROPOSED` that way, naming the entry and the actor
  whose entry recorded it.
- An embargo start event MUST carry the started embargo's end time.

### The terms check (case-event-history, a new path-preference group)

- The measures MUST give each Case Owner decision on an embargo proposal, and
  each proposal, one terms mark: good, bad or no mark, as § "The Marks for Each
  Decision" gives it.
- The terms check MUST treat a vendor's fix as not ready when the vendor is not
  at `VF` at the decision's log index. For a proposal, that index is the entry
  its `ledgerPosition` names.
- The terms check MUST judge a proposal against the embargo in force at the
  entry its `ledgerPosition` names, and as a first proposal when none was in
  force there. It MUST judge a proposal with no position, or a split one
  (SYNC-18-005), as at the entry that records it.
- The terms check MUST judge a Case Owner decision against the embargo in force
  at the decision. With no embargo in force, it MUST judge the decision on the
  open proposal that ends earliest as a decision on a first proposal, and MUST
  give no mark to the decision on any other open first proposal (EP-08-001).
- The terms check MUST treat a proposal as an extension when it ends later than
  the embargo it is judged against and as a shortening when it ends earlier,
  and MUST take the time an extension adds as its end time minus that
  embargo's end time.
- Among the revisions open against one embargo in force, the terms check MUST
  mark only the Case Owner's first rejection, and MUST give no mark to any
  later rejection among them (EP-08-005).
- The terms check MUST treat terms as past one year when they end more than one
  year after the decision's commit stamp (VP-05-002).
- The terms check MUST give terms past one year their table mark, overriding
  every other row and every no-mark rule above.
- The terms check MUST read the extension threshold from a parameter, and this
  codebase MUST set it to 30 days.
- The terms check MUST mark terms past 90 days and within one year by the table
  alone, and MUST NOT judge a justification (VP-05-021).

### The reasonable extension (case-event-history, the terms-check group)

- While some vendor's fix is not ready at the decision, the terms check MUST
  mark proposing or accepting a reasonable extension good, and rejecting one
  bad (VP-14-009, VP-14-016).
- The terms check MUST treat an extension as small when its end time minus the
  end time of the case's first activated embargo is at most the small-extension
  share of that embargo's length, from the start its register entry holds to
  that end time.
- The terms check MUST read the small-extension share from a parameter, and
  this codebase MUST set it to one-quarter.
- The terms check MUST treat a Case Owner decision on an extension as a decision
  on a quorum-agreed one when, at the decision's log index, at least the quorum
  share of the counted participants holds an `AGREED` consent row for the
  extension. The counted participants are every participant except the Case
  Owner and any participant whose only role is CASE_MANAGER. With no counted
  participant, no extension is quorum-agreed.
- The terms check MUST read the quorum share from a parameter, and this
  codebase MUST set it to one, so every counted participant must agree.
- The terms check MUST judge a proposal as reasonable only when it is small.
- The terms check MUST NOT judge a participant's answer to its own Invite.

### The action rules (case-shadow, SHD-05 and SHD-06)

- An authored action rule MAY name a path preference as its reason, in place of
  a desideratum from the case-advice list.
- The comparison MUST judge a rule that names the terms goal on the terms
  mark of the decision the rule names, read from the case's own dates.
- The generated page MUST show a rule that names the terms goal as undecided.
- The carried-over Case Owner reject rules MUST name the terms goal.
- The carried-over "propose shorter terms" rule MUST name the terms goal.
- The vendor's `pec.decline` rule MUST NOT reuse the Case Owner's reject reason;
  it gets its own reason and stays unscored until case advice scores consent
  options (#6677).
