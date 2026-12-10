---
status: accepted-provisional
date: 2026-12-03
created: 2026-12-03
updated: 2026-12-10
revision: 4
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the planning interview of Issue #6716; ADR-0182; ADR-0200;
  ADR-0216; ADR-0235
informed: []
stakeholder_type: [project-contributor]
---

# A Close Is Judged Against the Closer's Completion Events

## Context and Problem Statement

A participant closes its report with `rm.close`, and the Case Owner closes the whole case.
The authored action rules suggest a close once the vul is fixed, deployed and public, but their reason is "housekeeping", and they name no desideratum (ADR-0216).
The comparison therefore shows them as unscored rules.

No measure says when a close is good or bad.
A case can stay open long after the vul is public: where the public learned of the vul before the vendor did, which is [Zero Day Vulnerability Type 2](../topics/other_uses/zero_day.md) ($\mathbf{P} \prec \mathbf{V}$), all of the coordination comes after.
So the time of the close, or how long the case stays open, does not tell a good close from a bad one.
What matters is whether anything that the closer could still want done comes after the close.

What does the measure ask of a close, and which events count against it?

## Decision Drivers

- A close is good when the closer's work is done, and bad when it comes before that work.
- A participant can be done before other participants are; the Case Owner closes the case only when every participant is done.
- Nothing is recorded in a case after it is fully closed (CM-23-013).
- An event that is optional, such as a published mitigation, may never occur in the history that the measure prefers.
- A public exploit and observed attacks may never occur, and a participant does not have to wait for them.
- The case cannot see every deployment, because most deployers are not participants.
- Observed attacks imply that some system, inside or outside the case, does not have the fix deployed: an attack can succeed only on a system that is still vulnerable.

## Considered Options

- A close is judged against the closer's completion events
- A close is judged against a deadline after the last tracked event
- The case is judged on whether it ends closed

## Decision Outcome

Chosen option: "A close is judged against the closer's completion events", because it states what a good close is (nothing left to do) without a time limit that no one can justify, and it can find a close that came too early.

The decision has five parts.

1. **A close breaks the goal when one of the closer's completion events comes after it.**
   Each completion event E is ordered before the close C, and $E \prec C$ means that C does not come before E, as ADR-0227 reads every desideratum.
   The goal's scope is the completion events that the history contains: a completion event that never occurs is not in the scope.
   ADR-0227 places an event that never occurs after every event that does, and leaves it to a desideratum's scope to exclude such an event where that matters; this scope does that, and the reading stays the one reading of the catalog.
   So a completion event that never occurs cannot break the goal, and a report that is never closed breaks nothing.
   For the vendor, the goal is an end desideratum in ADR-0200's sense, not an embargo desideratum, because what it orders is the close.
   It is two desiderata.
   The vendor's own completion events need the vendor to know of the vul, and one desideratum orders them before the close.
   Public awareness and the embargo exit do not, but the close does: a vendor that does not know of the vul cannot close, so where the public learned of the vul before the vendor did, the close comes after public awareness by necessity.
   The second desideratum orders those two events before the close, and its scope is the cases in which the vendor learned of the vul before the public did.
   A case outside that scope reads "no longer applies", so telling an unaware vendor of the vul does not lower the goal against chance.
2. **The completion events depend on the closer's role.**
   A participant is done when its own work is done, and it does not wait for other participants.
   The Case Owner, and a Coordinator, wait for every participant.
   Nothing is recorded after the Case Owner's close (CM-23-013), so no completion event can follow it in the case history.
   That order is a conformance ordering, and the goal cannot find a Case Owner's close that came too early; a Coordinator's close, which other entries can follow, is judged.
   A participant that holds more than one role takes the union of their sets, so a vendor's own deployment counts only when it is also a deployer.
   The current sets are in the specs and notes that cite this record.
3. **The end of an active embargo is a completion event for every participant.**
   A participant that closes while an embargo is active is out of the loop when the terms change, even if its fix is ready.
   The desiderata page did not propose "embargo exit before the close" because, alone, it rewards a participant that publishes early, ends the embargo, and then closes.
   Here the embargo exit is one completion event among several, and a close after it earns nothing in itself; it only avoids a break.
   The early publication is still scored as a failure by "the embargo ends on its own terms before P".
4. **A public exploit, observed attacks and global deployment are not completion events.**
   A close before X or A is good.
   Global deployment is not visible to the case, and the case cannot complete it.
   An attack after the close shows that deployment was not complete somewhere at that time, and that is not a fault of the closer.
   The measures do not record attacks after a close, or attacks after every deployer in the case deployed.
   Attacks after a close would reward a participant that keeps its report open when it has nothing more to do that improves the state of the world, even if others still have work.
   Attacks after the case's deployers deployed add no information: the case cannot know every deployer, so "every deployer in the case deployed" is already a known fact, and it never shows that every deployer installed the fix.
5. **An action rule may claim that its action breaks no goal.**
   This extends the expectations of [ADR-0235](0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md), which claim only that an option meets or improves the odds of the desiderata they name.
   A close once the work is done moves no desideratum, so an expectation that it serves one still in play fails.
   So a close rule claims that its action breaks the completion goal nowhere it matches.
   The expectation check judges that claim on the named desideratum's own move: the claim holds where the option neither breaks the desideratum nor raises the risk to it, and fails where it does.

### Consequences

- Good, because case advice can show that a close is too early: a close before a completion event that is still possible breaks the completion goal.
- Good, because a close after the work is done is neutral, which matches "it is acceptable to close now".
- Good, because a case in which the public learned of the vul before the vendor did (Zero Day Vulnerability Type 2) is not penalized for a long life after P.
- Good, because a notice to an unaware vendor, which comes before everything else that vendor can do, changes neither part of its goal.
- Neutral, because a case that is never closed is not found by this goal; a service-level expectation can find it (#6717).
- Bad, because a deployment that the case does not record cannot break the goal, so a close before an unseen deployment looks complete.
- Bad, because the action-rule comparison gets a second kind of claim, beside "serves", that its results must handle.

## Validation

The requirements that carry each part name their tests.
A test scores one history of each kind: a close after every completion event (met), a close before a completion event that comes later (broken), a close before an optional event that never occurs (met), a close before an embargo ends (broken), a close before X or A (met) and a report that is never closed (met).

## Pros and Cons of the Options

### A close is judged against the closer's completion events

- Good, because it uses the ordering form of every other desideratum, so the chance walk, the baselines and case advice can judge it.
- Good, because each participant is judged on work it controls.
- Bad, because it says nothing about a case that is left open.

### A close is judged against a deadline after the last tracked event

- Good, because it finds a case that is left open.
- Bad, because no deadline is correct for every case: a case can live long after P, and the time that a case needs depends on things the case does not record.
- Bad, because the chance walk has no clock, so case advice cannot judge it.

### The case is judged on whether it ends closed

- Good, because it is simple.
- Bad, because the chance walk always ends with every report closed, so the goal holds by chance in every case and its skill coefficient tells nothing.
- Bad, because it rewards a close that comes too early as much as a close that comes at the right time.

## More Information

The plan note `notes/case-completion.md` holds the rulings with their reasons, the current completion sets, the order of the work and the requirement text that each Task adds.
The Tasks that carry this decision are children of Epic #6969.
ADR-0227 (proposed in pull request #6913) reads every desideratum $A \prec B$ as "B does not come before A"; part 1 follows that reading, and adds that only the completion events the history contains count.
