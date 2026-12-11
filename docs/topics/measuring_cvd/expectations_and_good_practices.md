---
stakeholder_type: [process-researcher]
level: 500
page_type: explanation
subject: neutral
description: >
  How an authored action rule becomes a good practice or an expectation, the two claims an expectation can make, how case advice checks each expectation at every position of one vendor, what a failed expectation means, and the result of each expectation.
---

# Expectations and Good Practices

{% include-markdown "../../includes/not_normative.md" %}

An authored action rule is a person's claim about what a role can do at a position of a Coordinated Vulnerability Disclosure (CVD) case, and why.
Each authored action rule is one of two kinds: a good practice or an expectation.
This page explains the two kinds, how case advice checks each expectation, and what a failed expectation means.
The page is for people who study the CVD process, and no part of it is normative.
[ADR-0235](../../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md) records the decision that this page explains.

Read these pages first:

- [Case Advice](case_advice.md) explains how case advice judges each open option desideratum by desideratum.
- [Recommended Action Rules for CVD](../other_uses/action_rules.md) lists the authored action rules, each with its role, its reason, its pattern and its kind.

---

## Two kinds of rule

The kind of a rule depends on what its action changes.
The chance model holds the vendor's report management (RM) state, its fix path, the public state of the case, and the case's embargo management (EM) state.
It also holds the case's defensive facts: whether a mitigation or a detection is available or published, and whether a fix is published.
At a proposal, it also holds the Case Owner's consent to that proposal, because the CASE_MANAGER does not start an embargo that the Case Owner declined.

- A **good practice** is a rule whose action changes no state that the chance model holds, at every position that its pattern matches.
- An **expectation** is a rule whose action changes a state that the chance model holds, at every position that its pattern matches.

The kind is read from the rule alone: from every CS and EM state that its pattern can match, not from a walk of the model.
The code refuses a rule that would be both kinds, so the authored table splits such a rule by its case-state part.
For example, a publication rule that matches positions before and after public awareness is two rules in the table, one of each kind.

A good practice or an expectation suggests an action and never forbids one.
A person can take any open option.

---

## Good practices

A good practice is an action that the model cannot see, because it changes nothing that the chance model holds.
Good practices include:

- monitoring for attacks;
- a publication of the vul after the public is aware, because only the first publication makes the case public;
- an answer to an embargo revision, because the embargo in force stays whatever the Case Owner answers;
- a proposal of shorter terms while a proposal is open, because it keeps the EM state.

Each good practice has a role that takes it, a reason, and a pattern over one vendor's position.
The column "Kind" of the [rules table](../other_uses/action_rules.md#cvd-action-suggestion-rules) marks each good practice, with its roles and its reason.

The case shadow tool shows, for each participant, one list of what it could do next: its open options, then the good practices that apply to it.
A good practice applies when its pattern matches a vendor's position and its roles include one of the participant's roles.
A vendor's list reads its own position, and the list of any other participant reads every vendor's position.
A good practice never removes an option from the list, and an expectation never appears in it.

---

## Expectations

An expectation makes one claim for each desideratum that the rule names, at the positions its pattern matches.
A rule makes one of two claims for a desideratum:

- **Serves**: its option meets the desideratum or improves its odds.
  Most expectations make this claim.
- **Breaks no goal**: its option neither breaks the desideratum nor raises the risk to it.
  A rule makes this claim for an action that earns nothing when it is taken at the right time and only avoids a break ([ADR-0229](../../adr/0229-a-close-is-judged-against-the-closers-completion-events.md)).

The rules that close the case make the second claim for the vendor's completion goal.
That goal is two desiderata.
$\evF_i \prec \evC_i$ puts the vendor's own fix before its close.
$\evP, \evEx \prec \evC_i$ puts public awareness and the embargo's exit before the close, in the cases where the vendor learned of the vul before the public did.
A close after both are met moves no desideratum, so a "serves" claim would fail wherever the work is done.
A close that comes before the vendor's fix, before public awareness, or before the exit of an active embargo breaks the goal, and the check fails where the option does that.
In a case where the public learned of the vul before the vendor did (P before V), the second desideratum no longer applies, so the check does not read it.
Proposing an embargo, publishing before the public is aware, publishing a mitigation or a detection, and closing the case are expectations.
A published mitigation or detection is a fact of its own, not public awareness.
A pattern does not read a defensive fact, and the check reads each position where the case holds none.
So the check judges each publication by the fact it causes: a mitigation by the desiderata that put a fix or a mitigation before an exposure, and a detection by $\evDtpub \prec \evA$.
An expectation that only repeats a desideratum is not in the authored table: [Rules the desiderata already state](../other_uses/action_rules.md#rules-the-desiderata-already-state) lists each one, and the same check runs on it.

A test checks the claim at every valid position of one vendor that the pattern matches.
The check uses the goal-by-goal judgment of case advice:

- It checks only the named desiderata that are in play at the position.
  A named desideratum that is not in play there is settled: met, broken, no longer applies, unknown or not scored.
  An option cannot change a settled desideratum, so the check shows it as settled and does not check it.
- For a "serves" claim, the check passes when the option meets the desideratum, or puts it in a higher likelihood zone than the zone of its chance value.
  A rise inside one zone shows only as its `+` mark, and it does not count.
- For a "breaks no goal" claim, the check passes unless the option breaks the desideratum, or puts it in a lower likelihood zone than the zone of its chance value.
  A fall inside one zone shows only as its `−` mark, and it does not fail the claim.

The check uses no summed score.

### Patterns

A **position** is one vendor's RM state, its compound case state (CS), and the case's EM state.
It also holds the vendor's participant embargo consent (PEC) state for the embargo in force and for an open proposal.
A **pattern** names a set of states for each part, or matches any state.
Its CS part, such as `VFdp..`, matches the six letters `vfdpxa` one by one, and a dot matches either letter.
A part that the case reading does not hold is undecided.
When every other part matches, the pattern neither matches nor fails to match there.
The joint positions of the chance model hold no consent state, so an expectation with a PEC part is undecided at each of them.
Such an expectation is checked instead where the vendor holds every role and has an open Invite to the proposal.
The vendor is then the Case Owner too, so its answer decides whether the embargo can start.

---

## What a failed expectation means

An expectation fails at a position when its option does not do what the rule claims for a named desideratum that is in play.
For a "serves" claim, the option neither meets the desideratum nor puts it in a higher zone than the zone of its chance value.
For a "breaks no goal" claim, the option breaks the desideratum or puts it in a lower zone.
A failure marks one of two things:

- a wrong expectation, which the person who wrote the rule corrects;
- a blind spot of the chance model: a gap that work on the chance model could close.

Only a person can say which.
The comparison resolves nothing, and it changes neither the rules nor the chance model.

A failed expectation fails the test suite, unless its rule cites an open blind-spot issue.
The code exempts every failure of a rule that cites such an issue, at any position.
So a change that breaks a sound expectation shows in its own pull request.
A cited failure keeps the test suite green and stays visible on this page, with its issue.
Closing the issue means removing it from the code's list of open blind spots.
A rule that still cites it is then refused when the authored table loads, so the test suite fails until someone corrects the rule.

### A desideratum taken as given

Some claims rest on a premise that the chance model leaves out on purpose, so no check of them can pass ([ADR-0240](../../adr/0240-an-authored-rule-asserts-a-goal-whose-premise-the-chance-model-leaves-out-and-is-not-checked-on-it.md)).
A rule **asserts** such a desideratum under that premise.
The test does not check an asserted desideratum at any position.
This page and the rules table show it as taken as given, with its premise in full words.
A rule that asserts every desideratum it names is not checked.

The embargo rules assert that the fix is deployed before the public is aware ($\evD \prec \evP$).
The chance model gives public awareness the same weight with or without an embargo, and it has no clock.
[Can a Chance Model See an Embargo's Protection?](embargo_protection_chance.md) gives the reasons.
The claim of these rules is still sound, for this reason:

{% include-markdown "../../includes/embargo_lowers_public_awareness.md" %}

---

## The results

At each position that its pattern matches, an expectation has one of these results:

- **Met or improved odds**: the option meets, or puts in a higher zone, each desideratum in play at the position that the rule claims to serve.
- **Broke no goal**: the option neither breaks nor puts in a lower zone each desideratum in play at the position that the rule claims to break nowhere.
  A rule that makes both claims and holds both shows both labels on one result.
- **Failed**: the option does not do what the rule claims for a named desideratum that is in play.
  The result names each such desideratum, as "not met or improved odds" or as "broken or at higher risk".
  A failure fails the test suite.
- **Failed at a blind spot**: the same, but the rule cites an open issue for a blind spot of the chance model.
  The test suite passes, and the failure stays on this page.
- **Not checked**: the step happens anyway, the action changes no state here, the state machines allow no such option here, the chance model holds no step for the option, the rule names no desideratum, the rule names the terms goal, the rule takes each desideratum it names as given, or each named desideratum is already settled.
  The chance model holds no step for a publication of a mitigation or a detection where the state requires one event next, as beside a public exploit with an unaware public, or where the case has no other step.
- **Undecided**: the pattern reads a state that the position does not hold.
- **No valid position of one vendor matches it**: the pattern matches no position of the one-vendor model, so nothing is checked.

A **forced** step is one that the state model takes next whatever anyone does, such as the public becoming aware beside a public exploit.
No participant chooses it, so an expectation whose action is a forced step is not checked there.
Two histories can reach one position and give two results, because a history can already have met or broken a desideratum.
Such a row says "by history" and gives each result.
A rule number is the rule's place in the [rules table](../other_uses/action_rules.md#cvd-action-suggestion-rules).

{% include-markdown "./_action_rule_expectations.md" %}

The command `uv run action-rules-docs --write` rebuilds these tables from the current case advice and the authored rules.
A test fails when a committed table differs from what the command builds.
Nobody edits the tables by hand.

---

## The comparison that expectations replace

An earlier design compared each authored rule with action rules generated from a band for each option ([ADR-0216](../../adr/archived/0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md)).
ADR-0235 supersedes it: an expectation is now a test against the goal-by-goal judgment, and a good practice joins the list of next actions.

---

## In a two-party case

A two-party case has one reporter and one vendor.
The checks on this page already read the position of one vendor, so they do not change.
In the case shadow tool, the reporter's list of next actions reads the one vendor's position.

---

## Further reading

- [Case Advice](case_advice.md) — the goal-by-goal judgment that checks each expectation.
- [Recommended Action Rules for CVD](../other_uses/action_rules.md) — the authored rules, and why they are a source of checklists, not an algorithm.
- [Run the Case Shadow](../../howto/run_the_case_shadow.md) — how to read the list of next actions for a real case.
- [Open Questions](open_questions.md) — what the measures still leave open.
