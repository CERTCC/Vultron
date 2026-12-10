---
status: accepted-provisional
date: 2026-12-08
created: 2026-12-08
updated: 2026-12-09
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the planning interview of Issue #6732; ADR-0226; ADR-0235;
  specs/status-dimension-objects.yaml SDO-03; specs/received-status-handling.yaml
  RSH-09; specs/case-event-history.yaml CEH-04, CEH-08; specs/case-shadow.yaml
  SHD-09
informed: []
stakeholder_type: [project-contributor]
---

# A Public-State Basis States Whether It Was Made Public on Purpose, and a Publisher's Own Deliberate Publication Is Graded as Its Choice

## Context and Problem Statement

The case shadow tool gives each line of a case's narrative one hindsight mark, which grades the step against the case advice open just before it (SHD-09).
A 🎲 chance mark grades nothing: it marks an event that no participant chooses.

The step that makes the public aware of the vul (P) is marked chance unless an embargo had ended on its own terms at or before it, and a P that a public exploit forced is chance in every case (SHD-09-013 to SHD-09-015).
The rule stands in for a fact the case does not hold: the ledger records that the case became public, but not whether a participant published.
So the rule misgrades two kinds of case.
A participant that deliberately publishes while an embargo it agreed to is in force gets a chance mark, which hides a bad step.
A leak after an embargo ended on its own terms is graded as if a participant chose it.

[ADR-0226](0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md) added the public-state basis: a status that raises P or X may state who made the information public, as the sender, another participant it names, someone outside the case, or unknown.
"The sender made it public" still covers both "we released our advisory" and "we pushed it to a public repository by mistake".

How does the case record whether the vul was made public on purpose, and how do the hindsight marks grade a publication by it, without turning one participant's account of another into blame?

## Decision Drivers

- A measure reads only a value from a fixed list (EMB-13-004, ADR-0226).
- A basis is its sender's observation of the world, recorded as received, and the measures choose no observation over another (RSH-09-016, CEH-08-009).
- A breach belongs to the case and is never counted against a participant (ADR-0226, part 5).
- A participant can break an embargo of its own free will, so a deliberate publication is not a planned disclosure (ADR-0226, part 1).
- On the case status the CASE_MANAGER adopts, a basis that names the sender is rewritten to name it as another participant, and the adopted status's author is the CASE_MANAGER (RSH-09-018), so a self-report reads as one only on the status its sender sent.
- A log from any implementation must be readable, so the fact cannot be one implementation's internal act.

## Considered Options

- A second field beside "who" states how, and only the publisher's own statement grades its step
- New values in the "who" list, such as "the sender published it" and "the sender leaked it"
- Any statement that a participant published on purpose grades that participant's step
- The publication act of this implementation's publish pipeline marks a publication as deliberate
- A protocol publication act of its own marks a publication as deliberate
- Keep the order rule, with no new fact

## Decision Outcome

Chosen option: "A second field beside 'who' states how, and only the publisher's own statement grades its step", because it is the only option that tells a deliberate publication from a leak with a value a measure reads, from a log of any implementation, without letting one participant's account of another put a mark on the other's step.

The decision has four parts.

1. **A basis states how the information was made public.**
   A public-state basis for P or X may state, beside who made the information public, whether it was made public deliberately, unintentionally, or in a way not known.
   The two fields are independent: "who" says whose act it was, and "how" says whether that act meant to publish.
   A basis that states no "how" reads as not known, so a peer that sends none is not refused.
   A basis for A states no "how", as it states no "who", because attacks are observed, not published.
   The receiver records the "how" as stated, like every other part of a basis.
2. **Only the publisher's own statement grades its step.**
   The hindsight mark of the step that makes the public aware reads the bases of the statuses the participants sent, never the adopted case status.
   It grades the step as a participant's choice only when that participant's own status states that it made the information public itself, deliberately.
   Another participant's statement about it, a statement that someone outside the case made it public, and a statement that it was unintentional or not known leave the step chance.
   The line shows every statement as stated and judges none of them.
3. **A deliberate publication is graded by whether its publisher was bound.**
   A publisher is bound when it is a signatory of the embargo in force at that step, or has lapsed from it because it agreed to an earlier version that this one revises: a revision continues the embargo it replaces (CEH-08-007).
   - A deliberate publication by a bound publisher is marked bad: the publisher broke an embargo it agreed to.
   - A deliberate publication by a publisher that is not bound is marked chance, with a reason that says the publisher had not agreed to the embargo in force. It was not part of the plan the case's signatories agreed.
   - A deliberate publication with no embargo in force, or after an embargo ended on its own terms, is graded by the case advice like any other step.
4. **With no "how" stated, the order rule stays.**
   A P with no basis that states its publisher's "how" keeps the current rule: chance, unless an embargo had ended on its own terms at or before it.
   A P that a public exploit forced stays chance in every case.

### Consequences

- Good, because a breach by a participant that agreed to the embargo is graded bad instead of hidden behind a chance mark.
- Good, because a leak after an embargo ended on its own terms, once stated as unintentional or as made public by someone outside the case, is chance instead of a participant's choice.
- Good, because a deliberate publication with no embargo in force is graded by the advice, where the order rule called it chance.
- Good, because a case whose participants send no "how" grades as it does today.
- Neutral, because the field is optional and recorded as stated: a participant that breaks an embargo can still state that its publication was unintentional, and its step is then chance. The measures read the case as its participants describe it.
- Bad, because it adds a field to a status update, which every implementation reads.
- Bad, because a chance mark for a deliberate publication by a publisher that is not bound widens what chance means.
  Chance now reads: "Grades nothing: an event no participant of the case chose under an embargo it agreed to. Either no participant chose it (an exploit made public, attacks observed, a leak), or the participant that published had not agreed to the embargo in force."
  So one deliberate act is chance during an embargo its publisher refused, and is graded by the case advice with no embargo in force.

## Validation

The requirements that carry each part name their tests: the basis field in `specs/status-dimension-objects.yaml` and `specs/received-status-handling.yaml`, and the grading in `specs/case-shadow.yaml` SHD-09.

## Pros and Cons of the Options

### A second field beside "who" states how, and only the publisher's own statement grades its step

- Good, because "who" and "how" are independent questions, each with its own short list.
- Good, because no participant's account of another participant changes the other's mark.
- Bad, because a publisher's own statement is needed, so a publisher that states nothing keeps the order rule's guess.

### New values in the "who" list

- Good, because it adds no field.
- Bad, because it joins two independent questions into one list, which needs a value for each pair, and "someone outside the case published it on purpose" is a pair no grade reads.

### Any statement that a participant published on purpose grades that participant's step

- Good, because a publisher that states nothing can still be graded from another participant's account.
- Bad, because one participant's account of another puts a mark on the other's step, which the case's no-blame rule for breaches forbids (CEH-08-009).

### The publication act of this implementation's publish pipeline marks a publication as deliberate

- Good, because the fact needs no statement from the participant.
- Bad, because a log from another implementation holds no such act, so the measures could not read it.

### A protocol publication act of its own marks a publication as deliberate

Idea #6912 proposes that publishing an advisory, a fix or an exploit be an activity of its own.

- Good, because the act itself shows the publication was deliberate, from a log of any implementation.
- Bad, because the act does not exist yet, and a participant that publishes outside the protocol sends none.
- Neutral, because it does not exclude the chosen option: if the act is built, it is a second source of the same fact, and the grade can read either.

### Keep the order rule, with no new fact

- Good, because nothing changes on the wire.
- Bad, because a breach by a participant that agreed to the embargo stays hidden behind a chance mark, and a leak after an embargo ended on its own terms stays graded as a choice.

## More Information

The parts of this decision become Tasks under Epic #6721.
If the publication act of Idea #6912 is built, its planning decides how the grade reads it beside a stated "how".
The requirement text they add, and the order they land in, are in `notes/embargo-ending-basis.md` § "Deliberate Publication and Leaks".
