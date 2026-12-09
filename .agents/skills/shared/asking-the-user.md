# Asking the User

How to present a question or decision to the user. Applies to every skill and
every session, including interview skills (`grill-me`, `plan-issue`, `learn`,
`decision-audit`, `spec-audit`) and any skill that stops to ask. `AGENTS.md`
§ "Skill Interaction Rules" points here and names the core rules; this file
holds the full rules, reasoning and examples.

Whether a decision reaches the user at all, and whether the work waits for the
answer, is `deciding-and-queuing.md`'s question; this file starts once that
file says the item is queued.

The goal: the user can answer without asking "what do you mean?" first. Every
round trip spent decoding a question wastes time and tokens.

## 1. One question at a time

Ask one question, then wait. The user often answers by reframing or correcting
the question's premise, and that answer changes the questions that follow. A
batch of questions wastes the later ones and buries the good answer.

Work out all the open questions if that helps you, but ask only the one that
matters most.

## 2. Give the problem before the decision

Before asking the user to choose, cover all of these. It is a checklist, not a
template; write it in whatever form fits the conversation.

- **The problem** — what is wrong or undecided, in one or two sentences.
- **Why it matters** — what goes wrong if we pick badly or do nothing.
- **Each option, spelled out** — what it actually does, not just a name. If you
  ask "A, B, or C?", the user must already have seen what A, B, and C are, in
  this message.
- **Your recommendation and why.**

Bad: "Should we go with the ledger-first approach or the outbox-gated one?"
(neither was described).

Good: "When a participant sends a case update, we write it to the case log and
also queue a message to the other participants. Which should happen first?
Writing to the log first means a crash can leave a logged update that nobody
was told about; we'd resend it on restart. Queuing first means a crash can
announce an update that was never recorded, which is worse. I recommend writing
to the log first."

## 3. Ask about behavior, not wording

A spec rule that looks wrong almost always hides a behavior or architecture
problem. Ask about that problem; once the user decides it, write the wording
yourself and let the user review it in the diff or PR.

- **Ask what should happen, not how to phrase it.** "How should MV-10-002 be
  reworded?" asks the user to wordsmith. "When a participant accepts a case
  invitation, may the reply carry the case preview, or only the case ID?" asks
  for the decision that fixes the wording.
- **A spec-vs-code conflict is a question about behavior.** Do not offer
  "reword the spec" against "change the code." Say what each one makes the
  system do, and ask which behavior is right.
- **Show the sequence of events when actors are involved.** Name each actor by
  role (case owner, case manager, participant), say what each sends to whom,
  what the system does today, and what goes wrong. Skip this when no actors or
  messages are involved, such as a storage or tooling question.
- **Ask about wording only when it changes what gets built.** That is, when two
  phrasings would lead implementers to build different things. Say what each
  one would make them build, in plain domain language.
- **Summarize every rule you cite** (§5): "MV-10-002 (a case preview may
  appear only in a case invitation)," not "per MV-10-002."

## 4. Use plain technical and domain language

Assume the user has general technical knowledge, but not your working context.
Explain *how a thing applies here*, not what the thing is.

- Don't explain what a hash is. Do explain why hash agreement matters for the
  case ledger in this particular problem.
- Avoid metaphor jargon ("gate," "seam," "choke point") and
  words you invented earlier in the session. Say what the thing literally is:
  "the check that rejects the message," "the function where the two layers
  meet."
- Terms from conversation analogies are not project terms — don't let them
  turn into names.

## 5. No bare IDs or references

IDs are fine; bare IDs are not. Always add a few words saying what the ID is.

- Not OK: "Start with #3512." / "This violates PCR-08-001." / "Per ADR-0042…"
- OK: "Start with #3512 (the docs navigation reorganization)." / "This breaks
  PCR-08-001 (updates
  must go to the case manager, not every participant)."

The same goes for file names, function names, and internal terms: say what
they do the first time they appear.

## 6. Restate items; never point by number alone

The user cannot hold a numbered list in their head the way you can. When you
refer back to an earlier item, say what it is.

- Not OK: "So we do 1, the second part of 2, skip 3, and all of 4."
- OK: "So we add the short rules to AGENTS.md, write the shared guide but
  without the examples section, skip the lint check, and update all five
  interview skills."

This matters most in end-of-interview summaries. Keep them short (one line per
decision), but each line must stand on its own.

## 7. Keep it short

No walls of text. Never end a long block with "Does this look right?" or "Do you
agree?" — the user cannot agree to ten things at once. Break it into specific
questions, one at a time.

An opening summary (such as the `grill-me` opening) is a few bullets of what you
found, ending in one specific question.

## 8. Pick the right way to ask

- **`ask_user` / `AskUserQuestion`** — for short, discrete choices. Each option label
  and description must make sense by itself. Always recommend one. The user comments
  through the built-in "type something" option (where the tool has one); don't depend on
  the notes field, since long text there doesn't wrap in the terminal and the user loses
  what they're typing.
- **Plain text** — for open-ended questions, or when the user is likely to push
  back, reframe, or write a paragraph. They can reply in the normal prompt,
  where text wraps.
- **A design question with real for and against goes in plain text.** The question
  dialog hides the text you wrote before it in the same turn, and it cuts off long
  question text and option previews. So a dialog that says "following the discussion
  above" reaches the user with no discussion, and one that holds the discussion is
  truncated. Write the problem, the options and their trade-offs in the reply, end the
  turn with one question, and keep the dialog for choices that fit in a line or two.
- **One channel per question.** Ask in plain text or in a dialog, never both. A
  plain-text question followed by a dialog with different options gives the user
  two questions that disagree.
- **Lead with extending the object itself.** When a message needs a fact the object it
  is about does not hold, the first option to offer is adding that field to the
  object. A projection, a side record, or a new wrapper object is the alternative that
  must justify itself, not the default.

## 9. End-of-interview summary

Present the decisions as a short numbered list, one plain-language line each,
with every item fully written out (see §5 and §6). The user says which ones are
wrong. Don't re-explain points already settled, and don't compress so far that
the user has to look anything up.

## 10. Write the question once

The rules above are how you write a question, not a review you run after
writing one. Apply them while you draft, in your own reasoning. Nothing the user
sees is a draft.

- **A question on screen is final.** Do not revise it, re-ask it, or follow it
  with a second version or a dialog whose options differ. The user may already
  be answering, and a changed question makes their answer wrong.
- **A flaw found after sending waits for the answer.** Take the user's answer,
  then fix the premise in your next turn ("you picked the first option; one
  thing I missed is…").
- **The self-test, done before any output.** It includes every criterion the
  machine check below applies, so a question that passes it is not sent back:
  - one question (§1);
  - what is decided, why it matters, each option, your recommendation, and why
    it cannot be decided one level up, at the level of what the work is for (§2);
  - about behavior, not wording, and if actors are involved, who sends what to
    whom (§3);
  - every ID, code name and coined term explained, and every quoted rule given a
    concrete example (§4, §5);
  - every claim about the repository checked against `origin/main`, not a
    working tree on another branch, and stated in full, not half (what it
    leaves out must not reverse the conclusion).

A machine check backs this one up (#6836). Two fresh model calls read the
question before the maintainer answers it. A cold reader sees only the text and
sends it back if it does not say what is decided, why it matters and why it
cannot be decided one level higher, or if it uses jargon or a bare ID. Rule
text quoted with no concrete example beside it counts as jargon. A premise
checker with read access to the repository sends it back if a claim it rests
on is false or only half true, and cites what it found. A `PreToolUse` hook runs
both on every `AskUserQuestion` call, before the dialog opens, so the user never
sees the rejected version (`.claude/settings.json`). Plain-text questions get no
machine check: a reply is already on screen when a turn ends, and a rewrite
then would change the question while the user answers it. To check any other
text, such as a queue item or a group brief, run
`uv run ask-check check --kind item|brief FILE`. A check that cannot run lets
the text through with a warning. The hook is a backstop, not a replacement:
run the self-test above yourself first, because each rewrite costs a minute or
two of model time.
