---
status: accepted-provisional
date: 2026-12-03
created: 2026-12-03
updated: 2026-12-08
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the planning interview of Issue #6714; ADR-0182; ADR-0200
informed: []
stakeholder_type: [project-contributor]
---

# A Desideratum "A Before B" Holds Unless B Comes First

## Context and Problem Statement

Each ordering desideratum names two events, A and B, and prefers A before B ($A \prec B$).
The chance walk scores $A \prec B$ as met only when A occurs in a step before the step in which B occurs.
So the desideratum is broken when A and B occur in the same step, and when neither ever occurs.

The six original events all occur in a complete history, so this reading has rarely mattered.
New events change that.
A mitigation, a detection or a published fix may never occur in a case, and the best history is often one in which it never does: a fix that comes first can remove the need for a mitigation.
Under the strict reading, "a fix before a mitigation" is broken in every case that never needs a mitigation.

What does $A \prec B$ claim about a history in which A and B occur together, or in which one or both never occur?

## Decision Drivers

- The goal behind $A \prec B$ is that B does not come first; it fails at the moment B occurs while A has not.
- Optional events, which a complete history may never contain, are joining the catalog.
- One reading serves every desideratum, so a consumer never asks which reading a desideratum takes.
- A disjunctive desideratum, "the first of A₁ or A₂ before B", needs a reading that keeps a fallback's credit.
- The ledger does not group the entries of one act: a cascade that one received message starts is several entries, each with its own log index ([ADR-0226](0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md)).

## Considered Options

- $A \prec B$ holds unless B occurs before A
- $A \prec B$ holds only when A occurs strictly before B
- A per-desideratum choice of reading
- A tie widened to events within a time window

## Decision Outcome

Chosen option: "$A \prec B$ holds unless B occurs before A", because it states the goal itself, fails a history at the moment the goal becomes impossible, and gives an optional event its intended meaning.

The decision has four parts.

1. **$A \prec B$ means $\neg(B \prec A)$.**
   It is met when A occurs before B, when A and B occur in the same step, when A occurs and B never does, and when neither occurs.
   It is broken only when B occurs and A has not yet occurred.
   An event that never occurs is placed after every event that does.
2. **A group on the left is its first member.**
   "$(A_1 \lor A_2) \prec B$" orders the earlier of $A_1$ and $A_2$ before B.
   By the reading above it is met when either member does not follow B, so a history that has only the fallback still earns its credit.
   The conjunction $\neg(B \prec A_1) \land \neg(B \prec A_2)$ is a different claim, that neither member follows B, and it is not what a fallback means.
3. **A tie in a recorded history is one ledger entry.**
   Two events are simultaneous when one ledger entry records both, or when a rule of the chance model puts one at the other's entry.
   An example of such a rule is the one by which public awareness, a public exploit or observed attacks end an active embargo at once, even before the ledger records the exit.
   Events of separate entries are ordered by log index, however close their times.
   Whether B followed A within a bounded time is a different goal, a path preference with an allowance, such as the 24-hour allowance of ADR-0226 and the service-level expectations of Issue #6717.
   It never widens a tie.
4. **The reading holds for the whole catalog.**
   The chance walk, the implication search, the baselines and the case scores use it for every desideratum, the original twelve included.

### Consequences

- Good, because a desideratum over an optional event rewards the history that never needed it.
- Good, because a fallback desideratum such as "a fix or a mitigation before public awareness" grades a fix first above a mitigation only, and both above neither.
- Neutral, because the original twelve change only where two of their events occur in one step, which the baselines show.
- Bad, because every baseline and every generated page that depends on a baseline must be rebuilt, and a reader comparing a baseline with the original research must know which reading each uses.

## Validation

The requirements that carry each part name their tests.
A test scores one history of each kind that part 1 lists (A before B, a tie, A without B, neither, and B before A) and asserts its result.

## Pros and Cons of the Options

### $A \prec B$ holds unless B occurs before A

- Good, because it fails a history at the moment the goal becomes impossible.
- Good, because an event that never occurs needs no special case.
- Bad, because a history in which nothing happens meets every desideratum about the events that did not happen; the scope of a desideratum, not its reading, must exclude such histories where that matters.

### $A \prec B$ holds only when A occurs strictly before B

This is the walk's reading today.

- Good, because it needs no change.
- Bad, because a desideratum over an optional event is broken in the history it most prefers.
- Bad, because a tie counts against both orders, so neither $A \prec B$ nor $B \prec A$ holds.

### A per-desideratum choice of reading

- Good, because each desideratum could take the reading its author meant.
- Bad, because every consumer must ask which reading applies, and two readings make the implication search compare unlike claims.

### A tie widened to events within a time window

- Good, because a teardown minutes after a signal reads as the same moment as one in the same act.
- Bad, because the window becomes a parameter of every desideratum, and the chance walk has no time to match it.
- Bad, because ADR-0226 already measures closeness in time as its own goal, so a window here would count the same gap twice.

## More Information

The Tasks that carry this decision are children of Epic #6721.
