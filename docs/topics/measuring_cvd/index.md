---
description: >
  How to turn what a Vultron case records into desiderata and metrics that show how well CVD works.
stakeholder_type: [process-researcher]
level: 200
page_type: routing
subject: neutral
contents: generated
---

# Measuring CVD

Coordinated Vulnerability Disclosure (CVD) is the accepted response to vulnerable software.
But few measures exist to show how well CVD works.
This section describes what a Vultron case records, what makes a case go well, and how to judge a case against chance.
The pages are research material for people who study the CVD process, and no page in this section is normative.

Vultron has modeled Multi-Party CVD (MPCVD) from the start.
MPCVD is the general case.
Two-party CVD, with one reporter and one vendor, is a special case of the same model.
The original model used some simple assumptions.
The removal of these assumptions is continuous improvement, not a late addition.

Every main page in this section uses the difference between two kinds of state:

- **Participant-agnostic state** belongs to the case. The case has one copy. Examples are the public state of the vul and the embargo state of the case. An event in participant-agnostic state, such as public awareness, occurs at most once in a case.
- **Participant-specific state** belongs to one participant. Each participant has its own copy. Examples are the fix state of each vendor and the deployment state of each deployer. An event in participant-specific state, such as fix readiness, can occur once for each participant.

Each main page tells how its measures change in a two-party case.
A measure can stay the same, become simpler, or not apply.

The [Origins: the 2021 Model](origins/index.md) group keeps the first-principles model from the report [A State-Based Model for Multi-Party Coordinated Vulnerability Disclosure (MPCVD)](https://doi.org/10.1184/R1/16416771){:target="_blank"} by Allen Householder and Jonathan Spring, as the report wrote it.
The 2021 model finds every possible history of a case with six events.
The model then ranks the histories by twelve desired outcomes.
Last, the model compares the observed histories against chance, and uses the difference as a measure of skill.
The main pages count those twelve outcomes as rows of one catalog, beside the outcomes that the process models added, and judge every one against chance in the same way.
[What Does *Success* Mean in CVD?](../background/cvd_success.md) gives the twelve outcomes in plain words.
Start with that page if the state notation is new to you.

## Pages in this section

The main pages come first, in the order in which each page builds on the page before it:

1. What a Case Records, the record that every other page uses.
2. What Makes a Case Go Well, which defines what a case should achieve and lists the catalog.
3. Judging a Case Against Chance, which compares a case with chance.
4. Margins and Intervals, which measures how long one event came before another.
5. The five theme pages, one for each theme of the catalog.
6. Case Advice, which judges each open option goal by goal.
7. Expectations and Good Practices, which checks the authored action rules against case advice.
8. Open Questions, which lists what the measures still leave open.

Two spike records about chance values come after the main pages, and the Origins group comes after them.
The record of the spike that tested option bands is on the Research tab, at [Option Bands Against Pathology Cases](../../research/option_bands.md).

<!-- BEGIN GENERATED SECTION CONTENTS — do not edit; change the mkdocs.yml nav or a listed page's description: frontmatter, then run `uv run docs-site --write` -->

- [What a Case Records](what_a_case_records.md) — The events that a Vultron case records, which events belong to the case or to one participant, the two times on each entry, and the data gaps.
- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — What a desideratum is, the five themes that sort every desideratum by the protection it puts before an exposure, the other kinds of measure, and the catalog.
- [Judging a Case Against Chance](judging_against_chance.md) — How a case is compared with chance: the indifference walk, each desideratum's chance baseline and weight, the desiderata that imply each other, and the scores of a case in progress and of many vendors.
- [Margins and Intervals](margins_and_intervals.md) — How long one case event came before another: margins as signed intervals, which clock to read, the five shapes of a timing measure, intervals to events that have not happened, and where each theme's timing measures are.
- [Defense Ready Before Exposure](defense_before_exposure.md) — The Defense theme: the desiderata that put a ready or deployed fix before public awareness, a public exploit, or attacks.
- [Awareness Before Exposure](awareness_before_exposure.md) — The Awareness theme: the desiderata that put a vendor's knowledge of the vul, or its decision on the report, before public awareness, a public exploit, or attacks.
- [Warning Before Harm](warning_before_harm.md) — The Warning theme: the desiderata that put public awareness before a public exploit and attacks, and a public exploit before attacks.
- [Embargo](embargo_desiderata.md) — The Embargo theme: the desiderata that put an embargo's start, and its end on its own terms, before public awareness, a public exploit, or attacks, and every fix before that end.
- [Handling and Completion](handling_and_completion.md) — The Handling theme: the desiderata about how a vendor handles its report, accepting it before its fix is ready, and learning of the vul before another vendor's fix is ready.
- [Case Advice](case_advice.md) — How case advice judges each open option desideratum by desideratum: the state, likelihood zone and move mark of each desideratum, how options are compared, what has to go right, whose options a view lists, whom each desideratum protects, and the hindsight marks.
- [Expectations and Good Practices](expectations_and_good_practices.md) — How an authored action rule becomes a good practice or an expectation, how case advice checks each expectation at every position of one vendor, what a failed expectation means, and the result of each expectation.
- [Open Questions](open_questions.md) — What measuring CVD still leaves open, from transition probabilities and the order of histories to fairness across vendors.
- [Chance Values for Path Preferences](path_preference_chance.md) — A spike that adds embargo Invites, their answers, and joining to the indifference walk, and finds which path preferences get a chance value.
- [Can a Chance Model See an Embargo's Protection?](embargo_protection_chance.md) — A spike that asks if a chance model can show that an active embargo protects the fix desiderata, and finds that a chance baseline cannot.
- [Superseded: Action Rules Against Option Bands](action_rules_against_option_bands.md) — The superseded comparison of the authored action rules with the action rules generated from option bands, kept as history until the bands are removed.
- [Origins: the 2021 Model](origins/index.md) — The 2021 model as its report wrote it: six events, the histories they allow, and a skill measure against chance, with the 2022 reward criteria.

<!-- END GENERATED SECTION CONTENTS -->

## Where the section connects

At its end, the report discusses how vendors, system owners, coordinators, and governments can use these measures.
That discussion is on [CVD Roles and Their Influence](../other_uses/roles_influence.md), in the [Other Uses](../other_uses/index.md) section.
The discussion is in Other Uses because it is about who uses the model, not about measurement.
A CVD program owner can measure their own cases without the derivation.
[How to Measure Your CVD Program](../../howto/measure_your_cvd_program.md) gives the steps.

## Where to start

Start with [What a Case Records](what_a_case_records.md), which describes the record that every main page in this section uses.

{% include-markdown "../../start/_paths/study-the-process/topics__measuring_cvd__index.md" %}
