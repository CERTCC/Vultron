---
stakeholder_type: [process-researcher]
level: 500
page_type: explanation
subject: neutral
description: >
  The superseded comparison of the authored action rules with the action rules generated from option bands, kept as history until the bands are removed.
---

# Action Rules Against Option Bands

{% include-markdown "../../includes/not_normative.md" %}

!!! note "Superseded"

    This page keeps a superseded comparison as history.
    [ADR-0235](../../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md) replaces the option bands with the goal-by-goal judgment of [Case Advice](case_advice.md).
    It makes each authored rule a good practice or an expectation, as [Expectations and Good Practices](expectations_and_good_practices.md) explains.
    The bands, the generated rules and this page stay until Task [#7125](https://github.com/CERTCC/Vultron/issues/7125){:target="_blank"} removes them.

This page compares two kinds of advice for the Coordinated Vulnerability Disclosure (CVD) process.
An **authored action rule** suggests an action to a role at a position, and says why.
[Recommended Action Rules for CVD](../other_uses/action_rules.md) lists them.
The superseded case advice put each open option in an option band by its outcome shift for each vendor ([ADR-0200](../../adr/archived/0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md)).
A disagreement between the two marked a wrong rule or a blind spot in the chance model, and only a person could say which ([ADR-0216](../../adr/archived/0216-action-rules-span-cs-rm-em-and-pec-and-authored-rules-are-compared-with-rules-generated-from-move-advice.md)).

The rest of this page describes the superseded comparison in the present tense, as the code still computes it.

Read [Option Bands Against Pathology Cases](../../research/option_bands.md) first: it defines the bands, the outcome shift, and the desiderata this page names.

## How to read this page

A **position** is one vendor's report management (RM) state, its compound case state (CS), and the case's embargo management (EM) state.
This page covers every position that a walk of the one-vendor chance model reaches.

A **pattern** names a set of positions.
Its CS part, such as `VFdp..`, matches a case state letter by letter, and a dot matches either letter.
A part such as `RM ACCEPTED, DEFERRED` names the states it matches, and a part that is left out matches any state.
A pattern on this page can also cover combinations of states that no walk reaches, but it never covers a valid position where its row does not hold.

An option's **band for one vendor** is harm-free when the deciding part of the vendor's outcome shift is positive, and unhelpful when it is not.
Case advice reads the history of a position as well as its states.
A desideratum that a history has already met or broken changes by nothing, so two histories that reach one position can give one option two bands.
At such a position this page states a **conditional verdict**: each band, with the desiderata whose state gives it.

The state model forces some steps.
At `vfdP..` the vendor becomes aware next, and beside a public exploit the public does.
A **forced** step happens anyway, so no band can say whether an authored rule serves it, and the comparison shows such a rule as not measured.

The chance model holds no state for a vendor's consent to an embargo (PEC), so no position on this page holds one.
An authored rule with a PEC part is therefore undecided at every position here.

Some authored rules name the **terms goal** in place of desiderata: the Case Owner's rules that reject a proposed embargo or revision, and the rules that propose shorter terms.
The terms check marks each embargo proposal, and each Case Owner decision on one, good, bad or no mark by its dates ([ADR-0230](../../adr/0230-an-embargo-proposal-and-its-answer-are-judged-by-their-terms.md)).
A position of the chance model holds no dates, so a terms-goal rule is undecided at every position here.
The case shadow tool judges such a rule on a real case, by the mark of the decision made from the point the analyst looks at.

A rule number is the rule's place in the table of authored rules on [Recommended Action Rules for CVD](../other_uses/action_rules.md).

## The generated rules

A **generated rule** groups the positions where case advice always gives an option the same band, whatever desiderata are still open.
Its role is the vendor for an RM or CS option, and for an EM option the role that may take that option, or any role.

{% include-markdown "./_generated_action_rules.md" %}

## The comparison

At each position, the comparison gives each authored rule that matches one of five results:

- An **agreement**: the rule names desiderata, and the option its action makes is harm-free for the vendor; or the rule names the terms goal, and its decision's terms mark is good.
- A **rule disagreement**: the rule names desiderata, and the option its action makes is unhelpful for the vendor; or the rule names the terms goal, and its decision's terms mark is bad.
- A **misplaced rule**: the state machines do not allow the option of the rule's action here, or the rule's roles may not take that action.
- An **unscored rule**: the rule's action has no band here, because it changes no state, its step is forced, its option is one that case advice does not score, or the rule names no desideratum.
- An **unclaimed option**: an option is harm-free for the vendor, and no matching rule names an action that makes it.

A rule disagreement whose rule cites a blind spot of the chance model names the issue that tracks the blind spot.
The comparison resolves nothing, and it changes neither the authored rules nor the generated rules.

{% include-markdown "./_action_rule_comparison.md" %}

## Rebuilding this page

The tables on this page come from the current case advice and the authored rules.
The command `uv run action-rules-docs --write` rebuilds them.
A test fails when a committed table differs from what the command builds.
Nobody edits the tables by hand.
