---
description: >
  The 2021 model as its report wrote it: six events, the histories they allow, and a skill measure against chance, with the 2022 reward criteria.
stakeholder_type: [process-researcher]
level: 500
page_type: routing
subject: neutral
contents: generated
---

# Origins: the 2021 Model

{% include-markdown "../../../includes/not_normative.md" %}

The pages in this group keep the model of the report [A State-Based Model for Multi-Party Coordinated Vulnerability Disclosure (MPCVD)](https://doi.org/10.1184/R1/16416771){:target="_blank"} by Allen Householder and Jonathan Spring, as the report wrote it.
The last page keeps the reward criteria of the 2022 Vultron reports in the same way.
The pages are history: they show where the measures of this section came from, not how the measures work today.
They are for readers who want to see how the 2021 measure was built.

The 2021 model is much simpler than what Vultron records today.
The model treats a case as six events, gives each event one occurrence, and asks only in which order the six events occur.
A Vultron case records much more:

- the report, fix, and deployment state of each participant
- the embargo state and the public state of the case
- the time at which the case learned of each change

[What a Case Records](../what_a_case_records.md) describes the record of a Vultron case.

The pages keep the numbers that the report gave, as the report gave them.
The main pages of [Measuring CVD](../index.md) define each desideratum once and judge every desideratum against chance in the same way, the twelve of the 2021 report included.
Where a measure that these pages describe has no code, its page says so once, in a "Not built" box.

## Pages in this group

The first four pages build the model.
The next two pages measure against the model.
The benchmark pages use the measure, and the last page keeps the 2022 reward criteria.

<!-- BEGIN GENERATED SECTION CONTENTS — do not edit; change the mkdocs.yml nav or a listed page's description: frontmatter, then run `uv run docs-site --write` -->

- [Possible Histories](../possible_histories.md) — The 70 histories a case can have, derived from the six CS events and their ordering constraints.
- [Desirable Histories](../desirable_histories.md) — The twelve desired orderings and the partial order they induce over the histories.
- [Random Walks](../random_walk.md) — A baseline in which every allowed transition is equally likely, from the principle of indifference.
- [Reasoning Over Histories](../reasoning_over_histories.md) — How often each history and each desired ordering occurs under that baseline, and how a case that is still in progress is scored.
- [Discriminating Skill from Luck](../discriminating_skill_and_luck.md) — The skill coefficient, which normalizes an observed frequency against the baseline.
- [Observing Skill](../observing_skill.md) — The skill coefficient applied to Microsoft security updates and to commodity exploit data.
- [Benchmarking CVD](../benchmarking.md) — What a reasonable benchmark for the skill coefficient is, and why the naive benchmark of zero is a low bar.
- [Benchmarking MPCVD](../benchmarking_mpcvd.md) — Extending the measure to a case in which every affected vendor and product has its own history.
- [Reward Criteria (2022)](reward_criteria_2022.md) — The 2022 Vultron reports' criteria for reward functions over RM and EM histories, as the reports wrote them, and the simulation work they would enable.

<!-- END GENERATED SECTION CONTENTS -->

!!! info "In the reference implementation"

    `vultron/core/case_states/hypercube/` reproduces the tables of the first four pages.
    The module builds the graph of case states and lists the possible histories.
    It calculates the probability of each history under the random walk, and the frequency of each desideratum.
    Its [Application Programming Interface (API) reference](../../../reference/code/case_states.md) documents each function.
