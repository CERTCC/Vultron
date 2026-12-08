---
stakeholder_type: [process-researcher]
level: 500
page_type: explanation
subject: neutral
description: >
  The 2022 Vultron reports' criteria for reward functions over RM and EM histories, as the reports wrote them, and the simulation work they would enable.
---

# Reward Criteria (2022)

{% include-markdown "../../../includes/not_normative.md" %}

This page keeps the criteria for reward functions that the 2022 Vultron technical reports proposed for Coordinated Vulnerability Disclosure (CVD) case histories.
The criteria were for histories of the Report Management (RM) and Embargo Management (EM) models, written as strings of a grammar of state transitions.
The same research measured skill over the Case State (CS) model.
The sections below keep that material as the reports wrote it.
The page is for people who study the CVD process, and no part of it is normative.

!!! info "Not built"

    No code in the reference implementation computes a reward function.

The criteria became path preferences: counts and ratios over the shape of one case's history, each kept separate rather than combined into one reward function ([ADR-0182](../../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md)).
[Embargo](../embargo_desiderata.md#path-preferences) defines the path preferences about embargoes, and [Awareness Before Exposure](../awareness_before_exposure.md#path-preferences) defines the path preference for validation accuracy.

---

## Reward functions over RM and EM histories

Further optimization of the Vultron Protocol can be studied with the development of reward functions to evaluate preferences for certain CVD case histories over others.
In [A State-Based Model for Multi-Party Coordinated Vulnerability Disclosure](https://resources.sei.cmu.edu/library/asset-view.cfm?assetid=735513){:target="_blank"}, we provided a method to measure skill (${\alpha}_d$) in CVD based on a partial order over the CVD success criteria that make up the CS process, as outlined in [Defining CVD Success](../../background/cvd_success.md).
While not yet a fully-realized reward function, we feel that the ${\alpha}_d$ skill measure has potential as the basis of a reward function for the CS model.

The following sections describe two additional reward functions.

### A Reward Function for Minimizing RM Strings

In [RM Formal Model](../../process_models/rm/formal_model.md#rm-transition-function), we described a grammar that generates RM histories.
The state machine can generate arbitrarily long histories because of the cycles in the state machine graph; however, we observed that human Participants in any real CVD case would likely check the amount of churn.
That sort of reliance on human intervention will not scale as well as a more automatable solution might.

As a result, we suggest that future work might produce a reward function that can be used to optimize RM histories.
Such a function would need to include the following:

- a preference for shorter paths over longer ones

- a preference for paths that traverse through $q^{rm} \in A$ over ones that do not

- a preference for Vendor attentiveness.

- a preference for validation accuracy

!!! tip "Notes on Vendor attentiveness"

    The default path for an organization with no CVD capability is effectively ${q^{em} \in S \xrightarrow{r} R \xrightarrow{i} I \xrightarrow{c}C}$, which is short (_good!_).
    However, assuming the vulnerability is legitimate, half of the desired CS criteria can never be achieved (_bad!_).
    In other words, $\mathbf{F} \prec \mathbf{P}$, $\mathbf{F} \prec \mathbf{X}$, $\mathbf{F} \prec \mathbf{A}$, $\mathbf{D} \prec \mathbf{P}$, $\mathbf{D} \prec \mathbf{X}$, $\mathbf{D} \prec \mathbf{A}$ are impossible when the Vendor ignores the report.
    No reward function should provide incentive for willful Vendor ignorance.

!!! tip "Notes on validation accuracy"

    Real vulnerabilities should pass through $q^{rm} \in V$, while bogus reports should pass through $q^{rm} \in I$.
    The only RM paths path not involving at least one step through $q^{rm} \in A$ are the following.

    | Path | Description |
    | ---- | ----------- |
    | $q^{rm} \in S \xrightarrow{r} R \xrightarrow{i} I \xrightarrow{c} C$ | Ignore an invalid case. |
    | $q^{rm} \in S \xrightarrow{r} R \xrightarrow{v} V \xrightarrow{d} D \xrightarrow{c} C$ | Defer a valid case. |
    | $q^{rm} \in S \xrightarrow{r} R \xrightarrow{i} I \xrightarrow{v} V \xrightarrow{d} D \xrightarrow{c} C$ | Initially ignore an invalid case, then validate, but defer it anyway. |

    To an outside observer, any of these could be interpreted as inattentiveness from an uncommunicative Participant.
    Yet any of these paths might be fine, assuming that (1) the Participant communicates about their RM state transitions, and (2) the $a$ transition was possible but intentionally just not taken.

!!! tip inline end "On the origin of the *CERT/CC Addendum* field in CERT/CC Vulnerability Notes"

    The problem described at left is why the individual Vendor records in CERT/CC Vulnerability Notes contain a *CERT/CC Addendum* field.

These last two imply some capacity for independent validation of reports, which, on the surface, seems poised to add cost or complexity to the process.
However, in any Multi-Party CVD (MPCVD) case with three or more Participants, a consensus or voting heuristic could be applied.
For example, should a quorum of Participants agree that a Vendor's products are affected even if the Vendor denies it, an opportunity exists to capture this information as part of the case.

### A Reward Function for Minimizing EM Strings

Similarly, the EM process also has the potential to generate arbitrarily long histories, as shown in [A Regular Grammar for EM](../../process_models/em/index.md).
Again, reliance on humans to resolve this shortcoming may be acceptable for now; however, looking to the future, we can imagine a reward function to be optimized.
The EM reward function might include the following:

- a preference for short paths

- a preference for quick agreement (i.e., the $a$ transition appearing early in the EM history)

- a limit on how long an EM history can get without reaching $q^{em} \in A$ at all (i.e., How many proposal-rejection cycles are tolerable before giving up?)

---

## Modeling and simulation

The reward-function criteria above, and the path preferences they became, are also an instrument for evaluating changes to the protocol itself.
A [reference implementation](../../../reference/code/index.md) of the protocol now exists, and its [demo scenarios](../../scenarios/index.md) run the coordination logic end to end.
Its [behavior trees](../../behavior_logic/index.md) are modular, which makes them ready ground for simulated experiments: a candidate change to the protocol can be run against a population of simulated cases and scored with these measures before it is proposed for adoption.
Nothing of this kind has been built.
The [formal protocol](../../../reference/formal_protocol/index.md), the [CS model](../../process_models/cs/index.md), and the path preferences are the pieces such a simulation would assemble.

---

## Further reading

- [What Makes a Case Go Well](../what_makes_a_case_go_well.md#path-preferences) — the kinds of measure, and the path preferences that these criteria became.
- [Chance Values for Path Preferences](../path_preference_chance.md) — the value that chance gives each path preference, where the indifference walk can give one.
- [RM Formal Model](../../process_models/rm/formal_model.md) — the grammar that generates RM histories.
- [EM Formal Model](../../process_models/em/formal_model.md) — the grammar that generates EM histories.
