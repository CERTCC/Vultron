---
status: proposed
date: 2026-12-03
created: 2026-12-03
updated: 2026-12-03
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the planning interviews of Epic #6832 (2026-11-30 and
  2026-12-02); the four session audits in that Epic's comments
informed: []
stakeholder_type: [project-contributor]
---

# Agents Queue Only the Decisions They Filled In

## Context and Problem Statement

One maintainer supervises several agents at once, across containers.
Each question an agent asks costs the maintainer a switch of context, and attention fades over a long session of monitoring.
Each choice an agent makes without saying so can ship a consequential change that nobody reviewed.

The session audits in Epic #6832 found both failures, but more of the second.
A participant who had left a case was quietly given no refusal notice.
A builder wrote a protocol ban into a spec rule from a narrow reading of one ADR word.
Spec rules were flipped and ADRs approved by the agents that wrote them.
An orchestrator labeled its own choice "the maintainer decided".
Of 35 sampled questions, 5 were already settled by a repository rule and 6 only asked permission to proceed.

Which decisions should an agent put in front of the maintainer, and which should it make and report?

## Decision Drivers

- Every consequential choice an agent makes stays visible to the maintainer.
- A question costs the maintainer's attention; an agent that waits costs only agent time.
- A merged rule spreads: the next agent complies with it and never asks about it.
- A question with jargon, missing context or a false premise wastes the round trip, whatever form it is asked in.

## Considered Options

- A reach test: ask about any decision whose effect reaches beyond the PR
- A queue test: queue a decision only when the agent filled a gap and the result reaches beyond the PR
- A dialog-shape hook as the main control on question quality
- Counting questions per day and how often the recommendation was taken

## Decision Outcome

Chosen option: "A queue test", because it is the only option that catches the silent choices the audits found without turning required steps into questions.

The maintainer owns intent: what the protocol does for actors, what a requirement is for, priority and scope, and whether a rule is wrong.
Agents decide means and list each such decision in the PR body.
A decision is queued only when the agent filled a gap that nothing the maintainer approved had settled, and the decision departs from the acceptance criteria, picks between conflicting rules, picks a reading of ambiguous wording that changes what actors receive, or writes shared text that other work builds on.
Agents keep working on their own choice while an item waits, and only a queued change to shared text, or a choice between conflicting rules, holds its PR.

### Consequences

- Good, because a consequential choice reaches the maintainer even when the agent was sure of it.
- Good, because a required step, such as opening a PR or filing a required Concern, is never a question.
- Good, because a waiting item stops only its own PR, and only when it changes shared text.
- Bad, because an agent must judge whether a gap was filled, and a wrong judgment hides a choice; the review on or about 2026-12-14 counts such misses.

## Pros and Cons of the Options

### A reach test

- Good, because it is simple to state.
- Bad, because reach alone made required steps into questions.
- Bad, because a choice between two conflicting rules passed as "complying is means", although it changed which actors get a message.

### A queue test

- Good, because the gap half removes the required steps, and the four kinds name the silent choices the audits found.
- Neutral, because it needs a written list of exclusions.

### A dialog-shape hook as the main control

- Bad, because every bad question the audits found was a problem of jargon, missing context or a false premise, not of the form it was asked in.

### Counting questions per day and taken recommendations

- Bad, because an agent waiting costs agent time, not the maintainer's attention.
- Bad, because a taken recommendation was reversed the same day twice, so it does not show that the question was needless.

## More Information

The rules are written in `.agents/skills/shared/deciding-and-queuing.md`, which every skill follows.
Epic #6832 holds the full list of decisions and the evidence.

Generated spec requirements: `parallel-development.yaml` PAD-21-001 through PAD-21-013.
