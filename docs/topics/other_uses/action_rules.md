---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  Actions a role can take from each subset of states, and the transition each action causes.
---

# Recommended Action Rules for CVD

{% include-markdown "../../includes/not_normative.md" %}

Another application of the [CS model](../process_models/cs/index.md) is to
recommend actions for coordinating parties in CVD based on the subset of states that
currently apply to a case. What a coordinating party does depends on
their role and where they engage, as shown in the list below. As
described throughout this documentation, the Vultron protocol is intended
to synchronize state transitions across CVD stakeholders.

<!-- for spacing -->
<br/>

!!! info "Defining CVD Action Rules"

    A significant portion of CVD can be formally described as a set of action
    rules based on this model. For our purposes, a CVD action rule consists of:
    
    | Rule Component | Description                                                                                                                     |
    |----------------|---------------------------------------------------------------------------------------------------------------------------------|
    | Pattern        | The subset of states $Q^{cs} \in \mathcal{Q^{cs}}$ from which the action may be taken, narrowed by the states of other machines |
    | Role(s)        | The role(s) capable of performing the action                                                                                    |
    | Action         | A summary of the action to be taken                                                                                             |
    | Reason         | The rationale for taking the action                                                                                             |
    | Desiderata     | The desiderata the action serves or breaks nowhere, where the reason is one, or the goal the reason names in their place        |
    | Option         | The option the action makes, if any                                                                                             |
    | Kind           | A good practice or an expectation (see [Good practices and expectations](#good-practices-and-expectations))                     |

This rule structure follows a common user story pattern:

!!! note "Defining a CVD Action Rule"

    When a case is in a `state` $q^{cs} \in \mathcal{Q}^{cs}$, a `Role`
    can do `Action` for `Reason`, resulting in the `transition event`
    $\sigma \in \Sigma$

## CVD Action Suggestion Rules

The table below lists the authored action rules, which [ADR-0235](../../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md) sorts into good practices and expectations.
Each rule carries over one pattern and action of the original CS rules, shown in the column "Carried over from".
A rule that only repeats a desideratum is not in the table: [Rules the desiderata already state](#rules-the-desiderata-already-state) lists it.
A rule can be narrowed by the vendor's report management (RM) state, the case's embargo management (EM) state, or the vendor's consent to an embargo (PEC), wherever those states change what the rule is.
A rule names the desiderata that its reason serves, where its reason is one: situation awareness (SA) orders no events.
A rule that publishes a mitigation or a detection names the desiderata that its published fact serves, because that publication causes the fact and not public awareness ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md)).
The rules that close the case name the vendor's completion goal after "breaks no goal": a close once the work is done earns nothing, so the rule claims only that it breaks that goal nowhere it matches ([ADR-0229](../../adr/0229-a-close-is-judged-against-the-closers-completion-events.md)).
The Case Owner's rules that reject a proposed embargo or revision, and the rules that propose shorter terms, name the terms goal in place of desiderata: the terms check marks each such decision by its dates ([ADR-0230](../../adr/0230-an-embargo-proposal-and-its-answer-are-judged-by-their-terms.md)).
A vendor's rule that declines an embargo Invite has a reason of its own, because that answer decides only whether the vendor is bound, and case advice does not score it yet.
An action causes its case-state event or its defensive fact only the first time.
So a publication of the vul after the public is aware is still a valid action that changes no state, and so is a second publication of a mitigation.
The original rule that starts the Vulnerabilities Equities Process (VEP) of the US government is left out, because it is not a step of the protocol.
A rule suggests an action and never forbids one.

The column "Kind" says whether each rule is a good practice or an expectation.

The command `uv run action-rules-docs --write` generates the table from the authored rules, and a test fails when the table is stale.
[Expectations and Good Practices](../measuring_cvd/expectations_and_good_practices.md) explains how case advice checks each rule that is an expectation, at every position of one vendor.

{% include-markdown "./_action_rules_table.md" %}

!!! vultron "CVD Action Suggestion Rules Engine"

    The rules listed in the table above can be built into a rules engine that
    translates each state in the model to a set of suggested CVD actions.
    The detailed [case state listings](../../reference/case_states/index.md) in the
    references section show the original CS rules applied to each $q^{cs}$ state.

    Furthermore, much of the logic embodied in the rules above forms the basis of the
    [Vultron Process Models](../process_models/index.md)
    and
    [Behavior Logic](../behavior_logic/index.md).

## Rules the desiderata already state

Some of the original CS rules say only what a desideratum already says.
An example is "the vendor deploys its fix", which repeats that the fix is deployed before the public is aware ($\evD \prec \evP$).
Such a rule is not in the table above.
The table below lists each one, with the desiderata that already state it.

A rule is listed here when two things are true:

- Its option meets each desideratum that it names, or moves that desideratum to a higher likelihood zone, wherever the test checks it.
- It adds no role, condition or reason to what the desiderata say.

A test checks the first condition at every position of one vendor, in the same way that it checks an expectation.
If a change to case advice breaks it, the test fails, and the rule goes back into the table above.
The second condition is a person's judgment, made rule by rule.
A rule that cites an open blind-spot issue stays in the table above, because its failure is a known gap of the chance model.
A rule that takes a desideratum as given also stays in the table above, because no test checks that desideratum.

Each original CS rule is in one of the two tables, or in both when only some of its rules repeat a desideratum.
The rule that starts the VEP is in neither.
The command `uv run action-rules-docs --write` generates this table too.

{% include-markdown "./_action_rules_covered.md" %}

## Good practices and expectations

Each authored rule is one of two kinds ([ADR-0235](../../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md)).
The kind depends on whether the rule's action changes a state that the chance model holds.
The chance model holds the vendor's RM state, its fix path, the public state of the case, and the EM state.
At a proposal, it also holds the Case Owner's consent to that proposal.

A **good practice** is a rule whose action changes no state that the chance model holds, at every position that its pattern matches.
Monitoring for attacks is a good practice.
A publication after the public is aware is a good practice, because only the first publication causes P.
An answer to an embargo revision is a good practice, because the embargo in force stays whatever the Case Owner answers.
A proposal of shorter terms while a proposal is open is a good practice, because it keeps the EM state.
A good practice has a role, a reason and a pattern.
The case shadow tool shows the good practices that match a vendor's position in one list with the open options of each participant.

An **expectation** is a rule whose action changes a state that the chance model holds, at every position that its pattern matches.
Proposing an embargo, publishing before the public is aware, and closing the case are expectations.
An expectation claims that its option meets, or improves the odds of, each desideratum that the rule names.
A test checks this claim at every position of one vendor that the pattern matches, with the goal-by-goal advice of ADR-0235.
The test checks only the named desiderata that are in play at that position: a desideratum that is already met or broken cannot change.
A rise inside a likelihood zone shows only as its `+` mark and does not count: the option must meet the desideratum or move it to a higher zone.

A failed expectation marks a wrong expectation or a blind spot of the chance model, and only a person can say which.
A blind spot is a gap in the chance model that work could close.
A failure fails the test suite, unless the rule cites an open issue for the blind spot.

### Asserted desiderata and their premises

Some claims rest on a premise that the chance model leaves out on purpose ([ADR-0240](../../adr/0240-an-authored-rule-asserts-a-goal-whose-premise-the-chance-model-leaves-out-and-is-not-checked-on-it.md)).
No check of such a claim can pass, so the rule **asserts** the desideratum instead of naming it for the test.
Each desideratum that a rule names is either checked or asserted.
The test does not check an asserted desideratum at any position.
The rules table and the case shadow tool show an asserted desideratum as taken as given, with its premise in full words.
The case shadow tool shows it on the option that the rule is about.

A premise comes from one fixed list in the code.
A rule cannot name a premise that is not on the list.
Each premise says what CVD practice holds and what the chance model leaves out.
The list has two premises:

- An embargo makes publication less likely than no embargo would.
  The chance model holds public awareness as one source, with the same weight with or without an embargo.
- More time lets a vendor deploy a fix before the embargo ends.
  The chance model has no clock.

The rules that propose or accept an embargo assert that the fix is deployed before the public is aware ($\evD \prec \evP$), under the first premise.
The test still checks these rules on the embargo before the public is aware ($\evE \prec \evP$).
The rules that propose or accept a revision of an embargo assert $\evD \prec \evP$ under both premises.
The first premise needs no value for any chance, for this reason:

{% include-markdown "../../includes/embargo_lowers_public_awareness.md" %}

[Expectations and Good Practices](../measuring_cvd/expectations_and_good_practices.md#the-results) lists the result of each expectation at every position that its pattern matches.

A rule that matches positions of both kinds is split.
For example, a publication rule that matches positions before and after P becomes two rules, one of each kind.
A good practice or an expectation suggests an action and never forbids one, and neither removes an option from the list.

## Action rules are not algorithms

The CVD action rules are not an algorithm.
We do not propose them as a set of actions required in every CVD case.
Following Atul Gawande's lead, we offer them as a way to generate CVD checklists:

!!! quote "Atul Gawande in [The Checklist Manifesto](https://atulgawande.com/book/the-checklist-manifesto/){:target="_blank"}"

    Good checklists, on the other hand, are precise.
    They are efficient, to the point, and easy to use even in the most difficult situations.
    They do not try to spell out everything--a checklist cannot fly a plane.
    Instead, they provide reminders of only the most critical and important steps--the ones that even the highly skilled professional using them could miss.
    Good checklists are, above all, practical.
