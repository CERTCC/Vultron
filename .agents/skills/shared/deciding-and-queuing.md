# Deciding and Queuing

What an agent decides for itself, and what it puts in front of the maintainer.
Every skill and every session follows it, including an orchestrator that relays a
sub-agent's question. `asking-the-user.md` covers *how* to word an item once it
is queued; this file covers *whether* it is queued at all. The rules are
PAD-21 in `specs/parallel-development.yaml`; ADR-0231 records why they take
this shape.

An interview the maintainer started (`grill-me`, or `plan-issue`'s interview)
is the maintainer choosing to engage, so its questions are not queued items.
The choices the agent makes afterwards, in the text it writes, are.

The goal: the maintainer sees every consequential choice an agent filled in for
itself, and nothing else. Fewer questions is a result, not the target. The
larger failure seen so far was a consequential choice that the maintainer never
saw (Epic #6832, "Evidence").

## 1. Intent belongs to the maintainer; means belong to the agent

- **Intent** is what the protocol does for actors, what a requirement is for,
  priority and scope, and whether a rule is wrong.
- **Means** is everything else: how code is built, which of two equivalent
  fixes to take, labels, merge conflicts, and following a rule that fits the
  case.

Decide means yourself, and list each one that a reviewer could have made
differently under "Decisions I made" in the PR body (`pr-body-guide.md`). Do
not list a step that the issue or a rule spells out.

## 2. The queue test

Queue a decision only when both halves hold:

1. **You filled a gap.** Nothing the maintainer approved (the issue, its
   acceptance criteria, a spec, a note, an ADR, a recorded answer) settled it.
2. **The result reaches beyond the PR.** The decision does one of these four
   things:
   - It departs from, or adds to, the issue's acceptance criteria.
   - It picks between two rules that disagree, or it follows a rule whose
     stated reason does not fit the case. Write the item in one line even when
     you comply. Example: one rule says to send a refusal notice and another
     says to send none; you follow the second, and the item says which
     participants now get no message.
   - It picks one reading of ambiguous rule wording, and the readings differ
     in what actors receive. Example: an ADR says an act "names its cause",
     and one reading forbids a reply that names two causes.
   - It writes a spec, note or ADR that other work builds on, or changes its
     status.

**Not queued, however far the result reaches:**

- building exactly what the issue asked for;
- following a rule that fits the case;
- a step a rule requires, such as opening the PR, posting a required review,
  or filing a required Concern;
- housekeeping that is easy to undo, such as reopening or relabeling an issue.

Uncertainty alone does not queue a decision. If you are unsure which of two
equivalent fixes is better, that is means: pick one and list it.

## 3. Ask one level up

Before you queue a narrow question, climb to the intent question underneath it
and queue that one. "May this one message type skip the check?" is narrow.
"What is the check for, and does this message need it?" is the level up. The
answer to the higher question usually settles the narrow one and the next three
like it.

## 4. A rule the case contradicts

When the case in front of you contradicts a rule (the rule's stated reason
does not cover it, or following the rule defeats its own purpose), do not
write a one-off exception. Rewrite the rule so that it says its purpose and
the case fits, build on the rewrite, and queue the rewrite. The rewrite
changes shared text, so it holds the PR (§ 7).

An inverted premise is the same event: the work showed that something the
issue, its specs or its ADRs rested on is wrong. `completeness-doctrine.md`
§ "Gate 2" applies this section to it.

## 5. An emerging rule

When the work shows a rule nobody has written yet:

- **The work depends on it:** write it into the spec, note or ADR it belongs
  in, and queue it. It holds the PR (§ 7).
- **The work does not depend on it:** record it as a learning for `learn`
  (`upward-reflection.md`), and do not queue it.

## 6. Keep working

Stop and wait for an answer only when a "no" would throw away most of your
work. Otherwise, build your choice, queue the item, and keep going. A queued
item records the choice you built, so a later "no" is a follow-up, not lost
work.

## 7. What holds a PR

Two kinds of queued item hold their PR in draft until the maintainer answers:

- a change to a spec, note or ADR (§ 2, fourth kind, and §§ 4–5);
- a choice between two rules that disagree (§ 2, second kind).

A merged rule spreads: the next agent complies with it and never queues it. So
these wait. Every other queued item merges normally, and a later "no" becomes a
follow-up issue.

The PR body marks each such item `**Queued, holds this PR:**`, and that marker
is what keeps the PR a draft: `create-pr` opens a PR carrying one as a draft,
and `pr-execute` does not mark it ready on green CI while one remains
(`pr-body-guide.md` § "Decisions I made"). A held item is a list item that
starts with the marker; the marker quoted in prose or in backticks holds
nothing. Every skill counts held items with this one check (a count above 0
holds):

```bash
gh pr view <number> --json body --jq .body | grep -cE '^[-*] \*\*Queued, holds this PR:\*\*'
```

When the maintainer answers, re-mark the item `**Answered:**` with their words
or a link, then re-run `pr-ship`: with no held item left and CI green, it marks
the PR ready.

A rule that requires asking the maintainer makes that ask a queued item that
holds its PR. The one in force: ADR-0120 asks the maintainer before an
`accepted-provisional` ADR (one already built on by a tested spec, or two weeks
old, and not yet settled) is edited in place instead of superseded. Make the
edit you would recommend, queue it with the standing answer below applied, and
keep the PR in draft.

## 8. Past answers carry their reasons

Record each answer with the reason the maintainer gave, in their words. You may
apply a recorded reason to a new case, but queue that as "applied your reason
'…' (date) to …", so the maintainer sees the reach.

Any claim that the maintainer decided something quotes their words or links to
them. A paraphrase does not count, and neither does an orchestrator's own
choice passed down in a brief. A brief marks the maintainer's decisions with a
quote or link, and everything else as the orchestrator's choice.

### Standing answers

| Asked | Answer, in the maintainer's words | Reason given | Source |
|---|---|---|---|
| May an `accepted-provisional` ADR be edited in place (ADR-0120)? | "update ADRs in place where appropriate is approved" | An ADR should describe a decision as it stands today. If the decision hasn't changed and only its wording, details or references are out of date, fix the ADR in place so there is one current version. If the decision itself changes, write a new ADR that replaces the old one. (The maintainer chose this reason on 2026-12-03; the wording is the orchestrator's, at their request, not their words.) | Answer: [Epic #6832 audit, item 4](https://github.com/CERTCC/Vultron/issues/6832#issuecomment-7356267287); reason: [maintainer's choice, 2026-12-03](https://github.com/CERTCC/Vultron/pull/6930#issuecomment-7416913165); wording by the orchestrator at their request |

Applying a standing answer is itself queued ("applied your answer '…' to
ADR-NNNN"). It changes an ADR, so it holds the PR (§ 7).

## 9. Relays filter first

An agent that passes on another agent's question (an orchestrator relaying a
builder, or a main agent relaying a reviewer) is the first filter:

- **Means, or settled by a recorded answer to the same question (§ 8):**
  answer it yourself, and write the answer, with its quote or link, into that
  PR's "Decisions I made". A recorded reason carried to a new case is answered
  the same way, but the item is still queued, as § 8 says.
- **Otherwise:** rewrite it one level up (§ 3) and queue it. Only that
  sub-agent's work waits, and only when a "no" would discard most of it (§ 6).

A question is any choice a sub-agent hands up, whatever its form: a `Question:`
block, a reviewer's "decision for you", or a finding that asks you to pick. When
you do not own the PR body, send the answer back with its source, and the
sub-agent writes it under "Decisions I made" with that source: a means answer
as your choice, a recorded answer with the maintainer's quote or link. Your
own choice is never written as the maintainer's (§ 8).

The brief that launches a sub-agent sets it up to filter too. It points to
this file's queue test (§ 2), and it names the kind that briefs have gone wrong
on: a reading of ambiguous rule wording that changes what actors receive is
queued, not decided, even when the brief says to "decide from" that rule. It
marks each of the maintainer's decisions `Maintainer:` with a quote or link,
so everything unmarked reads as your own choice (§ 8).

## 10. Where a queued item goes

Every queued item goes in the PR body's "Decisions I made" list, marked
**Queued**, with what you built (`pr-body-guide.md`). How it then reaches the
maintainer depends on who can hear you: `completeness-doctrine.md` § "Ask, Then
Finish".

Before an item reaches the maintainer, check its wording against
`asking-the-user.md` § 10.
