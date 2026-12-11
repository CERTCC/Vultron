---
title: "Case Completion: When a Close Is Good"
status: draft
kind: plan
tracks:
  - "#6716"   # idea: a desideratum rewards closing a case once its work is done
  - "#6917"   # the completion goal over the core events
  - "#6918"   # published fix, mitigation and detection as completion events
  - "#6919"   # close rules claim that they break no goal
  - "#6969"   # epic: the measures tell a close too early from one after the work
  - "#7293"   # epic: how the measures credit an event that never occurs
  - "#7326"   # the vendor's walk goal takes its published fix, under #7293
  - "#7331"   # a public reference states its publisher; replaces the offerer
description: >
  The plan for ADR-0229: a participant's close is judged against its own
  completion events, a Coordinator's against every participant's, and the Case
  Owner's close is a conformance ordering; the goal's scope is the events the
  history contains; the end of an active embargo counts
  for every participant; a published fix counts for every vendor, and a
  published mitigation or detection for the participant that offered it; a
  public exploit, observed attacks and global deployment do not, and the
  measures record no attacks after a close. Close rules claim that they
  break no goal. Holds each ruling with its reason, the completion sets, the
  order of the remaining work and the requirement text each remaining Task
  adds.
related_specs:
  - specs/case-event-history.yaml
  - specs/case-shadow.yaml
  - specs/rm-behavior.yaml
  - specs/case-management.yaml
related_notes:
  - notes/case-event-history.md
  - notes/embargo-ending-basis.md
related_adrs:
  - docs/adr/0229-a-close-is-judged-against-the-closers-completion-events.md
  - docs/adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md
  - docs/adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md
relevant_packages:
  - vultron.measure
---

# Case Completion: When a Close Is Good

The measures judge a close by what comes after it (ADR-0229, CEH-13). The
vendor's goal is two desiderata in `vultron/measure/baselines/completion.py`:
`VENDOR_OWN_COMPLETION` (or `DEPLOYER_OWN_COMPLETION`) and `PUBLIC_COMPLETION`;
every other close is judged in `vultron/measure/preferences/completion.py`.

## Rulings and Their Reasons

- **A close is good when nothing the closer could still want done comes after
  it.** Each completion event E is ordered before the close C, read as "C does
  not come before E" (ADR-0227). The goal's scope is the completion events the
  history contains, so one that never occurs is outside it; the reading is
  unchanged, as ADR-0227 asks of a desideratum whose missing events matter.
  Reason: a case can live long after P (the public may learn before the vendor
  does, Zero Day Vulnerability Type 2, P ≺ V), so the time of the close says
  nothing; a close before its work is done is the failure to find.
- **No time limit.** A report that is never closed breaks nothing. Reason: no
  deadline fits every case; a service-level expectation can judge it later
  (#6717).
- **A participant is done when its own work is done.** The Case Owner and a
  Coordinator wait for everyone. Reason: a participant does not have to wait for
  others to finish, but the case is not complete until all are. The Case Owner's
  close cannot be judged: nothing is recorded after a full close (CM-23-013), so
  no completion event can follow it. A Coordinator's close is judged.
- **The end of an active embargo counts for every participant.** Reason: a
  participant that closes during an embargo is out of the loop if the terms
  change, whether or not its fix is ready. It is broken even when the participant
  announced its close as RMB-14-003 asks: the announcement keeps the close
  conforming, and does not keep the participant informed.
- **X, A and global deployment are not completion events.** Reason: a close
  before X or A is good; global deployment is not visible to the case, and most
  deployers are not participants.
- **An attack after a close is not a fault of the closer.** Reason: an attack
  succeeds only on a system without the fix, so A after any D shows a vulnerable
  system somewhere; the case cannot finish deployment outside it.
- **The measures do not record attacks after a close, or after every deployer in
  the case deployed.** Reason: the first would reward keeping a report open when
  the closer has nothing more to do, and the second adds nothing, because the
  case cannot know every deployer (ADR-0229).
- **A close rule claims that it breaks no goal.** Reason: a close after the work
  is done moves no desideratum, so an expectation that it meets or improves the
  odds of one still in play fails (ADR-0235). The new claim is judged on the named
  desideratum's own move: one that neither breaks it nor raises the risk to it
  agrees, and one that does disagrees. It extends the expectation's single
  "serves" claim.

## Completion Sets

Each set counts only the events the history contains. A participant with more
than one role takes the union.

| Closer | Completion events |
|---|---|
| Vendor | its fix ready, the case's fix published, P, embargo exit |
| Deployer | its own deployment, embargo exit |
| Reporter or Finder | every vendor aware, P, embargo exit |
| Coordinator | every completion event in the case |
| Any participant | the case's first published mitigation and detection, when it published them |

The Case Owner waits for every completion event in the case, but its close is a
conformance ordering, not a measure: no entry follows a full close (CM-23-002,
CM-23-013), and the Case Owner cannot close while an embargo is active
(CM-23-011).

## Means Decided Without a Ruling

- **Only the vendor's close is a case-advice desideratum.** The one-vendor chance
  model holds the vendor's RM state and nothing else's, and ADR-0182 leaves a
  participant with no vendor path out of scope. The other closes are path
  preferences: for each closer, whether its close broke the goal and which
  events broke it.
- **The vendor's goal is in ADR-0200's end part**, not its embargo part: what it
  orders is the close, though one of its events is the embargo's exit.
- **A vendor's own deployment counts only when it is also a deployer.** Maintainer:
  "if the vendor is also a deployer, then deployment should count" / "otherwise it
  should not". Reason: no walk ends before the model's D, and the history reads a
  vendor's deployment only while it holds the Deployer role or none (CEH-04-004).
  The walk takes the role from `VendorPath.deployer`; the path preference takes it
  through the union of roles.
- **The vendor's goal is two desiderata.** Its own events (fix, deployment) need
  its awareness; P and the embargo exit do not, but its close does. So the case's
  part is scoped to "the vendor learned strictly before the public" (CEH-10-006).
  Reason: without the scope, a public that learns before the vendor meets P ≺ C
  by necessity, and a notice to an unaware vendor lowered the goal (P1).
  Maintainer: "telling a vendor about a vulnerability should not make that
  vendor's closing goal look worse". A tie counts as the public learning before
  the vendor: the history places an implied awareness at the P that forces it
  (CEH-05-009). This part is in effect the combination "vendor aware before
  public" (V ≺ P) and "public awareness and embargo exit before the vendor's
  close", with the first as the scope of the second: a case that breaks V ≺ P
  reads "no longer applies", not broken. Stating such combinations as goals of
  their own is Idea #7314 (Epic #7293).
- **The walk's embargo exit stands for every embargo active while the vendor took
  part.** An embargo that starts after the close starts before P, which the walk
  always reaches, so that close is already broken by P. The path preference reads
  only the embargo in force at the close.
- **A new completion event is one more scoped ordering** (CEH-10-005), so the
  standing, margin and advice readers take it with no change. A margin out of the
  scope of orderings is not seen, as the standing reads "no longer applies".
- **A case score still credits a scope never entered as met** (ADR-0182), so a
  case in which the public learned before the vendor scores the case's part as
  met, and an unaware vendor's case score on it falls when the vendor is told.
  Advice reads conditional values and is not affected; the scoring rule is
  Concern #7312.
- **The walk allows A after D because the model's D is local.** If D meant global
  deployment, `D ≺ A` would be enforced by logic and would measure no skill. The
  desiderata page says so.
- **A published fix counts for every vendor.** Reason: the history emits one
  fix published per case (CEH-04-031); its `offered_by` names who offered the
  patch reference, which need not be the vendor whose fix it is.
- **Only the case's first published mitigation and detection count.** Reason:
  the history emits only the first of each (CEH-04-030), so a later one
  another participant publishes is not seen.
- **A mitigation or detection's publisher is the participant that offered its
  reference** (CEH-04-035): the sender of the accepted offer, or the reporter
  of the status whose evidence was lifted. Reason: the ledger records who
  brought a reference to the case, not who wrote the resource; a reference the
  CASE_MANAGER added itself has no publisher, and only a Coordinator waits for it.
  The offerer stands in for the publisher until #7331 makes a public reference
  state its publisher.
- **The walk's goal holds no publication yet.** `Fpub` is optional and never
  keeps a walk going, so most walks never reach it; scoped to its occurrence,
  `Fpub ≺ C_i` lowers the vendor's baseline from 13/16 to about 0.776 and so
  raises the weight a case with no published fix earns by that absence. How
  absent events are credited is Epic #7293's, and Task #7326 adds the fix
  under its rule; the walk names no publisher of a mitigation or detection, so
  neither is in the walk's goal.

## Order of the Work

1. The close rules and the "breaks no goal" claim (#6919).
2. The walk's goal takes the published fix, after Epic #7293 (#7326).

## Requirement Text the Work Adds

IDs are proposals; each Task takes the next free ID in the named group.

The measures' text is in CEH-13 of `specs/case-event-history.yaml`, and the
publisher of a defensive fact in CEH-04-035.

### The action rules (case-shadow, SHD-05)

- An authored action rule MAY claim that its action breaks a named desideratum
  nowhere it matches, in place of claiming that the action serves it.
- The expectation check MUST judge a "breaks no goal" claim on the option's move
  on the named desideratum: it holds where the option neither breaks the
  desideratum nor raises the risk to it, and fails where it does.
- The carried-over close-case rules MUST make that claim for the completion goal.
