---
title: >-
  A notes rule written as a slogan headline over a description of today's code
  tells a later agent nothing to do
type: learning
timestamp: '2026-12-07T20:30:00+00:00'
source: ISSUE-6077
signal: theme-candidate
---

**Trigger.** You add a numbered invariant or rule to a `notes/` file, and
it starts with a bold headline in the form "X does A; B is not C". The text
under it says what the code does now: which node reads which key, what a
record holds.

**Claim.** A headline like that seems to say something, but it gives the
reader no action. The text under it describes the current code, so a later
agent learns the present state of the code but not what to keep when they
change it. NF-08 asks each item for rule + reason + one citation. "Rule" has to
mean an instruction: when it applies ("when you change X"), what to do, and
what breaks if you don't.

**Evidence.** In PR #7059 (#6077) the builder added invariant 4 to
`notes/case-proposal.md`: "**A decline states its reason; an outage is not a
decline.**" The text under it described the decline node, the blackboard key and
`SynchronousCallOut.refusal_reason_key`. The maintainer, on reading it: "those
sorts of terse rules seem meaningful at first glance but i'm not clear on what it
actually means we should do." The rewrite said what to do:

- *When you change the admission arm:* a backend *no* writes a decline record
  holding the reason, and sends that reason on the `Reject`.
- An *error* writes no record and sends no `Reject`, so the proposal stays
  held.
- *Reason:* a decline record blocks the proposal for good, so a decline
  recorded for an outage cannot be undone.

A related queued learning,
`20261030-5220-split-agents-turn-a-must-not-half-into-a-descriptive-sentence.md`,
saw the same thing in specs: a duty, once split out, reads as a description.

**Corroboration to look for.** Other numbered invariant lists in `notes/`
(`case-proposal.md` items 1–3, `bt-pitfalls.md`, `embargo-lifecycle.md`) whose
bold headlines a reader cannot act on without reading the code. If a second
note shows it, a candidate fix is a notes-writing-guide rule. It would say: an
item's lead sentence names the situation and the action, and a description of
current code goes in a docstring. A pr-triage check for a bold "X is Y"
headline with no imperative in the item could back it up.
