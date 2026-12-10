---
status: accepted-provisional
status_override: >-
  Revision 4 edited in place while the ADR was days old (maintainer, PR #7046,
  2026-12-07): the teardown names its cause in the termination Update's
  inReplyTo, and the termination carries no caused-by field. Revision 5 edited
  in place (maintainer, PR #7082, 2026-12-08: "Detail: revise in place"): each
  basis is an observation, recorded as received; "participants are reporting
  their observations of the world. Those observations are valid information."
  Revision 6 edited in place (maintainer, 2026-12-08, #6898: "revise in
  place"): a breach is one fact of the case, with each participant's
  perspective on it. Revision 7 edited in place for #7125, whose approach asks
  to "amend ADR-0226, ADR-0228 and ADR-0230 where a rule depends on authored
  rules compared with bands": the rules read case advice goal by goal
  (ADR-0235).
date: 2026-12-03
created: 2026-12-03
updated: 2026-12-10
revision: 7
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the planning interview of Issue #6709; ADR-0122; ADR-0182; ADR-0210;
  ADR-0200; ADR-0216; ADR-0235; specs/em-behavior.yaml EMB-13; specs/received-status-handling.yaml
  RSH-03, RSH-07, RSH-09; specs/case-management.yaml CM-34;
  specs/vultron-protocol-spec.yaml VP-09
informed: []
partially_supersedes: 0210-how-the-case-manager-accepts-a-reported-p-x-or-a-value.md
stakeholder_type: [project-contributor]
---

# How an Embargo Ends Is Judged by What Made It End, and a Public-State Claim States Its Basis

## Context and Problem Statement

Why an embargo ended matters.
An embargo that ends because the participants disclose as planned is a good outcome.
An embargo that ends because the vul leaked, because an exploit was published, or because attacks were seen is not.

The measures already split an embargo's end by its recorded cause ([Splitting embargo exit by cause](../topics/measuring_cvd/what_a_case_records.md#splitting-embargo-exit-by-cause)), and take each goal's chance value from its smallest model ([ADR-0182](0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md)).
An end at the end time, or an early end because fixes are ready or deployed, is an end on the embargo's own terms.
An end because public awareness, a public exploit or observed attacks arrived while the embargo was active is an end on a threat signal.

An automatic teardown is a cascade of ledger entries in one act of the CASE_MANAGER.
The first is a participant's status update that sets public awareness (P), a public exploit (X) or observed attacks (A).
The CASE_MANAGER then adopts that state for the case, ends the embargo with a threat-signal cause, and records the case's exited embargo.
So the cause of the teardown is on the ledger, in the status update that started the cascade.

But the status update says only that the information is public.
It does not say why, who made it public, or what shows it.
A participant's deliberate publication during the embargo, an outside leak and a vendor reporting a leak it saw all look the same.
The demos make this visible: each publishes while its embargo is active, so each coordinated publication reads as a threat-signal end.

There is a second gap.
Public awareness makes an embargo moot, because what the embargo protects is already out, so an active embargo once the vul is public is untenable and ends (VP-09-001).
A public exploit implies public awareness, so it ends the embargo the same way.
Observed attacks do not imply public awareness, because attacks can be seen without revealing the vul to the public.
So the protocol says observed attacks should end the embargo, but it does not require them to (VP-09-003).
The protocol states this as instantaneous logic, but a case lags the world.
Information becomes public, a participant notices, and it sends a status update, which the CASE_MANAGER records on receipt.
A true record that a message arrived is not held back; any delay is in its consequences.
By default, the CASE_MANAGER needs the Case Owner's authorization before it adopts into the case status a P, X or A that another participant reports (RSH-07-001).
That authorization can be automatic, or it can wait for a person.
The teardown starts when the CASE_MANAGER adopts the value.
So for a time the vul is public while the embargo is active, in the world and possibly in the case.
The measures fold the signal and the teardown into one step, because the reference implementation ends the embargo in the same act.
A log with that lag would be misread as an immediate end, so nothing measures how long the embargo outlived the signal.
So the authored action rules that end the embargo once P, X or A is seen ([ADR-0216](archived/0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md)) serve no measured goal.

How do the measures tell a planned disclosure from a breach, record what is known about each breach, and tell a prompt teardown from an embargo that outlives the signal?

## Decision Drivers

- A measure reads only what the case records, and it reads a reason only when the reason is a value from a fixed list.
- The Case Owner is responsible for tracking the case, but it does not dictate the other participants' behavior.
- A participant can break an embargo of its own free will, and still report that it published.
- A status update has room for evidence, and a participant asserting a public state can share the links that show it.
- Evidence links follow a format the case already uses: the case's references, whose links carry the CVE data model's reference tags.
- A case lags the world, and adopting a reported signal into the case waits for the Case Owner's authorization by default, so not every log ends the embargo in the same act that records the signal.

## Considered Options

- A planned disclosure follows a normal end, and a public-state claim states its basis
- The order of events alone, with no new fact
- A free-text reason and links that a person reads
- The Case Owner's own publication counts as a planned disclosure
- Any participant's own publication counts as a planned disclosure

## Decision Outcome

Chosen option: "A planned disclosure follows a normal end, and a public-state claim states its basis", because it is the only option that tells a planned disclosure from a bad ending and records what is known about each bad ending, without rewarding a participant that breaks the embargo, and it lets the measures read a log from any implementation.

The decision has seven parts.

1. **A planned disclosure follows a normal end.**
   A publication counts as planned only when the embargo has already ended on its own terms: at its end time, or early because fixes are ready or deployed.
   The goal that the embargo ends on its own terms before public awareness, a public exploit and observed attacks stays the measure of a good ending.
   The CASE_MANAGER checks the end time before it judges an incoming status update, so a publication received at or after the end time follows the end on the ledger.
2. **A public-state claim states its basis.**
   A status update that raises P, X or A may carry bases for the flags it raises.
   For P and X, a basis says who made the information public: the sender, another participant of the case that it names, someone outside the case, or unknown.
   For A, the basis carries evidence, because attacks are observed, not published.
   Each basis may carry a human-readable summary and evidence links in the case's reference format, written by the status update's sender.
   A basis is its sender's observation of the world, and each one supports its flag on its own: "I posted this" and "I saw this posted", each with a link, both show the information is public.
   So one update may carry several bases for one flag, and their "who" values, which are implications about cause, are kept side by side rather than treated as a contradiction.
   A receiver refuses only a basis it cannot read, and records every other one as stated.
   What the observations mean is the Case Manager's or Case Owner's call.
   A raised flag with no basis reads as unknown, so a peer that sends none is not refused.
   The CASE_MANAGER records the status with its bases as it received them.
   When it adopts the state for the case, the basis it carries names the sender by its actor id, so the case's status does not read as the CASE_MANAGER's own publication.
3. **The teardown names its cause.**
   A threat-signal termination's `Update` names the status update that started the cascade in its `inReplyTo`, the field every act uses to name its cause: if A causes B and C, B and C are each `inReplyTo` A (RF-08-005).
   The termination itself carries no caused-by field.
   Such a field could only ever name the `Update` that carries the termination, which the ledger entry already records; nothing read it; and no other record of the embargo register has one.
4. **Lifting evidence into the case is the Case Owner's choice.**
   Whether a basis's evidence links become references of the case is at the Case Owner's discretion.
   The Case Owner may delegate the choice to the CASE_MANAGER, and may set adding them automatically as a default policy.
   The protocol says only that the choice is the Case Owner's.
   The reference implementation adds them automatically, as a project choice.
5. **A breach is recorded, not scored against chance.**
   An embargo that public awareness or a public exploit reached while it was active is breached.
   A breach belongs to the case, not to a participant.
   The measures record one breach for each such embargo, as a path preference: its signals, when it was first reported, its evidence, and what each status said about it.
   "I posted it" and "I saw it posted" are perspectives on one breach, kept side by side: neither is a breach of its own, and no participant is counted against.
   Breaches are not ordering desiderata, so the chance models do not change.
   Case advice already shows that a publication during an embargo breaks the own-terms goal.
6. **The embargo does not outlive public awareness, a public exploit or observed attacks.**
   This goal is read from the ledger as it happened, not through the folded step, so it measures the lag between the signal and the embargo's end in a log from any implementation.
   It is met when the embargo ends within an allowance after the signal, measured on the CASE_MANAGER's commit stamps from the entry that records the first status reporting the signal, which is ledgered on receipt, to the embargo's exit.
   The allowance is a protocol default of 24 hours, documented as a parameter.
   The goal is a path preference, because the chance models hold no time, so case advice does not judge it against chance.
   The authored action rules that end the embargo once P, X or A is seen name this goal as their reason.
   The goal is not one of case advice's desiderata, so these rules name no desideratum, and the expectation check leaves them not checked for that reason.
7. **Observed attacks should end the embargo, but a case may declare them and keep it.**
   A public vul leaves an embargo nothing to protect, and a public exploit implies public awareness, so a case that declares P or X has no active embargo.
   Attacks can be observed while the vul is not public, so A does not imply P and does not make the embargo moot.
   So the protocol lets a case declare A and keep its embargo, and says only that the embargo should end (VP-09-003).
   Adopting A no longer ends the embargo for every implementation, which replaces that part of [ADR-0210](0210-how-the-case-manager-accepts-a-reported-p-x-or-a-value.md).
   The reference implementation ends it in the act that adopts A, as best practice stricter than the protocol.
   How long the embargo has left when attacks are seen matters: keeping it three months after attacks is worse than keeping it a few days, and how to measure that is still open.

### Consequences

- Good, because an embargo that public awareness or a public exploit breached is told apart from an end on its own terms, and observed attacks from both.
- Good, because a breach is one fact of the case, with each participant's perspective on it kept beside the others, so the record does not turn into blame.
- Good, because evidence for a public state travels with the claim, in a format the case already holds.
- Good, because the measures see how long an embargo outlived a public signal, whether adoption and teardown were automatic or waited for the Case Owner.
- Good, because the authored end-the-embargo rules serve a stated goal that the path preferences measure.
- Neutral, because a basis is optional: a case whose participants send none measures the same as today, with every cause unknown.
- Bad, because a participant can state a false basis, and the protocol cannot check it; the basis is a claim, recorded as its author made it.
- Bad, because the demos must reach a normal end before they publish, which needs shorter demo embargoes or a way to move the CASE_MANAGER's clock past the end time.

## Validation

The requirements that carry each part name their tests.
A demo recording shows each publication after a normal end, with its basis.

## Pros and Cons of the Options

### A planned disclosure follows a normal end, and a public-state claim states its basis

- Good, because the good ending needs no new fact: the order of the own-terms end and the publication decides it.
- Good, because the bad endings are told apart by a value a measure reads.
- Bad, because it adds a field to a status update, which every implementation reads.

### The order of events alone, with no new fact

The own-terms goal already sorts a planned disclosure from an end on a threat signal.

- Good, because nothing on the wire changes.
- Bad, because nothing records what made the information public, or what shows it.
- Bad, because the case keeps no evidence for its public state.

### A free-text reason and links that a person reads

- Good, because a person reading the case learns why.
- Bad, because a measure cannot read prose, as the termination's human-readable summary already shows (EMB-13-004).

### The Case Owner's own publication counts as a planned disclosure

- Good, because the Case Owner usually decides when the case discloses.
- Bad, because the Case Owner tracks the case but does not dictate the other participants' behavior, so its publication is no more planned than theirs.

### Any participant's own publication counts as a planned disclosure

- Good, because a deliberate act is told apart from a leak.
- Bad, because a participant can break an embargo of its own free will and still report that it published, so a breach would score as a planned disclosure.

## More Information

The parts of this decision become Tasks under Epic #6721.
The requirement text they add, and the order they land in, are in `notes/embargo-ending-basis.md`.
The allowance has the same shape as the service-level expectations of #6717, "when B comes before A, A follows within a bounded time", and is built to share that mechanism.
