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
description: >
  The plan for ADR-0229: a participant's close is judged against its own
  completion events, a Coordinator's against every participant's, and the Case
  Owner's close is a conformance ordering; the goal's scope is the events the
  history contains; the end of an active embargo counts
  for every participant; a public exploit, observed attacks and global
  deployment do not, and the measures record no attacks after a close. Close
  rules claim that they break no goal. Holds each ruling with its reason, the
  completion sets, the order of the work and the requirement text each Task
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

The measures judge a close by what comes after it (ADR-0229). None of this is
built yet.

## Rulings and Their Reasons

- **A close is good when nothing the closer could still want done comes after
  it.** Each completion event E is ordered before the close C, read as "C does
  not come before E" (ADR-0227). The goal's scope is the completion events the
  history contains, so one that never occurs is outside it; the reading is
  unchanged, as ADR-0227 asks of a desideratum whose missing events matter.
  Reason: a case can live long after P (a zero-day case is aware before the
  vendor), so the time of the close says nothing; a close before its work is done
  is the failure to find.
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
| Vendor | its fix ready, its fix published, its own deployment, P, embargo exit |
| Deployer | its own deployment, embargo exit |
| Reporter or Finder | every vendor aware, P, embargo exit |
| Coordinator | every completion event in the case |
| Any participant | each mitigation or detection it published |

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
- **The walk takes the model's D as the vendor's own deployment**, as the
  original twelve take the one D as the case's.
- **The walk allows A after D because the model's D is local.** If D meant global
  deployment, `D ≺ A` would be enforced by logic and would measure no skill. The
  desiderata page says so.
- **Publication events wait for the defensive facts** (#6908). The goal first
  lands over fix ready, deployment, P, vendor awareness and embargo exit.

## Order of the Work

1. The completion goal over the core events (#6917) follows the `¬(B ≺ A)`
   reading (#6905).
2. The publication events (#6918) follow it and the defensive facts (#6908).
3. The close rules and the "breaks no goal" claim (#6919) follow step 1.

## Requirement Text the Work Adds

IDs are proposals; each Task takes the next free ID in the named group.

### The measures (case-event-history)

- The measures MUST judge each report closure against the closer's completion
  events: the closure breaks the goal when one of them occurs after it. The
  goal's scope MUST be the completion events the history contains.
- A participant's completion events MUST be those of its roles in § "Completion
  Sets", and MUST include the exit of every embargo active while it was a
  participant.
- A public exploit, observed attacks and deployment that the case does not record
  MUST NOT be completion events.
- For the vendor, the goal MUST be a desideratum in the case-advice list, scored
  over the one-vendor chance model, in the end part; for every other closer but
  the Case Owner it MUST be a path preference that records which events broke it.

### The action rules (case-shadow, SHD-05)

- An authored action rule MAY claim that its action breaks a named desideratum
  nowhere it matches, in place of claiming that the action serves it.
- The expectation check MUST judge a "breaks no goal" claim on the option's move
  on the named desideratum: it holds where the option neither breaks the
  desideratum nor raises the risk to it, and fails where it does.
- The carried-over close-case rules MUST make that claim for the completion goal.
