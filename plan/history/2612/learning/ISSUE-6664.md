---
title: "A rule that says what is done needs no clause saying what is not done; such clauses are leftovers of the replaced design"
type: learning
timestamp: "2026-12-04T20:00:00Z"
source: ISSUE-6664
---

**Trigger.** You write or revise a decision record or spec rule and add
"…, and never <the old or other form>" or "…, not <Y>" after a sentence that
already says what an actor does.

**Claim.** If the sentence says what is done, the contrast adds nothing. It is
usually left over from the design the sentence replaced, and it keeps the old
form alive in the reader's head. Where exclusivity matters, "only" says it in
the positive. A "never" is the rule itself only when no positive statement
implies it, such as "a timeout never stands in for a participant's judgement".

**Evidence.** Reviewing ADR-0213 (PR #6650, the consolidation of ADR-0114,
ADR-0116 and ADR-0172), the maintainer asked about "The Case Owner sends the
CASE_MANAGER its own `Invite(...)`, and never a recommend-actor `Offer(Actor)`":
"if i said what I do, I don't have to say what I don't do, do I?" Of the
ADR's 14 uses of "never", 5 were redundant contrasts, 3 were real
prohibitions, and 6 were plain description. Earlier in the same run, the
maintainer asked for SIG-01-004 and SIG-03-006 to lead with what must hold:
"Foo must carry either Bar or Baz, not quux. Start with what it should be, not
what it must not be." The guard that allows one obligation per statement
(MS-03-007) had pushed SIG-03-006 back into a "MUST refuse when…" form until it
was restated positively.

**Implication.** Writing rules for ADRs, spec statements and rationales:

- State what is done.
- Use "only" for exclusivity.
- Keep "never" or "MUST NOT" for a prohibition that has no positive
  counterpart.
- Pair this with a Simplified Technical English pass: short sentences, one
  idea each.

A candidate home is the docs style guide and the spec-authoring rules
(`notes/spec-authoring-rules.md`). A lint for ", never" and ", not" contrasts
in ADR and spec text could flag cases for review.

**Promoted**: 2026-12-11 — the maintainer's ruling is captured in `notes/spec-authoring-rules.md` § "One Obligation per Requirement" (state what is done).
Docs PR: https://github.com/CERTCC/Vultron/pull/7336.
